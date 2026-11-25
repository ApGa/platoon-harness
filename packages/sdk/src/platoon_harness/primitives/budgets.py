"""Budgets: limits, reservations, and what each turn turned out to cost."""

import json
from typing import Annotated, Any, Literal, NamedTuple, get_args

from pydantic import Field

from platoon_harness.kernel import NAME, Args, Event, Refused, Stamps, Timer, Txn, View, fold, op

Unit = Literal["tokens", "usd", "turns", "agents", "wall", "calls"]
Label = Literal["provider", "estimated", "lower_bound", "unavailable"]

_FROM_BEST = ("counted", *get_args(Label))
_METERED = ("tokens", "usd")
_UNMEASURED = ("lower_bound", "unavailable")


def _weaker(one: str, other: str) -> str:
    return max(one, other, key=_FROM_BEST.index)


class _Scope(NamedTuple):
    limits: dict[str, float]
    estimate: dict[str, float]
    since: float


def _charges(held: dict[str, float], seen: dict[str, tuple[float, str]]) -> list[dict[str, Any]]:
    """What a turn is charged in each metered unit. One nobody measured whole, a lower bound among them, is charged what
    was measured plus its estimate, which errs high, and with no estimate it states a bound, or no amount at all."""
    charges = []
    for unit in _METERED:
        amount, label = seen.get(unit, (0.0, "unavailable"))
        unmeasured = label in _UNMEASURED
        if unmeasured and held.get(unit):
            amount, label = amount + held[unit], "estimated"
        charges.append({"unit": unit, "amount": amount, "label": label, "unmeasured": int(unmeasured)})
    return charges


class Budgets(View):
    """Limits per scope, `shared` or `role:x`. Spending is also kept per `agent:x`, for the roster, and when the session
    ended, which no wall time is spent past."""

    version = 5
    schema = """
    CREATE TABLE v_budgets(
        scope TEXT PRIMARY KEY,
        limits TEXT NOT NULL,
        estimate TEXT NOT NULL,
        since REAL NOT NULL
    ) WITHOUT ROWID, STRICT;
    CREATE TABLE v_budgets_spent(
        scope TEXT NOT NULL,
        unit TEXT NOT NULL,
        amount REAL NOT NULL,
        label TEXT NOT NULL,
        unmeasured INTEGER NOT NULL,
        PRIMARY KEY (scope, unit)
    ) WITHOUT ROWID, STRICT;
    CREATE TABLE v_budgets_reserved(
        agent TEXT NOT NULL,
        unit TEXT NOT NULL,
        role TEXT NOT NULL,
        amount REAL NOT NULL,
        waking INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (agent, unit)
    ) WITHOUT ROWID, STRICT;
    CREATE TABLE v_budgets_turn(
        agent TEXT NOT NULL,
        unit TEXT NOT NULL,
        amount REAL NOT NULL,
        label TEXT NOT NULL,
        PRIMARY KEY (agent, unit)
    ) WITHOUT ROWID, STRICT;
    CREATE TABLE v_budgets_ended(id INTEGER PRIMARY KEY CHECK (id = 1), at REAL) STRICT;
    CREATE TABLE v_budgets_roles(agent TEXT PRIMARY KEY, role TEXT NOT NULL) WITHOUT ROWID, STRICT;
    """

    @fold("budget.set")
    def limits_set(self, event: Event) -> None:
        data = event.data
        self.db.execute(
            "INSERT OR REPLACE INTO v_budgets VALUES (?, ?, ?, ?)",
            (data["scope"], json.dumps(data["limits"]), json.dumps(data["estimate"]), event.wall_time),
        )

    @fold("session.closed", "session.cancelled")
    def session_ending(self, event: Event) -> None:
        self.db.execute("INSERT OR IGNORE INTO v_budgets_ended(id) VALUES (1)")

    @fold("session.stopped")
    def session_stopped(self, event: Event) -> None:
        """A session that was closing or cancelled has ended once its owner stops, as nothing more of it will run."""
        self.db.execute("UPDATE v_budgets_ended SET at = ? WHERE at IS NULL", (event.wall_time,))

    def session_ended(self) -> float | None:
        """When the session ended, or None while more of it can run."""
        row = self.db.execute("SELECT at FROM v_budgets_ended").fetchone()
        return None if row is None else row["at"]

    @fold("budget.reserved")
    def reserved(self, event: Event) -> None:
        role = event.data["role"]
        self.db.execute("INSERT OR IGNORE INTO v_budgets_roles VALUES (?, ?)", (event.agent, role))
        for unit, amount in event.data["amounts"].items():
            self.db.execute(
                "INSERT INTO v_budgets_reserved(agent, unit, role, amount) VALUES (?, ?, ?, ?) "
                "ON CONFLICT DO UPDATE SET amount = max(amount, excluded.amount)",
                (event.agent, unit, role, amount),
            )

    @fold("agent.woken", "turn.started")
    def turn_coming(self, event: Event) -> None:
        """A reservation is a wake's until its turn starts, and only a wake's can come back when a handover fails."""
        waking = event.type == "agent.woken"
        self.db.execute("UPDATE v_budgets_reserved SET waking = ? WHERE agent = ?", (waking, event.agent))

    @fold("usage.reported")
    def usage(self, event: Event) -> None:
        """A unit with no amount still says how well the turn is known, when its label says it is not known whole."""
        for unit in _METERED:
            if (amount := event.data[unit]) is not None or event.data["label"] in _UNMEASURED:
                self._seen(event.agent, unit, amount or 0.0, event.data["label"])

    def _seen(self, agent: str | None, unit: str, amount: float, label: str) -> None:
        row = self.db.execute("SELECT label FROM v_budgets_turn WHERE agent = ? AND unit = ?", (agent, unit)).fetchone()
        label = _weaker(label, row["label"]) if row else label
        self.db.execute(
            "INSERT INTO v_budgets_turn VALUES (?, ?, ?, ?) "
            "ON CONFLICT DO UPDATE SET amount = amount + excluded.amount, label = excluded.label",
            (agent, unit, amount, label),
        )

    @fold("model.called")
    def called(self, event: Event) -> None:
        """A model call of a turn spends one of `calls` as it is reported, not at the turn's end: one its harness gave
        a purpose of its own, such as a compaction's, is no turn's. An agent's role is the one its spawn reserved."""
        if event.data.get("purpose") is None:
            row = self.db.execute("SELECT role FROM v_budgets_roles WHERE agent = ?", (event.agent,)).fetchone()
            self._charge(row and row["role"], event.agent, "calls", 1.0, "counted")

    @fold("budget.reconciled")
    def reconciled(self, event: Event) -> None:
        for charge in event.data["charges"]:
            self._charge(event.data["role"], event.agent, **charge)
        self.db.execute("DELETE FROM v_budgets_reserved WHERE agent = ? AND unit != 'agents'", (event.agent,))
        self.db.execute("DELETE FROM v_budgets_turn WHERE agent = ?", (event.agent,))

    @fold("agent.started")
    def started(self, event: Event) -> None:
        row = self.db.execute(
            "SELECT role, amount FROM v_budgets_reserved WHERE agent = ? AND unit = 'agents'", (event.agent,)
        ).fetchone()
        if row is not None:
            self._charge(row["role"], event.agent, "agents", row["amount"], "counted")
            self.db.execute("DELETE FROM v_budgets_reserved WHERE agent = ? AND unit = 'agents'", (event.agent,))

    @fold("turn.lost")
    def lost(self, event: Event) -> None:
        """Nobody measured a lost turn whole, whatever it reported, so it is charged as any such turn is."""
        rows = self.db.execute(
            "SELECT * FROM v_budgets_reserved WHERE agent = ? AND unit != 'agents'", (event.agent,)
        ).fetchall()
        held = {row["unit"]: row["amount"] for row in rows}
        seen = {unit: (amount, "unavailable") for unit, (amount, _) in self.turn_usage(event.agent or "").items()}
        for role in {row["role"] for row in rows}:
            for charge in _charges(held, seen):
                self._charge(role, event.agent, **charge)
            if "turns" in held:
                self._charge(role, event.agent, "turns", held["turns"], "counted")
        self.db.execute("DELETE FROM v_budgets_reserved WHERE agent = ? AND unit != 'agents'", (event.agent,))
        self.db.execute("DELETE FROM v_budgets_turn WHERE agent = ?", (event.agent,))

    @fold("effect.failed", "effect.cancelled")
    def wake_failed(self, event: Event) -> None:
        if event.data["kind"] == "deliver":
            self.db.execute(
                "DELETE FROM v_budgets_reserved WHERE agent = ? AND unit != 'agents' AND waking = 1", (event.agent,)
            )

    @fold("agent.ended")
    def ended(self, event: Event) -> None:
        self.db.execute("DELETE FROM v_budgets_reserved WHERE agent = ?", (event.agent,))
        self.db.execute("DELETE FROM v_budgets_turn WHERE agent = ?", (event.agent,))

    def _charge(
        self, role: str | None, agent: str | None, unit: str, amount: float, label: str, unmeasured: int = 0
    ) -> None:
        for scope in ("shared", *([f"role:{role}"] if role else ()), f"agent:{agent}"):
            row = self.db.execute(
                "SELECT label FROM v_budgets_spent WHERE scope = ? AND unit = ?", (scope, unit)
            ).fetchone()
            self.db.execute(
                "INSERT INTO v_budgets_spent VALUES (?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET "
                "amount = amount + excluded.amount, label = excluded.label, "
                "unmeasured = unmeasured + excluded.unmeasured",
                (scope, unit, amount, _weaker(label, row["label"]) if row else label, unmeasured),
            )

    def _scope(self, scope: str) -> _Scope | None:
        row = self.db.execute("SELECT * FROM v_budgets WHERE scope = ?", (scope,)).fetchone()
        if row is None:
            return None
        return _Scope(json.loads(row["limits"]), json.loads(row["estimate"]), row["since"])

    def spent(self, scope: str, unit: str) -> tuple[float, str, int]:
        """The amount spent, its weakest label, and how many turns went unmeasured."""
        row = self.db.execute("SELECT * FROM v_budgets_spent WHERE scope = ? AND unit = ?", (scope, unit)).fetchone()
        return (0.0, "counted", 0) if row is None else (row["amount"], row["label"], row["unmeasured"])

    def held(self, scope: str, unit: str) -> float:
        """What is reserved in a scope and not yet reconciled."""
        role = scope.removeprefix("role:")
        row = self.db.execute(
            "SELECT coalesce(sum(amount), 0) AS held FROM v_budgets_reserved "
            "WHERE unit = ? AND (? = 'shared' OR role = ?)",
            (unit, scope, role),
        ).fetchone()
        return row["held"]

    def reservation(self, agent: str) -> dict[str, float]:
        rows = self.db.execute("SELECT unit, amount FROM v_budgets_reserved WHERE agent = ?", (agent,))
        return {row["unit"]: row["amount"] for row in rows}

    def turn_usage(self, agent: str) -> dict[str, tuple[float, str]]:
        rows = self.db.execute("SELECT * FROM v_budgets_turn WHERE agent = ?", (agent,))
        return {row["unit"]: (row["amount"], row["label"]) for row in rows}

    def estimate(self, role: str | None = None) -> dict[str, float]:
        """One turn's estimate: the shared one, with a role's own over it."""
        shared, own = self._scope("shared"), None if role is None else self._scope(f"role:{role}")
        return {**(shared.estimate if shared else {}), **(own.estimate if own else {})}

    def _past_wall(self, found: _Scope, limit: float, now: float) -> bool:
        return now - found.since >= limit

    def _check_limit(self, scope: str, found: _Scope, unit: str, limit: float, want: float, now: float) -> None:
        if unit == "wall":
            if self._past_wall(found, limit, now):
                raise Refused("over_budget", {"scope": scope, "unit": unit, "limit": limit})
            return
        spent, label, unmeasured = self.spent(scope, unit)
        if label == "unavailable":
            turns, them = ("1 turn", "it") if unmeasured == 1 else (f"{unmeasured} turns", "them")
            why = (
                f"{turns} of {unit} went unmeasured before {scope} had an estimate to charge {them}, so its {unit} "
                "limit cannot hold, however high: remove it"
            )
            raise Refused("unavailable", {"scope": scope, "unit": unit, "detail": why})
        held = self.held(scope, unit)
        if spent >= limit or spent + held + want > limit:
            raise Refused("over_budget", {"scope": scope, "unit": unit, "limit": limit, "spent": spent, "held": held})

    def check(self, role: str, wanted: dict[str, float], now: float) -> None:
        """Refuse `over_budget` past a limit, and `unavailable` when what a limit holds on has no amount, each naming
        the scope and the unit."""
        for scope in ("shared", f"role:{role}"):
            if (found := self._scope(scope)) is not None:
                for unit, limit in found.limits.items():
                    self._check_limit(scope, found, unit, limit, wanted.get(unit, 0.0), now)

    def calls(self, role: str | None) -> list[tuple[str, float, float]]:
        """Each `calls` limit over an agent of `role`, the shared one first, with what is spent of it."""
        over = []
        for scope in ("shared", *([f"role:{role}"] if role else ())):
            found = self._scope(scope)
            if found is not None and "calls" in found.limits:
                over.append((scope, found.limits["calls"], self.spent(scope, "calls")[0]))
        return over

    def exhausted(self, now: float) -> bool:
        """Whether the shared budget has run out, which stops every kind of session. A reservation spends nothing."""
        found = self._scope("shared")
        if found is None:
            return False
        return any(
            self._past_wall(found, limit, now) if unit == "wall" else self.spent("shared", unit)[0] >= limit
            for unit, limit in found.limits.items()
        )

    def status(self, now: float) -> list[dict[str, Any]]:
        """Each limit and what is spent against it, which for `wall` is the time since it was set, up to when the
        session ended, once it has."""
        scopes = self.db.execute("SELECT scope FROM v_budgets ORDER BY scope").fetchall()
        until = now if (ended := self.session_ended()) is None else min(now, ended)
        rows = []
        for scope in (row["scope"] for row in scopes):
            found = self._scope(scope)
            assert found is not None
            for unit, limit in found.limits.items():
                elapsed = (until - found.since, "counted", 0)
                spent, label, unmeasured = elapsed if unit == "wall" else self.spent(scope, unit)
                rows.append(
                    {
                        "scope": scope,
                        "unit": unit,
                        "limit": limit,
                        "spent": spent,
                        "held": self.held(scope, unit),
                        "label": label,
                        "unmeasured": unmeasured,
                    }
                )
        return rows

    def usage_of(self, scope: str) -> dict[str, dict[str, Any]]:
        """What `shared` or one `agent:x` has spent, with labels and how many turns nobody measured whole: a unit no
        amount could be stated for has none."""
        rows = self.db.execute("SELECT * FROM v_budgets_spent WHERE scope = ? AND unit != 'agents'", (scope,))
        return {
            row["unit"]: {
                "amount": None if row["label"] == "unavailable" else row["amount"],
                "label": row["label"],
                "unmeasured": row["unmeasured"],
            }
            for row in rows
        }


def reserve(txn: Txn, agent: str, role: str, *, turn: bool = True, **extra: float) -> None:
    """Hold what `extra` names, and one turn's estimate if a turn is coming, against every limit, or refuse. An agent
    holds one turn's, since it runs one at a time, so what it holds already goes toward this."""
    budget = txn.view(Budgets)
    amounts = {**(budget.estimate(role) | {"turns": 1.0} if turn else {}), **extra}
    held = budget.reservation(agent)
    budget.check(role, {unit: amount - held.get(unit, 0.0) for unit, amount in amounts.items()}, txn.now)
    data = {"role": role, "amounts": amounts}
    txn.emit("budget.reserved", f"budget/agent:{agent}", gist=f"{agent} reserved", agent=agent, data=data)


def reconcile(txn: Txn, agent: str, role: str) -> None:
    """Turn end: charge what was measured and return the rest. A unit nobody measured whole is charged what was
    measured plus the turn's estimate, labelled `estimated`."""
    budget = txn.view(Budgets)
    held, seen = budget.reservation(agent), budget.turn_usage(agent)
    held.pop("agents", None)
    if not held and not seen:
        return
    charges = _charges(held, seen)
    if "turns" in held:
        charges.append({"unit": "turns", "amount": 1.0, "label": "counted", "unmeasured": 0})
    data = {"role": role, "charges": charges}
    txn.emit("budget.reconciled", f"budget/agent:{agent}", gist=f"{agent} reconciled", agent=agent, data=data)


class SetBudget(Args):
    scope: Annotated[
        str, Field(pattern=rf"^(shared|role:{NAME})$", description="`shared`, or `role:<name>` for one role's.")
    ] = "shared"
    limits: Annotated[
        dict[Unit, Annotated[float, Field(gt=0, strict=False)]],
        Field(description='A limit per unit, such as `{"usd": 5, "wall": 1800}`, with `wall` in seconds.'),
    ] = {}
    estimate: Annotated[
        dict[Literal["tokens", "usd"], Annotated[float, Field(gt=0, strict=False)]],
        Field(
            description="What a turn is reserved before it is measured, per unit, and charged on top of what was "
            "measured when nobody measured it whole. A `tokens` or `usd` limit needs one."
        ),
    ] = {}


@op("budget.set", on=lambda a: f"budget/{a.scope}")
def set_budget(txn: Txn, a: SetBudget) -> None:
    """Set a scope's limits and turn estimate, replacing what it had whole. Refused `invalid` for a `tokens` or `usd`
    limit with no estimate in that unit, its own or, for a role, the shared one, which a turn nobody measured whole
    could not be charged."""
    known = {**(txn.view(Budgets).estimate() if a.scope != "shared" else {}), **a.estimate}
    if missing := [unit for unit in _METERED if unit in a.limits and unit not in known]:
        raise Refused("invalid", f"a {missing[0]} limit needs an estimate in {missing[0]}")
    stream = f"budget/{a.scope}"
    txn.emit("budget.set", stream, gist=f"budget set for {a.scope}", data=a, v=2)
    if a.scope == "shared" and "wall" in a.limits:
        key = f"{stream}/{txn.view(Stamps).version_of(stream)}"
        timer = Timer(due=txn.now + a.limits["wall"], op="budget.lapse", args={}, key=key)
        txn.emit("timer.set", f"timer/{key}", gist=f"timer {key} set", data=timer)


@op("budget.status", query=True)
def budget_status(txn: Txn, a: Args) -> list[dict[str, Any]]:
    """Each limit with what is spent, held, and how well that is known."""
    return txn.view(Budgets).status(txn.now)
