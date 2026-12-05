"""Inboxes and topics: entries, who each is for, and how far each reader has got."""

import json
import re
from collections.abc import Iterator, Sequence
from itertools import islice, takewhile
from typing import Annotated, Any, NamedTuple, get_args

from pydantic import BaseModel, Field

from platoon_harness.kernel import GIST_LIMIT, Args, Event, Grants, Principals, Refused, Stamps, Txn, View, fold, op

from .agents import Agents
from .channels import Channel, Channels, Groups
from .common import (
    DIGEST_ITEMS,
    IN_A_RESULT,
    RESULT_LIMIT,
    WAKING,
    AgentName,
    BasedOn,
    Body,
    Exposed,
    Gist,
    Injection,
    Seq,
    address,
    checked_after,
    cited,
    decoded,
    expose_read,
    fitted,
    inline_body,
    size_of,
    stream_of,
)
from .sessions import SessionRecord

_SCAN_LIMIT = 4096
_SOONER: tuple[Injection, ...] = get_args(Injection)
_QUEUED = """
    FROM v_deliveries_cursors AS c
    JOIN v_deliveries_audience AS a ON a.reader = c.reader AND a.stream = c.stream AND a.seq > c.offered
    JOIN v_deliveries AS e ON e.seq = a.seq
"""
_QUIET = "coalesce((SELECT upto FROM v_deliveries_quiet WHERE agent = {reader}), 0)"
_ALREADY_HANDED = (
    "Nothing is new here past what was already handed to you: {refs}. To read that again here, call `message.read` "
    "with `after` {after}."
)


def _own(entry: str, audience: str) -> str:
    """An entry's delivery for one reader of its audience: the reader's own where the entry recorded one."""
    return f"coalesce({audience}.delivery, {entry}.delivery)"


def _delivery(entry: str, audience: str, reader: str) -> str:
    """An entry's delivery for one reader: one that would wake it is `next-turn` once an interrupt has quieted what
    came before."""
    quiet = _QUIET.format(reader=reader)
    own = _own(entry, audience)
    return f"CASE WHEN {audience}.seq <= {quiet} AND {own} IN ('wake', 'steer') THEN 'next-turn' ELSE {own} END"


class Entry(BaseModel, frozen=True):
    """One message on `stream`. `ref` is what readers are shown it by: its own, or that of the event whose words it
    carries. `sender` is an address to reply to, or `runtime`, and `body` the hash of any body, which no reader sees."""

    seq: int
    ref: str
    stream: str
    sender: str
    gist: str
    body: str | None = None
    thread: str | None = None
    reply_to: str | None = None
    hops: int = 0
    subject: str | None = None

    def shown(self) -> dict[str, Any]:
        """The entry as a reader gets it, saying whether it has a body, which `blob.get` reads by its ref."""
        return {**self.model_dump(exclude={"stream"}), "body": self.body is not None}


class Cursor(NamedTuple):
    """A reader's place in one stream, as seqs. `offered` steps back only when a handover failed, and `shown` is how far
    a tool's result took it, which unlike a handover needs no confirming."""

    offered: int = 0
    delivered: int = 0
    acked: int = 0
    closed: bool = False
    shown: int = 0

    def state_of(self, seq: int) -> str:
        """Where one entry stands for this reader. None of these means understood."""
        if seq <= self.acked:
            return "acked"
        if seq <= self.delivered:
            return "delivered"
        if seq <= self.offered:
            return "offered"
        return "undeliverable" if self.closed else "queued"


class Offered(NamedTuple):
    """One offer: whose, how it was made, how far it moves each cursor, whether its harness said it took it, and what
    it carries into the turn that hears it."""

    reader: str
    how: str
    positions: dict[str, int]
    delivered: bool
    hops: int
    asked: bool


class Deliveries(View):
    """Entries, the audience each one recorded with any reader's own delivery and why it concerns that reader, and a
    cursor per `(reader, stream)`, held here and not by readers. A cursor keeps the offer that last moved it on, so a
    read that finds nothing new can say what that offer handed over."""

    version = 13
    schema = """
    CREATE TABLE v_deliveries(
        seq INTEGER PRIMARY KEY,
        stream TEXT NOT NULL,
        version INTEGER NOT NULL,
        ref TEXT NOT NULL,
        delivery TEXT NOT NULL,
        due REAL NOT NULL,
        entry TEXT NOT NULL,
        answers INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX v_deliveries_stream ON v_deliveries(stream, seq);
    CREATE INDEX v_deliveries_ref ON v_deliveries(ref, seq);
    CREATE TABLE v_deliveries_audience(
        reader TEXT NOT NULL,
        stream TEXT NOT NULL,
        seq INTEGER NOT NULL,
        delivery TEXT,
        concern TEXT,
        PRIMARY KEY (reader, stream, seq)
    ) WITHOUT ROWID, STRICT;
    CREATE TABLE v_deliveries_cursors(
        reader TEXT NOT NULL,
        stream TEXT NOT NULL,
        offered INTEGER NOT NULL DEFAULT 0,
        delivered INTEGER NOT NULL DEFAULT 0,
        acked INTEGER NOT NULL DEFAULT 0,
        closed INTEGER NOT NULL DEFAULT 0,
        shown INTEGER NOT NULL DEFAULT 0,
        offer INTEGER,
        PRIMARY KEY (reader, stream)
    ) WITHOUT ROWID, STRICT;
    CREATE TABLE v_deliveries_offers(
        input INTEGER PRIMARY KEY,
        reader TEXT NOT NULL,
        how TEXT NOT NULL,
        anchor TEXT,
        positions TEXT NOT NULL,
        before TEXT NOT NULL,
        effect INTEGER,
        delivered INTEGER NOT NULL,
        taken INTEGER NOT NULL DEFAULT 0,
        hops INTEGER NOT NULL,
        asked INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX v_deliveries_offers_effect ON v_deliveries_offers(effect);
    CREATE INDEX v_deliveries_offers_anchor ON v_deliveries_offers(reader, anchor) WHERE delivered = 0;
    CREATE TABLE v_deliveries_heard(agent TEXT PRIMARY KEY, hops INTEGER NOT NULL) WITHOUT ROWID, STRICT;
    CREATE TABLE v_deliveries_blocked(agent TEXT PRIMARY KEY, why TEXT NOT NULL) WITHOUT ROWID, STRICT;
    CREATE TABLE v_deliveries_quiet(agent TEXT PRIMARY KEY, upto INTEGER NOT NULL) WITHOUT ROWID, STRICT;
    CREATE TABLE v_deliveries_launch(agent TEXT PRIMARY KEY, input INTEGER NOT NULL) WITHOUT ROWID, STRICT;
    """

    @fold("message.sent")
    def sent(self, event: Event) -> None:
        """A report answers unless an interrupt or the owner's stop cut its turn. A v1 report answered whatever it
        said. An entry before v3 carried nothing, so it is shown by its own ref, and one before v4 was handed to every
        reader alike and concerned none."""
        data = event.data
        entry = Entry(
            seq=event.seq,
            ref=data.get("carries") or f"{event.stream}@{event.version}",
            stream=event.stream,
            gist=event.gist,
            **{field: data[field] for field in ("sender", "body", "thread", "reply_to", "hops", "subject")},
        )
        self.db.execute(
            "INSERT INTO v_deliveries VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event.seq,
                event.stream,
                event.version,
                entry.ref,
                data["delivery"],
                event.wall_time + data["coalesce"],
                entry.model_dump_json(),
                data.get("answers", True),
            ),
        )
        deliveries, concerns = data.get("deliveries", {}), data.get("concerns", {})
        for reader in data["audience"]:
            self.db.execute(
                "INSERT INTO v_deliveries_audience VALUES (?, ?, ?, ?, ?)",
                (reader, event.stream, event.seq, deliveries.get(reader), concerns.get(reader)),
            )
            self._touch(reader, event.stream)

    def _touch(self, reader: str | None, stream: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO v_deliveries_cursors(reader, stream) VALUES (?, ?)", (reader, stream))

    @fold("context.offered")
    def offered(self, event: Event) -> None:
        """An offer is kept with the anchor of the call it was made under, as the tool item that answers that call
        confirms it. A launch hands over no entry, so it is heard as nothing."""
        data = event.data
        before = {stream: self.cursor(event.agent, stream).offered for stream in data["positions"]}
        in_a_result = data["how"] in IN_A_RESULT
        for stream, seq in data["positions"].items():
            self._touch(event.agent, stream)
            self.db.execute(
                """
                UPDATE v_deliveries_cursors SET offered = max(offered, :seq), shown = max(shown, :shown),
                    offer = CASE WHEN :seq > offered THEN :input ELSE offer END
                WHERE reader = :reader AND stream = :stream
                """,
                {
                    "seq": seq,
                    "shown": seq if in_a_result else 0,
                    "input": event.seq,
                    "reader": event.agent,
                    "stream": stream,
                },
            )
        self.db.execute(
            """
            INSERT INTO v_deliveries_offers(input, reader, how, anchor, positions, before, delivered, hops, asked)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                event.seq,
                event.agent,
                data["how"],
                next(iter(event.native.values()), None),
                json.dumps(data["positions"]),
                json.dumps(before),
                data["hops"],
                data.get("asked", False),  # A v1 offer asked nothing.
            ),
        )
        if data["how"] == "launch":
            self.db.execute("INSERT OR REPLACE INTO v_deliveries_launch VALUES (?, ?)", (event.agent, event.seq))
        else:
            self._heard(event.agent, data["hops"])

    @fold("agent.instructed")
    def instructed(self, event: Event) -> None:
        """Each launch and each resume is instructed, so a launch offer made before is a process's that has gone, and no
        input to the one that follows can confirm it."""
        self.db.execute("DELETE FROM v_deliveries_launch WHERE agent = ?", (event.agent,))

    def _heard(self, agent: str | None, hops: int) -> None:
        self.db.execute(
            "INSERT INTO v_deliveries_heard VALUES (?, ?) ON CONFLICT DO UPDATE SET hops = max(hops, excluded.hops)",
            (agent, hops),
        )

    @fold("effect.requested")
    def handing_over(self, event: Event) -> None:
        data = event.data
        if data["kind"] == "deliver":
            self.db.execute(
                "UPDATE v_deliveries_offers SET effect = ? WHERE input = ?", (data["id"], data["data"]["input"])
            )

    @fold("effect.finished")
    def taken(self, event: Event) -> None:
        """The harness has it, which says nothing of whether it will land."""
        self.db.execute("UPDATE v_deliveries_offers SET taken = 1 WHERE effect = ?", (event.data["id"],))

    def _queue_again(self, offer: Any) -> None:
        """Queue an offer's entries again, even past a newer offer: at-least-once allows the repeat, and the event id
        dedupes it."""
        for stream, seq in json.loads(offer["before"]).items():
            self.db.execute(
                """
                UPDATE v_deliveries_cursors SET offered = min(offered, :seq),
                    offer = CASE WHEN :seq < offered THEN NULL ELSE offer END
                WHERE reader = :reader AND stream = :stream
                """,
                {"seq": seq, "reader": offer["reader"], "stream": stream},
            )

    @fold("effect.failed", "effect.cancelled")
    def handover_failed(self, event: Event) -> None:
        """What never reached the harness, by a handover that failed or one cancelled before it started, is queued
        again. Its reservation has come back too, so a refused wake gets another try."""
        row = self.db.execute("SELECT * FROM v_deliveries_offers WHERE effect = ?", (event.data["id"],)).fetchone()
        if row is not None:
            self._queue_again(row)
            self.db.execute("DELETE FROM v_deliveries_blocked")

    @fold("turn.ended", "turn.lost", "agent.resumed")
    def stopped_short(self, event: Event) -> None:
        """What a harness took and never landed is queued again when its turn stops short, or when it comes back from
        a crash, as none of them keeps it for certain. One that stopped on its own lands it in the turn that follows."""
        if event.type == "turn.ended" and event.data["reason"] == "stopped":
            return
        rows = self.db.execute(
            "SELECT * FROM v_deliveries_offers WHERE reader = ? AND taken = 1 AND delivered = 0", (event.agent,)
        ).fetchall()
        for row in rows:
            self._queue_again(row)
        self.db.execute("UPDATE v_deliveries_offers SET taken = 0 WHERE reader = ?", (event.agent,))

    @fold("context.delivered")
    def delivered(self, event: Event) -> None:
        """Its offer's hops count in the turn it landed in too, which for a steer can be the one after the offer's. A v1
        landing carried none: its offer's counted alone. An offer shown in a tool's result moved its cursors and counted
        when it was shown, and a launch hands over no entry, so their confirmations move nothing else. One before v3
        was always of a handover."""
        self.db.execute("UPDATE v_deliveries_offers SET delivered = 1 WHERE input = ?", (event.data["input"],))
        self.db.execute("DELETE FROM v_deliveries_launch WHERE input = ?", (event.data["input"],))
        if event.data.get("how") in (*IN_A_RESULT, "launch"):
            return
        for stream, seq in event.data["positions"].items():
            self.db.execute(
                "UPDATE v_deliveries_cursors SET delivered = max(delivered, ?) WHERE reader = ? AND stream = ?",
                (seq, event.agent, stream),
            )
        self._heard(event.agent, event.data.get("hops", -1))

    @fold("message.acked")
    def acked(self, event: Event) -> None:
        self.db.execute(
            "UPDATE v_deliveries_cursors SET acked = max(acked, ?) WHERE reader = ? AND stream = ?",
            (event.data["upto"], event.agent, event.data["stream"]),
        )

    @fold("turn.ended", "turn.lost")
    def turn_over(self, event: Event) -> None:
        self.db.execute("DELETE FROM v_deliveries_heard WHERE agent = ?", (event.agent,))

    @fold("agent.ended")
    def reader_gone(self, event: Event) -> None:
        self.db.execute("UPDATE v_deliveries_cursors SET closed = 1 WHERE reader = ?", (event.agent,))
        self.db.execute("DELETE FROM v_deliveries_heard WHERE agent = ?", (event.agent,))

    @fold("wake.restored")
    def restored(self, event: Event) -> None:
        """Entries are named by seq, since one carrying another event's words is shown by that event's ref. A v1
        restore named each by its own ref."""
        for named in event.data["entries"]:
            if event.v >= 2:
                self.db.execute("UPDATE v_deliveries SET delivery = 'wake' WHERE seq = ?", (named,))
            else:
                stream, _, version = named.partition("@")
                self.db.execute(
                    "UPDATE v_deliveries SET delivery = 'wake' WHERE stream = ? AND version = ?", (stream, int(version))
                )

    @fold("wake.quieted")
    def quieted(self, event: Event) -> None:
        """An interrupt: what came before it wakes its reader no more, and waits for the next turn."""
        self.db.execute("INSERT OR REPLACE INTO v_deliveries_quiet VALUES (?, ?)", (event.agent, event.seq))

    @fold("wake.refused")
    def refused(self, event: Event) -> None:
        if event.data["why"] != "hops":
            self.db.execute(
                "INSERT OR REPLACE INTO v_deliveries_blocked VALUES (?, ?)", (event.agent, event.data["why"])
            )

    @fold("budget.set", "budget.reconciled", "agent.ended", "turn.lost")
    def unblocked(self, event: Event) -> None:
        """Whatever moved the budget may have made room, so every refused wake gets one more try."""
        self.db.execute("DELETE FROM v_deliveries_blocked")

    def cursor(self, reader: str | None, stream: str) -> Cursor:
        row = self.db.execute(
            "SELECT offered, delivered, acked, closed, shown FROM v_deliveries_cursors WHERE reader = ? AND stream = ?",
            (reader, stream),
        ).fetchone()
        return Cursor() if row is None else Cursor(*row[:3], bool(row["closed"]), row["shown"])

    def holds(self, stream: str, ref: str) -> bool:
        """Whether an entry on `stream` is shown by `ref`."""
        found = self.db.execute("SELECT 1 FROM v_deliveries WHERE ref = ? AND stream = ? LIMIT 1", (ref, stream))
        return found.fetchone() is not None

    def handed(self, reader: str, stream: str) -> tuple[int, list[Entry]]:
        """What the offer that last moved a reader's cursor on `stream` handed over there, and the cursor before it,
        unless that offer was a read of the reader's own, which showed what it gave."""
        row = self.db.execute(
            """
            SELECT o.how, o.before, c.offered FROM v_deliveries_cursors AS c JOIN v_deliveries_offers AS o
                ON o.input = c.offer
            WHERE c.reader = ? AND c.stream = ?
            """,
            (reader, stream),
        ).fetchone()
        if row is None or row["how"] == "read":
            return 0, []
        before = json.loads(row["before"])[stream]
        entries = self.entries(stream, reader, before, whole=False)
        return before, list(islice(takewhile(lambda entry: entry.seq <= row["offered"], entries), DIGEST_ITEMS))

    def entries(self, stream: str, reader: str | None, after: int, *, whole: bool) -> Iterator[Entry]:
        """What `reader` may see past `after`. `whole` is the stream, else only entries whose audience held it."""
        if whole:
            rows = self.db.execute(
                "SELECT entry FROM v_deliveries WHERE stream = ? AND seq > ? ORDER BY seq", (stream, after)
            )
        else:
            rows = self.db.execute(
                """
                SELECT e.entry FROM v_deliveries_audience AS a JOIN v_deliveries AS e ON e.seq = a.seq
                WHERE a.reader = ? AND a.stream = ? AND a.seq > ? ORDER BY a.seq
                """,
                (reader, stream, after),
            )
        return (Entry.model_validate_json(row["entry"]) for row in rows)

    def shown_by(self, ref: str) -> list[Entry]:
        """The entries readers were shown by `ref`, newest first. A goal told again after each of two crashes is two."""
        rows = self.db.execute("SELECT entry FROM v_deliveries WHERE ref = ? ORDER BY seq DESC", (ref,))
        return [Entry.model_validate_json(row["entry"]) for row in rows]

    def addressed(self, reader: str, stream: str, seq: int) -> bool:
        """Whether an entry's recorded audience held this reader."""
        row = self.db.execute(
            "SELECT 1 FROM v_deliveries_audience WHERE reader = ? AND stream = ? AND seq = ?", (reader, stream, seq)
        ).fetchone()
        return row is not None

    def wrote_in(self, stream: str, thread: str) -> set[str]:
        """Who wrote in a thread on `stream`: the entry it is named by, or any entry in it, by sender."""
        rows = self.db.execute(
            """
            SELECT DISTINCT json_extract(entry, '$.sender') AS sender FROM v_deliveries
            WHERE stream = ?1 AND (ref = ?2 OR json_extract(entry, '$.thread') = ?2)
            """,
            (stream, thread),
        )
        return {row["sender"] for row in rows}

    def concerns(self, reader: str, entries: Sequence[Entry]) -> dict[int, str]:
        """Why each of these entries concerns `reader`, where its audience recorded why: `mention` or `thread`."""
        marks = ", ".join("?" * len(entries))
        rows = self.db.execute(
            "SELECT seq, concern FROM v_deliveries_audience "
            f"WHERE reader = ? AND concern IS NOT NULL AND seq IN ({marks})",
            (reader, *(entry.seq for entry in entries)),
        )
        return {row["seq"]: row["concern"] for row in rows}

    def entries_at(self, seqs: Sequence[int]) -> list[Entry]:
        marks = ", ".join("?" * len(seqs))
        rows = self.db.execute(f"SELECT entry FROM v_deliveries WHERE seq IN ({marks})", seqs)
        return [Entry.model_validate_json(row["entry"]) for row in rows]

    def depth(self, reader: str, stream: str) -> int:
        """Entries still to reach the reader, which is what an inbox cap counts. One a driver confirmed has reached it,
        so a harness whose tools are hidden never reads, and its inbox still drains."""
        row = self.db.execute(
            """
            SELECT count(*) AS n FROM v_deliveries_audience
            WHERE reader = ?1 AND stream = ?2 AND seq > coalesce(
                (SELECT max(acked, delivered) FROM v_deliveries_cursors WHERE reader = ?1 AND stream = ?2), 0
            )
            """,
            (reader, stream),
        ).fetchone()
        return row["n"]

    def queued(self, reader: str, modes: Sequence[str]) -> tuple[list[Entry], int]:
        """The oldest entries an offer in these modes hands over, and how many there are in all: on each stream, all up
        to the newest of those modes, since a cursor cannot pass one left out."""
        marks = ", ".join("?" * len(modes))
        where = f"""
            WHERE c.reader = ? AND c.closed = 0 AND a.seq <= (
                SELECT max(o.seq) FROM v_deliveries_audience AS o JOIN v_deliveries AS n ON n.seq = o.seq
                WHERE o.reader = c.reader AND o.stream = c.stream AND {_delivery("n", "o", "c.reader")} IN ({marks})
            )
        """
        rows = self.db.execute(
            f"SELECT e.entry {_QUEUED} {where} ORDER BY a.seq LIMIT ?", (reader, *modes, DIGEST_ITEMS)
        ).fetchall()
        total = self.db.execute(f"SELECT count(*) AS n {_QUEUED} {where}", (reader, *modes)).fetchone()["n"]
        return [Entry.model_validate_json(row["entry"]) for row in rows], total

    def waking(self) -> list[tuple[str, float, bool]]:
        """Readers with something that may wake them: when it falls due, and whether any of it may steer."""
        rows = self.db.execute(
            f"""
            SELECT c.reader, min(e.due) AS due, max({_own("e", "a")} = 'steer') AS steer {_QUEUED}
            WHERE c.closed = 0 AND {_delivery("e", "a", "c.reader")} IN ('wake', 'steer')
                AND c.reader NOT IN (SELECT agent FROM v_deliveries_blocked)
            GROUP BY c.reader ORDER BY c.reader
            """
        )
        return [(row["reader"], row["due"], bool(row["steer"])) for row in rows]

    def answers_queued(self, reader: str) -> list[Entry]:
        """The reports of children that answer and wait for this reader's next turn."""
        rows = self.db.execute(
            f"""
            SELECT e.entry {_QUEUED}
            WHERE c.reader = ? AND c.closed = 0 AND {_own("e", "a")} = 'next-turn' AND e.answers
                AND json_extract(e.entry, '$.subject') IS NOT NULL
            ORDER BY a.seq
            """,
            (reader,),
        )
        return [Entry.model_validate_json(row["entry"]) for row in rows]

    def unread(self, reader: str) -> int:
        return self.db.execute(
            f"SELECT count(*) AS n {_QUEUED} WHERE c.reader = ? AND c.closed = 0", (reader,)
        ).fetchone()["n"]

    def waiting(self, reader: str, limit: int) -> list[dict[str, Any]]:
        """What `unread` counts, oldest first, each entry with how it would land for this reader now."""
        rows = self.db.execute(
            f"""
            SELECT e.entry, {_delivery("e", "a", "c.reader")} AS delivery {_QUEUED}
            WHERE c.reader = ? AND c.closed = 0 ORDER BY a.seq LIMIT ?
            """,
            (reader, limit),
        )
        return [{**Entry.model_validate_json(row["entry"]).shown(), "delivery": row["delivery"]} for row in rows]

    def stops(self, reader: str, shown: Sequence[Entry], *, whole: bool = False) -> dict[str, int]:
        """How far each cursor may move for `shown`: up to the first entry left out, and never past it."""
        offered = {entry.seq for entry in shown}
        streams = {entry.stream for entry in shown}
        positions = {}
        for stream in streams:
            for entry in self.entries(stream, reader, self.cursor(reader, stream).offered, whole=whole):
                if entry.seq not in offered:
                    break
                positions[stream] = entry.seq
        return positions

    def heard(self, agent: str | None) -> int:
        """The largest hops offered to this agent's turn or landed in it, or -1 when nothing has been."""
        row = self.db.execute("SELECT hops FROM v_deliveries_heard WHERE agent = ?", (agent,)).fetchone()
        return -1 if row is None else row["hops"]

    def blocked(self, agent: str) -> str | None:
        row = self.db.execute("SELECT why FROM v_deliveries_blocked WHERE agent = ?", (agent,)).fetchone()
        return None if row is None else row["why"]

    def any_blocked(self) -> bool:
        """Whether a budget has refused a wake that nothing has given another try."""
        return self.db.execute("SELECT 1 FROM v_deliveries_blocked LIMIT 1").fetchone() is not None

    def offer(self, input: int) -> Offered | None:
        row = self.db.execute("SELECT * FROM v_deliveries_offers WHERE input = ?", (input,)).fetchone()
        if row is None:
            return None
        positions = json.loads(row["positions"])
        return Offered(row["reader"], row["how"], positions, bool(row["delivered"]), row["hops"], bool(row["asked"]))

    def unconfirmed(self, reader: str, anchor: str) -> list[int]:
        """The offers to `reader` made under the call `anchor` names that its harness has not said it took, oldest
        first."""
        rows = self.db.execute(
            "SELECT input FROM v_deliveries_offers WHERE reader = ? AND anchor = ? AND delivered = 0 ORDER BY input",
            (reader, anchor),
        )
        return [row["input"] for row in rows]

    def unlanded(self, reader: str) -> bool:
        """Whether the harness of `reader` took a handover it has not said landed, which a turn that stopped on its own
        lands in the turn that follows."""
        row = self.db.execute(
            "SELECT 1 FROM v_deliveries_offers WHERE reader = ? AND taken = 1 AND delivered = 0 LIMIT 1", (reader,)
        ).fetchone()
        return row is not None

    def launch(self, reader: str) -> int | None:
        """The offer that launched the harness `reader` runs now, while its harness has not said it took any input."""
        row = self.db.execute("SELECT input FROM v_deliveries_launch WHERE agent = ?", (reader,)).fetchone()
        return None if row is None else row["input"]


class _Reach(NamedTuple):
    """Where one message goes. `generation` is the group's, and `human` names a person to bring it to."""

    channel: Channel
    readers: tuple[str, ...]
    generation: int | None = None
    human: str | None = None


def _audience(txn: Txn, stream: str) -> _Reach:
    """A message's settings and its audience at this commit."""
    channel = txn.view(Channels).get(stream)
    if stream.startswith("inbox/"):
        name = stream.removeprefix("inbox/")
        principal = txn.view(Principals).named(name)
        if principal is None:
            raise Refused("not_found", f"nobody is called {name}")
        if principal.state != "live":
            agent = txn.view(Agents).get(name)
            raise Refused("undeliverable", f"{name} has ended: {agent.status}" if agent else f"{name} has left")
        if channel is None and principal.kind not in ("human", "program"):
            raise Refused("not_found", f"{name} has no inbox")
        human = principal.id if principal.kind == "human" else None
        return _Reach(channel or Channel(stream=stream, kind="inbox"), (name,), human=human)
    if channel is None:
        raise Refused("not_found", f"no channel {stream}")
    if stream.startswith("channel/+"):
        group = stream.removeprefix("channel/+")
        generation = txn.view(Stamps).version_of(f"group/{group}")
        return _Reach(channel, txn.view(Groups).get(group).members, generation)
    grants = txn.view(Grants)
    live = txn.view(Principals).select(txn.me, "all")
    readers = (p.name for p in live if p.kind == "agent" and grants.permits(p, channel.reading, channel.object))
    return _Reach(channel, tuple(readers))


def chain_of(txn: Txn, reader: str, entries: Sequence[Entry]) -> dict[str, Any]:
    """What an offer of these entries carries into the turn that hears them: the largest hops, and whether the
    reader's parent asked it something, by a message of its own to the reader's inbox that it was never offered."""
    agent = txn.view(Agents).get(reader)
    parent = None if agent is None or agent.parent is None else address(agent.parent)
    inbox = f"inbox/{reader}"
    offered = txn.view(Deliveries).cursor(reader, inbox).offered
    new = [entry for entry in entries if entry.seq > offered and entry.stream == inbox]
    return {
        "hops": max((entry.hops for entry in entries), default=0),
        "asked": any(entry.sender == parent for entry in new),
    }


def _hops(txn: Txn, cause: Sequence[int], subject: str | None, follows: int) -> int:
    """One hop more than anything this followed from."""
    if txn.me.kind == "human":
        return 0
    deliveries = txn.view(Deliveries)
    heard = deliveries.heard(subject or (txn.me.name if txn.me.kind == "agent" else None))
    return max(follows, heard, *(entry.hops for entry in deliveries.entries_at(cause))) + 1


def post(
    txn: Txn,
    stream: str,
    gist: str,
    *,
    body: str | None = None,
    thread: str | None = None,
    reply_to: str | None = None,
    cause: Sequence[int] = (),
    carries: Event | None = None,
    based_on: Sequence[str] = (),
    subject: str | None = None,
    wake: bool | None = None,
    answers: bool = False,
    follows: int = -1,
) -> Event:
    """Journal one entry for its audience. A person's message to an agent steers, whatever the reader's setting. The
    runtime posts here too: a report about a `subject`, which wakes its reader only while that agent was asked
    something, and `answers` it, or to `wake` the reader regardless, or with False to leave it for the reader's next
    turn. `carries` is the event whose words the entry repeats, which is its cause and the ref it is shown by. `follows`
    is the hops of what a post follows when no `cause` can say so, as for a wait's notice."""
    cause = (*cause, *(() if carries is None else (carries.seq,)))
    channel, readers, generation, human = _audience(txn, stream)
    by_runtime = subject is not None or wake is not None or txn.me.kind == "runtime"
    if txn.me.kind == "human" and channel.kind == "inbox" and not by_runtime:
        channel = channel.model_copy(update={"delivery": "steer"})
    audience = readers if channel.kind == "inbox" else tuple(reader for reader in readers if reader != txn.me.name)
    if channel.depth is not None and not by_runtime:
        depth = txn.view(Deliveries).depth(readers[0], stream)
        if depth >= channel.depth:
            raise Refused("queue_full", {"receipt": "full", "depth": depth, "cap": channel.depth})

    hops = _hops(txn, cause, subject, follows)
    max_hops = txn.view(SessionRecord).settings().limits.max_hops
    past_hops = max_hops is not None and hops > max_hops
    setting = "wake" if wake else channel.delivery
    about = None if subject is None else txn.view(Agents).get(subject)

    def wants(mode: Injection) -> bool:
        return mode in WAKING and wake is not False

    def landing(mode: Injection) -> Injection:
        wakes = wants(mode) and not past_hops and (wake or about is None or about.asked)
        return "next-turn" if mode in WAKING and not wakes else mode

    if channel.notify == "threads":
        concerns = _concerns(txn, stream, audience, gist, thread)
        modes = {reader: _handed(txn, channel, reader, reader in concerns) for reader in audience}
    else:
        concerns, modes = {}, dict.fromkeys(audience, setting)
    delivery = landing(setting)
    event = txn.emit(
        "message.sent",
        stream,
        gist=gist,
        agent=subject,
        cause=cause,
        based_on=based_on,
        refs=[ref for ref in (body, reply_to) if ref is not None],
        correlation=thread,
        runtime=by_runtime,
        data={
            "sender": "runtime" if by_runtime else f"@{txn.me.name}",
            "body": body,
            "thread": thread,
            "reply_to": reply_to,
            "hops": hops,
            "subject": subject,
            "answers": answers,
            "audience": audience,
            "generation": generation,
            "delivery": delivery,
            "deliveries": {reader: landing(mode) for reader, mode in modes.items() if landing(mode) != delivery},
            "concerns": {reader: why for reader, why in concerns.items() if why is not None},
            "coalesce": channel.coalesce,
            "mention": human,
            "carries": None if carries is None else f"{carries.stream}@{carries.version}",
        },
        v=4,
    )
    if past_hops:
        for reader in (reader for reader, mode in modes.items() if wants(mode)):
            _past_hops(txn, reader, hops, event.data["carries"] or f"{event.stream}@{event.version}")
    return event


def _concerns(txn: Txn, stream: str, audience: Sequence[str], gist: str, thread: str | None) -> dict[str, str | None]:
    """In a `threads` topic, each reader an entry concerns, with why: `mention` for one its gist names as `@name`,
    `thread` for one who wrote in its thread, and None for every reader of an entry that starts a thread."""
    wrote = set() if thread is None else txn.view(Deliveries).wrote_in(stream, thread)
    concerns: dict[str, str | None] = {}
    for reader in audience:
        if re.search(rf"(?<![\w@.-])@{re.escape(reader)}(?![\w-]|\.[\w-])", gist):
            concerns[reader] = "mention"
        elif f"@{reader}" in wrote:
            concerns[reader] = "thread"
        elif thread is None:
            concerns[reader] = None
    return concerns


def _handed(txn: Txn, channel: Channel, reader: str, concerned: bool) -> Injection:
    """How a `threads` topic hands an entry to one reader: by the channel's delivery, or by the reader's inbox's where
    that is sooner and the sender may message that inbox, which is no reach it lacked; `pull` if it is no concern."""
    if not concerned:
        return "pull"
    inbox = txn.view(Channels).get(f"inbox/{reader}")
    if inbox is None or not txn.view(Grants).permits(txn.me, "message.send", inbox.stream):
        return channel.delivery
    return max(channel.delivery, inbox.delivery, key=_SOONER.index)


def _past_hops(txn: Txn, reader: str, hops: int, ref: str) -> None:
    """A wake past `max_hops` is refused, shown in attention, and its entry waits for the next turn."""
    data = {"why": "hops", "hops": hops, "limit": txn.view(SessionRecord).settings().limits.max_hops, "ref": ref}
    txn.emit("wake.refused", f"wake/{reader}", gist=f"wake of {reader} past max_hops", agent=reader, data=data)


def restore_wakes(txn: Txn, reader: str, entries: Sequence[Entry]) -> None:
    """Let entries a wait held back from waking their reader wake it now, as any wake does, within `max_hops`. Each is
    a wake of its own, so one the reader reads first wakes nobody."""
    max_hops = txn.view(SessionRecord).settings().limits.max_hops
    within = [entry.seq for entry in entries if max_hops is None or entry.hops <= max_hops]
    for entry in entries:
        if entry.seq not in within:
            _past_hops(txn, reader, entry.hops, entry.ref)
    if within:
        data = {"entries": within}
        gist = f"wake of {reader} restored"
        txn.emit("wake.restored", f"wake/{reader}", gist=gist, agent=reader, data=data, runtime=True, v=2)


def announce(txn: Txn, channel: Channel, gist: str, write: Event) -> None:
    """Tell a queue's or board's readers of a write as an entry, shown by the write's own ref, so `delivery` works as
    it does on a topic. It announces work and never assigns it. `pull` wants no telling, and an entry nobody takes
    would pile up unread."""
    if channel.delivery != "pull":
        post(txn, channel.stream, gist[:GIST_LIMIT], carries=write)


class Send(Args):
    to: Annotated[str, Field(description="`@agent`, `#channel` or `+group`.")]
    gist: Gist
    body: Body = None
    thread: Annotated[str | None, Field(max_length=512, description="A thread id. `reply_to` sets it for you.")] = None
    reply_to: Annotated[str | None, Field(max_length=512, description="The `ref` of the entry you answer.")] = None
    based_on: BasedOn = ()


def _reads_whole(txn: Txn, stream: str) -> bool:
    """Whether the caller reads this stream entire, and not only the entries whose audience held it."""
    channel = txn.view(Channels).get(stream)
    return txn.me.kind != "agent" or (channel is not None and channel.history == "full")


def _replied(txn: Txn, ref: str) -> Entry:
    """The entry readers were shown by `ref`, if the caller wrote it or may read it. A miss and a denial answer alike,
    so a ref is no oracle."""
    deliveries = txn.view(Deliveries)
    for entry in deliveries.shown_by(ref):
        stream = entry.stream
        if entry.sender == f"@{txn.me.name}" or (
            txn.view(Grants).permits(txn.me, "message.read", stream)
            and (_reads_whole(txn, stream) or deliveries.addressed(txn.me.name, stream, entry.seq))
        ):
            return entry
    raise Refused("not_found", f"no message {ref}")


@op("message.send", on=lambda a: stream_of(a.to), tool=True)
def send(txn: Txn, a: Send) -> dict[str, Any]:
    """Send to `@agent`, `#channel` or `+group`. `gist`, at most 280 characters, is what readers see first; put anything
    longer in `body`. To reply, set `to` to the entry's `sender` and `reply_to` to its `ref`. A `threads` topic hands a
    reply to those in its thread, and an entry to whom its `gist` names as `@agent`. Refused `not_permitted`
    when you cannot reach the target. Call `peers` for agents, `channel.list` for channels. `undeliverable` when the
    agent has ended: tell someone else. `queue_full` when its inbox is full: try later. `not_found` when `reply_to`
    names nothing you wrote or can read. `conflict` once the session is closing, when it would reach nobody."""
    session = txn.view(SessionRecord)
    if not session.accepting():
        raise Refused(
            "conflict", f"the session is {session.state()}, so nothing new starts and this would reach nobody"
        )
    thread, cause = a.thread, ()
    if a.reply_to is not None:
        replied = _replied(txn, a.reply_to)
        thread = thread or replied.thread or replied.ref
        cause = (replied.seq,)
    stream = stream_of(a.to)
    based_on = cited(txn, a.based_on)
    event = post(txn, stream, a.gist, body=a.body, thread=thread, reply_to=a.reply_to, cause=cause, based_on=based_on)
    data = event.data
    return {
        "ref": f"{stream}@{event.version}",
        "seq": event.seq,
        "hops": data["hops"],
        "audience": len(data["audience"]),
    }


def ack(txn: Txn, reader: str, stream: str, upto: int) -> None:
    """Move past what the agent saw: a tool's result, or a handover a driver confirmed. So a made-up number, or a read
    while an offer is in flight, acks nothing unshown."""
    cursor = txn.view(Deliveries).cursor(reader, stream)
    upto = min(upto, cursor.offered, max(cursor.shown, cursor.delivered))
    if upto > cursor.acked:
        data = {"stream": stream, "upto": upto}
        txn.emit("message.acked", f"cursor/{reader}", gist=f"{stream} acked to {upto}", agent=reader, data=data)


class Read(Args):
    channel: Annotated[str | None, Field(description="`#channel` or `+group`; your own inbox if left out.")] = None
    after: Annotated[Seq | None, Field(description="A `cursor` from an earlier read.")] = None
    limit: Annotated[int, Field(ge=1, le=DIGEST_ITEMS, description="The most entries to return.")] = DIGEST_ITEMS
    sender: Annotated[AgentName | None, Field(description="Only entries from this agent.")] = None
    thread: Annotated[str | None, Field(description="Only entries of this thread.")] = None
    bodies: Annotated[bool, Field(description="Add each body's `text`.")] = False


class _Shown(NamedTuple):
    """An entry as a reader gets it, and what showing it exposed."""

    entry: Entry
    row: dict[str, Any]
    exposed: list[Exposed]


def _show(txn: Txn, entry: Entry, *, bodies: bool) -> _Shown:
    row = entry.shown()
    exposed = [Exposed.gist(entry.ref, entry.gist)]
    if bodies and entry.body is not None:
        row["text"] = None  # A surface fetches what an op may not read.
        data = inline_body(txn, entry.body)
        text = None if data is None else decoded(data)
        if data is not None and text is not None and size_of({**row, "text": text}) <= RESULT_LIMIT:
            row["text"] = text
            exposed.append(Exposed.of(entry.ref, "body", data))
    return _Shown(entry, row, exposed)


@op("message.read", on=lambda a: None, exposes=True, tool=True)
def read(txn: Txn, a: Read) -> dict[str, Any]:
    """Read your inbox, or `#channel` or `+group`, past `after`, a `cursor` from an earlier read, which an agent's read
    acks. Left out, an agent reads on from where it left off. `sender` and `thread` filter, and a filtered read leaves
    unread what it skipped. `bodies` adds body `text`, recorded apart from gists; a long one comes back cut, with `rest`
    a ref, and past what one result holds `text` is null. Pass `rest` or the entry's `ref` to `blob.get`. `behind`
    counts what is left, up to 4096. Refused `not_permitted` when you do not read this channel. Call `channel.list` to
    see yours. `invalid` for an `after` past every event: leave it out."""
    stream = stream_of(a.channel) if a.channel else f"inbox/{txn.me.name}"
    txn.view(Grants).authorize(txn.me, read, stream)
    deliveries = txn.view(Deliveries)
    reader = txn.me.name if txn.me.kind == "agent" else None
    whole = _reads_whole(txn, stream)
    after = checked_after(txn, a.after)
    start = deliveries.cursor(reader, stream).offered if after is None else after
    if reader is not None:
        ack(txn, reader, stream, start)

    def wanted(entry: Entry) -> bool:
        in_thread = a.thread is None or a.thread in (entry.thread, entry.ref)
        return in_thread and (a.sender is None or a.sender in (entry.sender.removeprefix("@"), entry.subject))

    def window(past: int) -> Iterator[Entry]:
        return islice(deliveries.entries(stream, reader, past, whole=whole), _SCAN_LIMIT)

    matching = islice(filter(wanted, window(start)), a.limit)
    shown = fitted((_show(txn, entry, bodies=a.bodies) for entry in matching), show=lambda item: item.row)
    entries = [item.entry for item in shown]
    expose_read(
        txn,
        [exposed for item in shown for exposed in item.exposed],
        positions=None if reader is None else deliveries.stops(reader, entries, whole=whole),
        **chain_of(txn, txn.me.name, entries),
    )
    cursor = entries[-1].seq if entries else start
    left = list(window(cursor))
    if not entries and len(left) == _SCAN_LIMIT:  # A whole window matched nothing, so go on from past it.
        cursor = left[-1].seq
        left = list(window(cursor))
    page = {"entries": [item.row for item in shown], "cursor": cursor, "behind": len(left)}
    if entries or left or reader is None or a.after is not None:  # What a filter passed over is new.
        return page
    before, handed = deliveries.handed(reader, stream)
    refs = [entry.ref for entry in handed if wanted(entry)]
    return {**page, "next": _ALREADY_HANDED.format(refs=", ".join(refs), after=before)} if refs else page
