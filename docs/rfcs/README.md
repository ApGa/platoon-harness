# RFCs

An RFC (request for comments) is a design document. [architecture.md](../architecture.md) says what the system is.
These RFCs say why, and what else was on the table. Each one names the alternatives considered and the evidence behind
it.

RFCs 0001 to 0060 began as architecture decision records in `docs/adr`; earlier commits cite them as ADR NNNN, under the same
numbers. Their status tables give only their status and date, and each Summary is its old one-line index entry.

## Index

A status below is the one the RFC gives, with its note and without its date, so the index shows what superseded,
amended or extended an RFC.

| RFC | Title | Status |
|---|---|---|
| [0001](0001-session-is-the-durable-noun.md) | Session is the only durable noun, and run is a verb | Accepted |
| [0002](0002-one-journal-per-session.md) | One journal per session folder | Accepted |
| [0003](0003-events-are-the-only-truth.md) | Events are the only truth, and bodies are separate | Accepted |
| [0004](0004-one-operation-table.md) | One operation table, with every surface derived | Accepted |
| [0005](0005-daemons-and-effects.md) | Daemons, effects and explicit uncertainty | Accepted |
| [0006](0006-per-session-runtime.md) | A runtime per session, with ownership modes | Accepted |
| [0007](0007-topology-as-grants.md) | Topology as grants over relations | Accepted |
| [0008](0008-driver-contract-and-wire.md) | Driver contract and JSON-RPC wire protocol | Accepted; superseded in part by [RFC 0030](0030-openhands-is-an-extra-of-the-sdk.md) |
| [0009](0009-tools-only-mcp-server.md) | A tiny tools-only MCP server, HTTP bearer by default, and ph | Accepted |
| [0010](0010-provenance.md) | Provenance: backward references, bounds, evidence and gaps | Accepted; superseded in part by [RFC 0036](0036-one-ref-names-what-a-model-is-shown.md), [RFC 0037](0037-an-offer-is-confirmed-only-by-its-harness.md) and [RFC 0038](0038-provenance-is-answered-from-the-record.md) |
| [0011](0011-annotations-beside-the-journal.md) | Annotations live beside the journal | Accepted |
| [0012](0012-waiting-and-the-monitor.md) | Waiting parks at turn end, with a monitor and a hop limit | Accepted; superseded in part by [RFC 0023](0023-agents-that-stay.md) |
| [0013](0013-platoon-bridge.md) | Platoon bridge on the function-harness seam | Accepted; superseded by [RFC 0049](0049-the-contract-a-training-authority-gets.md) |
| [0014](0014-swarmchat-compatibility-backend.md) | SwarmChat compatibility backend plus overlay | Accepted |
| [0015](0015-textual-and-safetext.md) | Textual, a SafeText boundary and a Line API transcript | Accepted |
| [0016](0016-plan-logins-and-credentials.md) | Plan logins and credentials | Accepted; amended by [RFC 0027](0027-the-browser-on-our-backend.md) |
| [0017](0017-config-and-entry-points.md) | TOML config, pydantic, and two entry-point groups | Accepted; amended by [RFC 0081](0081-platoon-harness-is-one-distribution-with-the-command-line-as-its-cli-extra.md) |
| [0018](0018-who-owns-a-process.md) | Who owns a process | Accepted; superseded in part by [RFC 0021](0021-what-a-harness-leaves-behind.md) |
| [0019](0019-one-link-two-forms.md) | One link, two forms | Accepted |
| [0020](0020-finish-and-handover-wait-for-the-turn.md) | Finish and handover wait for the turn | Accepted |
| [0021](0021-what-a-harness-leaves-behind.md) | What a harness leaves behind | Accepted |
| [0022](0022-what-a-harness-took-is-the-runtime-s-again.md) | What a harness took is the runtime's again | Accepted |
| [0023](0023-agents-that-stay.md) | Agents that stay | Accepted; amended by [RFC 0060](0060-an-agent-that-does-not-stay-finishes-with-a-turn-that-leaves-nothing-to-come.md) and [RFC 0062](0062-a-child-ends-cancelled-with-its-parent-only-for-a-turn-under-way.md) |
| [0024](0024-a-harness-s-own-agents-are-off.md) | A harness's own agents are off | Accepted |
| [0025](0025-what-an-agent-is-told-is-a-template.md) | What an agent is told is a template | Accepted; amended, and extended by [RFC 0042](0042-agents-are-asked-to-cite-by-their-template.md) |
| [0026](0026-every-act-from-any-terminal.md) | Every act from any terminal | Accepted |
| [0027](0027-the-browser-on-our-backend.md) | The browser on our backend | Accepted; amended by [RFC 0073](0073-an-agent-s-page-shows-its-tool-activity-and-live-text-outside-any-chat.md) and [RFC 0074](0074-the-browser-lists-starts-resumes-and-stops-sessions.md) |
| [0028](0028-acting-from-the-page.md) | Acting from the page | Accepted; amended by [RFC 0043](0043-a-person-follows-provenance-from-where-they-read.md), [RFC 0064](0064-an-act-is-one-form-and-a-read-one-route.md) and [RFC 0073](0073-an-agent-s-page-shows-its-tool-activity-and-live-text-outside-any-chat.md) |
| [0029](0029-a-harness-names-our-tools-as-it-shows-them.md) | A harness names our tools as it shows them | Accepted |
| [0030](0030-openhands-is-an-extra-of-the-sdk.md) | OpenHands is an extra of the SDK | Accepted; amended by [RFC 0081](0081-platoon-harness-is-one-distribution-with-the-command-line-as-its-cli-extra.md) |
| [0031](0031-a-workspace-is-a-place-git-already-knows.md) | A workspace is a place git already knows | Accepted |
| [0032](0032-the-runtime-looks-and-never-moves-a-branch.md) | The runtime looks and never moves a branch | Accepted; superseded in part by [RFC 0038](0038-provenance-is-answered-from-the-record.md), extended by [RFC 0041](0041-a-commit-cites-what-informed-it-by-its-ref.md), and amended by [RFC 0077](0077-a-look-waits-only-for-looks-of-its-own-workspace.md) |
| [0033](0033-a-harness-s-own-worktrees-are-off.md) | A harness's own worktrees are off | Accepted |
| [0034](0034-isolation-is-an-extension-s-and-the-runtime-s-git-runs-inside-it.md) | Isolation is an extension's, and the runtime's own git runs inside it | Accepted |
| [0035](0035-the-board-and-the-map-over-messages.md) | The board and the map over messages | Accepted |
| [0036](0036-one-ref-names-what-a-model-is-shown.md) | One ref names what a model is shown, and a citation is checked and kept as a claim | Accepted; extended by [RFC 0042](0042-agents-are-asked-to-cite-by-their-template.md) and [RFC 0041](0041-a-commit-cites-what-informed-it-by-its-ref.md) |
| [0037](0037-an-offer-is-confirmed-only-by-its-harness.md) | An offer is confirmed only by its harness, and the record claims nothing more than it holds | Accepted; extended by [RFC 0040](0040-pi-names-what-landed-and-which-call-made-a-tool-call.md) |
| [0038](0038-provenance-is-answered-from-the-record.md) | Provenance is answered from the record, one hop at a time, and never as credit | Accepted; extended by [RFC 0041](0041-a-commit-cites-what-informed-it-by-its-ref.md) and [RFC 0061](0061-credit-is-kept-per-span-and-a-span-rests-on-what-it-took.md) |
| [0039](0039-estimators-write-beside-the-journal-at-m2.md) | Estimators write rewards and credit beside the journal | Accepted |
| [0040](0040-pi-names-what-landed-and-which-call-made-a-tool-call.md) | Pi names what landed and which call made a tool call | Accepted |
| [0041](0041-a-commit-cites-what-informed-it-by-its-ref.md) | A commit cites what informed it by its ref | Accepted |
| [0042](0042-agents-are-asked-to-cite-by-their-template.md) | Agents are asked to cite by their template, on by default | Accepted |
| [0043](0043-a-person-follows-provenance-from-where-they-read.md) | A person follows provenance from where they read | Accepted; amended by [RFC 0064](0064-an-act-is-one-form-and-a-read-one-route.md) |
| [0044](0044-a-level-is-earned-on-the-machine-that-runs-it.md) | A level is earned on the machine that runs it | Accepted; amended by [RFC 0083](0083-a-result-made-from-a-read-only-installation-speaks-for-it-wherever-it-is-mounted.md) (a draft) |
| [0045](0045-an-agent-s-process-is-not-its-identity.md) | An agent's process is not its identity | Accepted |
| [0046](0046-a-daemon-that-keeps-failing-needs-a-person.md) | A daemon that keeps failing needs a person | Accepted |
| [0047](0047-an-empty-read-names-what-was-already-handed-over.md) | An empty read names what was already handed over | Accepted |
| [0048](0048-a-setting-nothing-carries-out-is-refused.md) | A setting nothing carries out is refused | Accepted; superseded in part by [RFC 0068](0068-a-program-is-a-script-that-owns-its-session.md) |
| [0049](0049-the-contract-a-training-authority-gets.md) | The contract a training authority gets | Accepted; extended by [RFC 0082](0082-a-launch-in-the-environment-keeps-the-harness-s-own-tools.md) (a draft) |
| [0050](0050-a-script-is-a-person-or-a-program.md) | A script is a person or a program | Accepted |
| [0051](0051-one-rule-for-whom-a-prompt-goes-to.md) | One rule for whom a session's prompt goes to | Accepted |
| [0052](0052-a-reward-has-five-statuses-and-eligibility-is-read-from-the-record.md) | A reward has five statuses, and eligibility is read from the record | Accepted; extended by [RFC 0061](0061-credit-is-kept-per-span-and-a-span-rests-on-what-it-took.md) |
| [0053](0053-a-gateway-admission-launches-sealed.md) | A gateway admission launches sealed | Accepted; amended 2026-11-06; amended by [RFC 0082](0082-a-launch-in-the-environment-keeps-the-harness-s-own-tools.md) (a draft) |
| [0054](0054-credit-is-a-producers-annotation-and-propagate-is-the-first.md) | Credit is a producer's annotation, and `propagate@1` is the first | Accepted; superseded in part by [RFC 0061](0061-credit-is-kept-per-span-and-a-span-rests-on-what-it-took.md) |
| [0055](0055-the-export-is-the-session-as-it-ended.md) | The export is the session as it ended | Accepted; extended by [RFC 0075](0075-an-ended-agent-s-folder-keeps-its-record-and-no-credential.md) |
| [0056](0056-a-runtime-test-is-a-person-s-act-and-isolated-code-never-leaves.md) | A runtime test is a person's act, and isolated code never leaves | Accepted |
| [0057](0057-an-agent-cites-a-commit-by-the-ref-the-journal-gives.md) | An agent cites a commit by the ref the journal gives | Accepted |
| [0058](0058-a-merge-queue-is-a-queue-and-a-merger-written-out.md) | A merge queue is a queue and a merger, written out | Accepted |
| [0059](0059-a-parent-hears-of-a-child-s-end-once-its-authority-has.md) | A parent hears of a child's end once its authority has | Accepted |
| [0060](0060-an-agent-that-does-not-stay-finishes-with-a-turn-that-leaves-nothing-to-come.md) | An agent that does not stay finishes with a turn that leaves nothing to come | Accepted; amended by [RFC 0061](0061-credit-is-kept-per-span-and-a-span-rests-on-what-it-took.md) |
| [0061](0061-credit-is-kept-per-span-and-a-span-rests-on-what-it-took.md) | Credit is kept per span, and a span rests on what it took | Accepted; extended by [RFC 0078](0078-a-span-carries-the-labels-of-the-work-it-was-done-for.md) |
| [0062](0062-a-child-ends-cancelled-with-its-parent-only-for-a-turn-under-way.md) | A child ends cancelled with its parent only for a turn under way | Accepted |
| [0063](0063-what-an-offer-showed-is-answered-by-its-ref.md) | What an offer showed is answered by its ref | Accepted |
| [0064](0064-an-act-is-one-form-and-a-read-one-route.md) | A person's act is an op completed by one form, and a pane's read is one route | Accepted |
| [0065](0065-a-diff-is-read-on-request-as-a-test-is-run.md) | A diff is read on request, as a test is run | Accepted |
| [0066](0066-an-approval-carries-the-whole-of-what-it-asks.md) | An approval carries the whole of what it asks | Accepted |
| [0067](0067-who-reached-whom-is-counted-from-the-record-kind-by-kind.md) | Who reached whom is counted from the record, kind by kind | Accepted |
| [0068](0068-a-program-is-a-script-that-owns-its-session.md) | A program is a script that owns its session | Accepted |
| [0069](0069-metrics-are-folds-and-gauges-and-unknown-stays-unknown.md) | Metrics are folds and gauges, and unknown stays unknown | Accepted |
| [0070](0070-a-population-gives-each-worker-one-outcome-which-its-program-records.md) | A population gives each worker one outcome, which its program records | Accepted |
| [0071](0071-an-installed-extension-s-op-is-a-command.md) | An installed extension's op is a command | Accepted |
| [0072](0072-acp-agents-are-driven-by-a-first-party-extension-that-names-its-own-check.md) | ACP agents are driven by a driver of the SDK's own, and a driver outside it names its own check | Accepted |
| [0073](0073-an-agent-s-page-shows-its-tool-activity-and-live-text-outside-any-chat.md) | An agent's page shows its tool activity and live text outside any chat | Accepted |
| [0074](0074-the-browser-lists-starts-resumes-and-stops-sessions.md) | The browser lists, starts, resumes and stops sessions, on loopback and for you alone | Accepted |
| [0075](0075-an-ended-agent-s-folder-keeps-its-record-and-no-credential.md) | An ended agent's folder keeps its record and no scratch or credential | Accepted |
| [0076](0076-holding-an-agent-is-agent-hold.md) | Holding an agent is `agent hold`, and a takeover drives its terminal | Accepted |
| [0077](0077-a-look-waits-only-for-looks-of-its-own-workspace.md) | A look waits only for looks of its own workspace | Accepted |
| [0078](0078-a-span-carries-the-labels-of-the-work-it-was-done-for.md) | A span carries the labels of the work it was done for | Accepted |
| [0079](0079-a-client-edits-the-project-s-team-file-in-place-from-fields-made-from-its-schema.md) | A client edits the project's team file in place, from fields made from its schema | Accepted |
| [0080](0080-a-replay-is-a-read-only-copy-of-a-session-s-record-through-its-playhead.md) | A replay is a read-only copy of a session's record through its playhead | Accepted |
| [0081](0081-platoon-harness-is-one-distribution-with-the-command-line-as-its-cli-extra.md) | platoon-harness is one distribution, with the command line as its cli extra | Accepted |
| [0082](0082-a-launch-in-the-environment-keeps-the-harness-s-own-tools.md) | A launch in the environment keeps the harness's own tools | Accepted |
| [0083](0083-a-result-made-from-a-read-only-installation-speaks-for-it-wherever-it-is-mounted.md) | A result made from a read-only installation speaks for it wherever it is mounted | Accepted |

`tests/unit/docs/test_rfcs.py` checks that this table lists every RFC with the title and status the RFC itself gives, so
add the row in the same pull request as the RFC.

## When to write an RFC

Write an RFC before the code when a change touches any of these:

- a public name of the kernel;
- the semantics of the op table ([architecture section 6](../architecture.md#6-operations));
- an event type, or the journal's schema;
- the driver contract or the wire protocol ([section 9](../architecture.md#9-drivers));
- the tool plane ([section 10](../architecture.md#10-tool-plane));
- the schema of the team file or the config ([section 17](../architecture.md#17-extensions-and-configuration));
- the [command line](../reference/cli.md);
- the training contract ([section 14](../architecture.md#14-training));
- a new required dependency, or a new layer;
- a name in `tests/public_api.txt`, renamed or removed;
- a law of [section 3](../architecture.md#3-laws).

Bug fixes, tests, docs and internal refactors need none. If you are unsure, open an issue that describes the problem and
ask.

## How to propose a change

1. **Start a discussion (optional).** For a large idea, open an issue first that states the problem and the rough
   direction, so you learn early whether the maintainers want it.
2. **Take a number.** Use the next free number: one more than the highest number in this directory and in the open pull
   requests that add RFCs. `0000` is the template. If two open RFCs collide, the one that merges second takes the next
   free number before it merges.
3. **Write it.** Copy the template and fill it in:

   ```bash
   cp docs/rfcs/0000-template.md docs/rfcs/NNNN-short-title.md
   ```

   The file name is the number and a few lower-case words joined by hyphens. Set `Status` to `Draft` and `Created` to
   today's date.
4. **Add it to the index.** Add a row to the table above with the status `Draft`.
5. **Open a pull request** that holds only the RFC and its index row, titled in the commit form
   [AGENTS.md](../../AGENTS.md#commits) gives, such as `docs: Add RFC NNNN on <topic>`.
6. **Review.** Discussion happens on the pull request. Answer comments by revising the text; questions that stay open go
   into the RFC's **Open questions**. A maintainer merges the RFC as a `Draft` once it is complete and coherent, so that
   issues, pull requests and other RFCs can link to it. Merging a draft does not accept it.
7. **Decide.** A maintainer accepts, rejects or defers the RFC in a pull request that changes its `Status` and its index
   row. A rejected or deferred RFC keeps its text and gets a short **Decision** paragraph under its status table: why,
   and for a deferred one, what would bring it back.
8. **Implement.** Implementation pull requests link the RFC, as below. When the last milestone merges, a final pull
   request updates the RFC to match the code that landed and sets its status to `Implemented`.

## Lifecycle

```text
Draft ──> Accepted ──> Implemented
  │
  ├────> Rejected
  └────> Deferred ──> Draft (when it is picked up again)
```

| Status | Meaning | Who changes it |
|---|---|---|
| `Draft` | Proposed and open for comments. A draft may be merged so others can link it. | The author, when the RFC is first added |
| `Accepted` | The maintainers agree with the design; implementation can start, milestone by milestone. | A maintainer |
| `Implemented` | Every milestone has merged and the RFC describes the code that landed. | The author or a maintainer, in the last pull request |
| `Rejected` | The design will not be adopted. The **Decision** paragraph says why. | A maintainer |
| `Deferred` | Not now: the problem is real, but something else must happen first. The **Decision** paragraph says what. | A maintainer |

A status may carry a note after it, such as superseded by RFC NNNN or amended on a date, with the full note under the
table.

Accepted RFCs have not been checked one by one against the code; the code and [architecture.md](../architecture.md) are
authoritative. A decision whose code has shipped changes by a new RFC that supersedes it, noted in the old one's Status cell;
one whose code has not shipped is revised.

## Linking an RFC to its implementation

- **In each implementation pull request**, say which RFC and milestone it implements, with a link, for example
  `Implements RFC NNNN, milestone M2`. A pull request that departs from an Accepted RFC revises it in the same pull
  request, and says why.
- **In the RFC**, list the pull requests as they merge: in the `Implementation` row of the status table, and in the
  `Pull requests` column of the rollout plan.
- **When it is done**, the RFC is updated to the names and behavior that shipped, and its status becomes `Implemented`.
  From then on the code and [architecture.md](../architecture.md) are authoritative; the RFC records why.

## Format

One decision per file. Every RFC follows [the template](0000-template.md). It opens with a status table (`Status`,
`Created`, `Authors`, `Builds on`, `Discussion`, `Implementation`), then has these sections, in order:

1. **Summary**: the proposal in a paragraph.
2. **Motivation**: what platoon-harness cannot do today, and who needs it.
3. **Proposal**: the design, with typed sketches of new interfaces.
4. **The hard parts** (optional): the problems it expects to be difficult.
5. **Alternatives**: what else was considered, and why not.
6. **Consequences**: what becomes true once it lands, what gets easier and harder, and what it costs.
7. **Rollout plan** (optional): milestones, each with an exit check.
8. **Open questions** (optional): what needs a decision, and by when.
9. **Evidence**: the research, spikes, measurements and tests it rests on.

An RFC written before its code includes Rollout plan and Open questions. An RFC numbered 0061 or above has all six
rows of the status table; RFCs 0001 to 0060 have only `Status`.

Write why, not what. If the content is a description of the system, it belongs in the architecture. Cite evidence by
repo-relative link. Evidence the repository does not hold, such as a probe or a review, says so and states what it
found. A decision with no evidence says so. Typed sketches show shape, not final names; the code that lands is
authoritative. EST marks an estimate and UNVERIFIED a claim nobody has checked yet. Citations of other projects name the
project, the commit read and a path inside it, for example `platoon@efe3b277c82c:docs/rfcs/0000-template.md`.
