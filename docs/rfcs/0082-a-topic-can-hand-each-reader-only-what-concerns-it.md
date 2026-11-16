# RFC 0082: A topic can hand each reader only what concerns it

| | |
|---|---|
| Status | Draft, 2026-11-16 |
| Created | 2026-11-16 |
| Authors | Ian Wu (`IanYHWu`) |
| Builds on | [`primitives/messages.py`](../../packages/sdk/src/platoon_harness/primitives/messages.py), [`primitives/channels.py`](../../packages/sdk/src/platoon_harness/primitives/channels.py), [`primitives/delivery.py`](../../packages/sdk/src/platoon_harness/primitives/delivery.py), [`tools/surface.py`](../../packages/sdk/src/platoon_harness/tools/surface.py), [architecture section 7](../architecture.md#7-primitive-semantics) and [RFC 0007](0007-topology-as-grants.md) |
| Discussion | Open |
| Implementation | `feat: Let a topic hand each reader only what concerns it` |

## Summary

A topic takes `notify`, `all` by default, which hands every entry to every reader by the channel's `delivery`, as every topic
does now. With `notify = "threads"`, an entry concerns a reader when it starts a thread, when it is in a thread that reader wrote
in, or when its gist names that reader as `@name`; an entry is handed over only to the readers it concerns, and stays for the
others to read. What concerns a reader is handed over by the channel's `delivery`, or as a direct message from its sender would
be where that is sooner and its sender may message that reader. A notice says when an entry mentions its reader or is in a
thread its reader wrote in. `channel.create` takes `notify`, and `@agent` among its readers and writers, naming one agent its
creator may message, so an agent can make a named conversation with the peers it chooses.

## Motivation

A topic hands each entry to every reader. In a team of peers that talk in a few shared topics, that is every reply in every
thread to every peer, so a busy topic is either noise to all, or set to `pull` and heard by none. The people who need a reply
are the ones in its thread, and the one it names.

An agent cannot make a conversation with the peers it chooses. `channel.create` takes selectors, which are relations, and in a
team of peers every relation that reaches one peer reaches all of them; and what an agent creates is delivered `next-turn` at
most, since `delivery` is the reader's and an agent cannot buy a wake. A conversation its members hear only when a turn starts is
not one an agent that works in one long turn hears at all.

A notice says only `ref from sender: gist`. A reader cannot tell a reply to its own question, or a message that names it, from
any other entry in the channel.

## Proposal

- **`notify`** is a topic's setting, `all` or `threads`, set in the team file under `[topology.channels.<name>]` and by
  `channel.create`. A queue or board refuses it `invalid`, since an announce starts no thread.
- **What concerns a reader.** In a `threads` topic an entry concerns a reader of its audience when it starts a thread, having
  no `thread`; when its `thread` is one that reader wrote in, by writing the entry the thread is named by or any entry in it; or
  when its gist names that reader as `@name`. The sender is in no audience of its own, so nothing concerns it.
- **How it is handed over.** An entry that concerns a reader is handed over by the channel's `delivery`, or by that reader's
  inbox `delivery` where that is sooner and the sender may `message.send` to that reader's inbox: it reaches that reader as a
  direct message from its sender would, which is no reach the sender lacked. An entry that concerns a reader not at all is
  recorded for it with `pull`: it stays in its audience, so `message.read` shows it, and nothing hands it over.
- **`max_hops` and an interrupt** treat a reader's delivery as they treat an entry's now: a wake past `max_hops` is refused and
  waits for the next turn, and what an interrupt quieted is `next-turn`.
- **A notice says why.** A notice's line for an entry that mentions its reader reads `ref from sender, mentioning you: gist`,
  and for one in a thread its reader wrote in, `ref from sender, in a thread you wrote in: gist`. A mention wins over a thread.
  A new thread and every entry of an `all` topic read as now.
- **`@agent` as a selector.** `channel.create` takes `@agent` among `readers` and `writers`, naming that one agent, which an
  agent creating it must be able to message, as each selector it gives must reach no further than it does. A team file's
  selectors are unchanged.
- **The record.** `message.sent` payload 4 adds `deliveries`, each reader whose delivery differs from the entry's with its own,
  and `concerns`, each reader an entry mentions or is in a thread of, with which. Payload 3 and earlier read as neither, so an
  old journal replays as it was handed over.

```toml
[topology.channels.discuss]
kind = "topic"
writers = "role:peer"
readers = "role:peer"
delivery = "steer"
notify = "threads"
```

```python
channel.create(name="sim-pair", kind="topic", readers=["@peer-2"], writers=["@peer-2"], notify="threads")
message.send(to="#discuss", gist="@peer-3 your fit drops the E term, see L40", reply_to="channel/discuss@4")
```

## The hard parts

- **No wake bought.** A sender reaches a reader sooner than the channel's `delivery` only where it could send that reader the
  same words by `message.send` to its inbox, which that inbox's `delivery` would hand over just as soon. So an agent that creates a
  `threads` topic, which it may give `next-turn` at most, makes no reader hear it sooner than its own direct message would.
- **A mention is in the gist.** A body reaches an op as a hash, so an op cannot read it; and the gist is what every reader is
  shown first. `message.send` says so.
- **A cursor does not skip.** An offer hands over every entry of a stream up to the newest one it wants, so the cursor
  always moves. A reply that concerns a reader not at all goes along, with no reason given, when a later entry on that
  topic does concern it. A reader is told of more than concerns it, never of less.
- **A thread is a string.** `thread` may name anything. An entry in a thread nobody wrote in concerns nobody but whom it names.

## Alternatives

| Alternative | Why not |
|---|---|
| An extension: `pull` topics, and a daemon that tells each reader what concerns it by a message to its inbox | Two entries for one act, two refs where provenance wants one, and no way to make a conversation private through public names |
| Agent-made groups, by letting agents call `group.define` | A group is a membership rule the team declares, with a generation that `spawn` moves; a conversation of named agents needs neither, and a topic with `@agent` readers is one |
| `mentions` as an argument of `message.send` | A second place to say what the gist already says, and a mention a reader is not shown |
| Mentions in every topic | It would change what an `all` topic hands over, which every team written before this relies on |
| Replies to everyone who wrote in a channel | It is the noise this removes |

## Consequences

- A team that sets nothing hands over what it handed over before, and a journal written before replays as it was.
- `message.send` and `channel.create` say more, and `channel.create` takes one more argument: 376 bytes more of tools in
  every request of an agent that holds both, which `tests/unit/tools/test_surface.py` holds under its ceilings.
- A `threads` topic leaves most replies unread by most readers, by design: `message.read` with `thread` reads one.

## Evidence

- `tests/unit/primitives/test_messages.py`, a test per promise, `notify` and `@agent` on `channel.create` among them.
- `tests/unit/tools/test_surface.py` for the notice's words, and `tests/unit/runtime/test_opening.py` for the team file.
- In recorded sessions of three peers sharing one board, agents answered a peer's board entry by naming it in a direct message's
  `reply_to`, which a board's entry cannot take, and named each other in about half of what they wrote. Those sessions are not in
  this repository.
