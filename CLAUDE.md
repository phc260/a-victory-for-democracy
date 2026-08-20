# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
uv sync --extra dev          # install, with pytest and pytest-asyncio
uv run pytest -q             # full suite (fast: no real agent is ever spawned)
uv run pytest tests/test_franchise.py -q                       # one file
uv run pytest tests/test_evidence.py::test_a_failed_investigation_costs_no_seat  # one test
uv run avfd doctor           # adapters, identity, standing, limits, and the committee per question
uv run avfd consider "..." --question-type engineering --root <scratch-dir>
uv run avfd consider "..." --allow-member claude --root <scratch-dir>   # appoint an agent policy bars
```

`consider` spawns real agents and costs real model time. Pass `--root` somewhere outside the
repo when trying it, so experiments do not land in `.avfd/cases/`.

`pyproject.toml` sets `asyncio_mode = "auto"` and `pythonpath = ["src"]`, so async tests need
no marker and `tests/fakes.py` imports as a top-level module.

There is no linter or formatter configured. Match the surrounding style: comments explain
*why* a rule exists, not what the line does.

## Architecture

AVFD convenes independent AI agents, has each commit a position under seal, establishes what
they actually disagree about, gathers evidence on those points, and counts the result. Three
principles account for most of the structure:

> Reasoning models govern by default; coding agents may deliberate and vote where
> executable evidence is central.

> Capability determines who may serve. Policy determines who does serve.

> Independent opinions first. The right questions second. Evidence third. Decision last.

### The rule modules are deliberately outside the engine

These hold pure, engine-free logic so each rule can be read and tested without running a
deliberation. Change the rule *there*, not in `engine.py`:

| Module | Question it answers |
| --- | --- |
| `franchise.py` | who is enfranchised for this question type |
| `appointment.py` | who is permitted to sit, and what a proceeding may spend |
| `motions.py` | what is being voted on, and which votes are the same vote |
| `voting.py` | when a group of members carries the room |
| `question.py` | what kind of question this is |
| `sealing.py` | when an opening position may be read |
| `disputes.py` | what is at issue, and when a question closes |
| `claims.py` | claim identity, evidence attachment, whether a member moved |

`engine.py` orchestrates; it should not grow membership, counting, docket, or
change-detection logic of its own.

### Capability is not entitlement

> Capability determines who may serve. Policy determines who does serve.

`franchise.select()` runs two stages in order: capability matching, then
`appointment.CommitteePolicy`. The policy is applied *first* and cannot be overturned from
below — a barred agent is seated by no chamber, no fallback, and no shortfall, or the
policy would fail exactly when it mattered. `appointment.py` reads no capability; keep it
that way.

`Appointment` (models.py) is what an agent is for a *case* — MEMBER / WITNESS / EXECUTOR —
and is distinct from `CommitteeRole`, the hat it wears for one *invocation*. A member
gathering evidence and a witness gathering evidence are handed the same role; only one of
them votes on what it found.

Witnesses: `_gather_evidence` takes members and summoned witnesses together and treats them
identically. They never reach `_run_phase`, `participating_members`, quorum, or the tally,
and none is summoned on a `GENERAL_DELIBERATION` question.

Availability is not attendance. `roster.witnesses` is who *could* be called;
`roster.summoned_witnesses` is who was, and only the latter is ever invoked. A summons comes
from policy (`summoned`, `auto_summon`), the CLI (`--summon`), or a member naming one in its
assessment — validated against the available witnesses and capped by
`limits.max_witness_calls`, because a summons spends someone else's context.

Executors are a separate appointment, not a consequence of the witness one. The pool is
`executor_candidates` — present and holding `patch-authoring`, seated or not — and
`CommitteeRoster.executors` prefers those that did not vote, falling back to those that did
with `executor_conflict` set rather than nominating nobody. Never couple the two roles
again, and never let a conflicted nomination pass unflagged. An executor is named in an
Implementation Note and never invoked: no code path writes to a repository.

The standing policy (which provider is barred, and why) is configuration and lives in
`cli.py`; `--allow-member` and `--recuse` are the Prime Minister's per-case levers.
`CommitteePolicy.max_rounds` is a ceiling; `token_budget` is recorded and **not enforced**,
and the case file says so — never report it as a limit that held.

### Membership is a function of the question, not a property of the agent

An agent declares an `AgentProfile` of `Capability` values. Any execution capability
(`repository-access`, `code-execution`, `test-execution`, `benchmarking`, `static-analysis`,
`patch-authoring`) puts it in `Chamber.ENGINEERING`; none puts it in `Chamber.GENERAL`.
Nothing declares its own chamber — `AgentProfile.chamber` derives it.

`franchise.select()` then seats: general chamber for `GENERAL_DELIBERATION`, engineering
chamber for `ENGINEERING`, both for `MIXED`. If the preferred chamber cannot reach quorum
the franchise widens to the other and the roster is marked `franchise_fallback`; with
nowhere to widen, the shortfall surfaces as a lost quorum instead.

`CommitteeRoster` keeps four member states apart, and code that conflates them is wrong:
**attached** (configured) / **voting** (enfranchised for this question *and* appointed) /
**participating** (enfranchised and available) / **unavailable** (enfranchised and absent).
A member the question does not enfranchise goes in `excluded_members` with a reason — it is
*not* an empty seat and must not degrade the session.

`witnesses` is a fifth list and deliberately not a member state: no vote, no quorum weight,
and an absent one is not an empty seat.

### Adapters supply four things

`DeliberatingAgent` (`agents/deliberating.py`) implements every phase once. An adapter
supplies `name`, `profile`, `_ask(prompt) -> dict`, and how it is reached: a `command` if it
inherits `cli_common.CommandBacked` (which then answers `configured` and `available()` from
`PATH`), or its own `available()` otherwise. Do not reimplement a phase in an adapter — which prompt each phase uses and how the reply is validated is
protocol, and belongs in `deliberating.py` and `prompting.py`.

Coding agents (`claude.py`, `codex.py`, `gemini.py`) drive CLIs and carry `CODING_AGENT`.
API deliberators (`anthropic_api.py`, `openai_api.py`, `gemini_api.py`) POST via stdlib
`urllib` in `api_common.py` and carry `DELIBERATOR` — no repository, no shell, no SDK
dependency. Transport does not decide the chamber: `ant.py` drives a CLI and carries
`DELIBERATOR`, so it sits in the general chamber like any other member with no execution
environment.

`ant` is the Claude Developer Platform CLI — an API client, not a `-p prompt` harness:
`ant messages create --model M --max-tokens N --message '{"role":"user","content":"…"}'`,
returning a Messages envelope that `ant.reply_text` unwraps (and turns an error envelope
into a legible `ApiError`). It **bills the API**, so a subscription does not pay for it. It
also shares its executable name with Apache Ant, which is why attachment runs an identity
probe rather than trusting `PATH`; never weaken that to a presence check.

`configured` is what this machine can reach — a credential for an API adapter, the command
on `PATH` for a `CommandBacked` one — and is distinct from `available()`. A provider that
fails it is not attached at all, so it never reports as a missing member and never degrades
a session. Nothing requires a particular provider; `AVFD_REQUIRED_MEMBERS` (`cli.py`) is the
only way a member becomes compulsory.

### Votes are cast on motions

`motions.py` holds the register; identity is assigned there, never by a voter. Matching is
textual after normalization and must stay that way — **never** ask a model whether two
recommendations are equivalent, because a tally that depends on an unreproducible judgement
is not a tally. `Position.motion_id` is stamped by the engine, and the vote for a round is
taken from `Revision.motion_id`, not from the position object: a member amending a copy of
its previous position carries the old id inside the copy, and honouring it votes the member
for something it just argued against. `abstain` and `insufficient-evidence` carry no motion
and stay out of the totals.

### Termination is the engine's, not the members'

`max_rounds` bounds the loop; nothing a member replies can add a round. `DeliberationLimits`
(on the policy) is where round, witness-call, and reframe ceilings live — a policy may lower
the caller's ceiling, never raise it. At the ceiling `_outcome(at_limit=True)` is
deterministic: a motion that carried is reported with its dissent, anything else is referred
to the Prime Minister, and `terminated_at_limit` marks the record. If you add a phase that
can repeat, bound it there — an unbounded secondary loop outside `max_rounds` is the failure
this section exists to prevent.

### The phase order is the protocol

`consider()` runs: **sealed openings → framing → evidence → challenge → revision →
assessment**, repeating from framing each round. The order encodes
*independent opinions first, the right questions second, evidence third, decision last*;
reordering it defeats the point.

The opening phase is blind by construction, not by prompt. `propose()` takes no positions
argument, its context carries no evidence and no docket, and `SealedProposals.reveal()`
raises `SealBroken` before `commit()`. If you refactor the opening phase, keep all three —
any one of them alone is a convention rather than a guarantee.

### Evidence flows back into deliberation

Each round, members *and summoned witnesses* with an execution environment run
`investigate()`; only the members then argue about it. The accumulated
record and the docket live on `CommitteeContext` and are rebuilt several times per round —
that is why `consider()` defines a local `contexts_for(round_no)` closing over `record` and
`docket`, and calls it again after each phase that adds to either, rather than building
contexts once per case. Contexts hold deep copies, so a member cannot edit the record by
holding on to one.

Three engine behaviours are intentional and easy to "fix" by mistake:

- `_gather_evidence` swallows exceptions — a failed investigation costs no seat.
- `_frame_disputes` swallows them too — naming no dispute is a legitimate answer.
- `_run_phase` drops a failing member and re-checks quorum — a failed *deliberation* phase
  does cost a seat.

### Invariants worth protecting

- **Advisory and read-only.** No code path writes to a repository under discussion.
  `patch-authoring` submits a diff *as evidence*; it never applies one. An Implementation
  Note is a document for a human.
- **The protocol names no provider.** Provider names appear only in `cli.py` configuration
  and adapter modules. `test_the_protocol_names_no_provider` enforces this on rendered
  prompt text.
- **Attribution and identity are stamped, not accepted.** The engine sets `Evidence.id`,
  `.agent`, `.round`, and `Claim.id`; the docket sets `DisputedQuestion.id`, `.raised_by`,
  and `.status`. A reply claiming otherwise is overwritten, and references to claims or
  questions that do not exist are dropped.
- **Facts about movement are computed, opinions about it are asked.** `PositionChange`
  derives `changed`, `moved_from_opening`, and `shift` by comparing positions; only `reason`
  and `prompted_by` come from the member. Same for `Position.confidence`, which is the mean
  of its claims. Never ask an agent for something you can compute.
- **A question closes only on unanimity among participating members** (`Docket.resolve`),
  the same standard as concluding the case. Whatever is still live at the end is marked
  `UNRESOLVED` and reported by name — never dropped.
- **No vote without a seat.** `_finish` counts only members still on the roster, so
  `set(recommendations) == set(participating_members)` holds by construction. A member that
  answers one phase and fails the next leaves entirely — its earlier revision is not a vote,
  a majority, or a dissent. The guard in `_finish` raises rather than papering over a
  mismatch; do not soften it into a filter that hides one.
- **One member, one vote.** `tally_votes` has no capability term. Execution capability buys
  relevance to a question, never weight in it — and no seat at all by itself.
- **Evidence is not a vote.** A witness's artifacts carry exactly the weight a member's
  would; what a witness never gets is a position, a challenge, a revision, or a tally entry.
- **N-agent, no fixed threshold.** Nothing may assume three members or simple majority;
  the threshold is a `DecisionRule`. N includes one: the default quorum is one, and a
  question that enfranchises a single member is heard by it rather than padded out.
- **A room of one never reports agreement.** Every `DecisionRule` says one member carries
  the room, so `voting.status_for` checks `sole_member` first and refers the matter to the
  Prime Minister. `CommitteeRoster.sole_member` and the `SOLE MEMBER` banners exist so the
  condition is on the record and in front of the member itself.
- **Derived roster fields stay derived.** `attendance`, `degraded`, `sole_member`,
  `executors`, `executor_conflict`, `joint`, and `chambers_represented` are
  `@computed_field`s so a record can never contradict its own membership lists.
- **Open Government: the record may not read better than the deliberation was.** Every new
  field that could flatter a case has to carry the qualification with it — a declared budget
  says it was not enforced, a room of one says nobody agreed with it, a fallback committee
  says it was the wrong room. When adding a control or a summary, ask what it would look
  like if it were never applied, and make the record say that.
- **A collapsed sitting still leaves a record.** `MembershipJournal` (`storage.py`) flushes
  `membership.json` on every seating, summons, and withdrawal, so a case that loses quorum
  mid-deliberation still says who left, in which round and phase, and what was raised —
  `_finish`, which files the events with the report, is never reached. `_run_phase` journals
  the withdrawal *before* re-checking quorum for exactly this reason; do not reorder it.
  `QuorumError` carries the failing exception via `describe_failure`, plus `case_id` and
  `case_path`. `case.json` is the Committee as convened and is never rewritten; the journal
  is what says what it became.
- **A new proceeding never opens over an old one.** `make_case_id` carries a random
  suffix and `CaseStore(..., new=True)` refuses an existing directory. Silent reuse would
  overwrite an audit trail, which is the one failure the record itself could not show.
- **Old records must still load.** Every field added to `CommitteeRoster`, `FinalReport`, or
  `NoteProvenance` needs a default; tests load v0.1.0-era JSON directly, and any
  `.avfd/cases/` a user has kept must still open. The one deliberate break is v0.2.0 evidence, whose `claim` field
  became `finding` in v0.3.0 — v0.2.0 never left this repository, so no shim exists. Renaming
  a *required* field again would break reports for real.

## Tests

`tests/fakes.py` provides `FakeAgent` (general chamber), `CodingFake` (execution
environment, returns canned evidence), `FramingFake` (raises disputed questions and can
declare them resolved), `NonDeliberatingFake`, `UnavailableFake`, and `NoteFake`. A fake
that must both run things and ratify a note needs `NoteFake` with `profile = CODING_AGENT`;
`CodingFake` cannot review notes. Nothing in
the suite spawns a real agent or touches the network; CLI tests monkeypatch
`cli.default_agents`.

Everything the CLI prints about a case was written by an agent, so pass it through
`rich.markup.escape` — rich reads a lowercase bracketed word as a style tag and silently
eats it. `test_terminal_output_does_not_swallow_bracketed_text` guards this; the evidence
kind disappeared this way once.

Prompt-text assertions are load-bearing. `test_proposal_prompt_knows_identities_but_holds_no_positions`
asserts that no other member's content leaks into a proposal prompt by checking for the
literal strings `"a claim"` and `"because"` — the fakes' claim text. Introducing either
phrase into shared prompt copy fails that test for a reason unrelated to what you changed.

New membership or counting rules belong in `tests/test_franchise.py`, appointment and
witness rules in `tests/test_appointment.py`, protocol safeguards in `tests/test_sealing.py`
and `tests/test_disputes.py`. `tests/test_commissioning.py` holds the operational invariants
— phantom votes, unsummoned witnesses, the round ceiling, case-id collisions, on-disk seal
verification — and is the suite to run before a live sitting. All of them use anonymous members
(`reasoner-1`, `coder-1`) so a rule cannot be satisfied by naming a provider.

## Docs

Three files, three audiences — keep them apart:

- `README.md` — the user's manual. Task-shaped: how to configure members, run a case, and
  read the output. Its sample terminal output is copied from real runs, so re-check it when
  you change what `cli.py` prints.
- `docs/ARCHITECTURE.md` — the design rationale and the constitutional principles. Update it
  when you change how membership, evidence, disputes, or outcomes work.
- `CHANGELOG.md` — one section per version, newest first.
