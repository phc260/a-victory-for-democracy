# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
uv sync --extra dev          # install, with pytest and pytest-asyncio
uv run pytest -q             # full suite (fast: no real agent is ever spawned)
uv run pytest tests/test_franchise.py -q                       # one file
uv run pytest tests/test_evidence.py::test_a_failed_investigation_costs_no_seat  # one test
uv run avfd doctor           # adapters, capabilities, and the committee per question type
uv run avfd consider "..." --question-type engineering --root <scratch-dir>
```

`consider` spawns real agents and costs real model time. Pass `--root` somewhere outside the
repo when trying it, so experiments do not land in `.avfd/cases/`.

`pyproject.toml` sets `asyncio_mode = "auto"` and `pythonpath = ["src"]`, so async tests need
no marker and `tests/fakes.py` imports as a top-level module.

There is no linter or formatter configured. Match the surrounding style: comments explain
*why* a rule exists, not what the line does.

## Architecture

AVFD convenes independent AI agents, has each commit a position under seal, establishes what
they actually disagree about, gathers evidence on those points, and counts the result. Two
principles account for most of the structure:

> Reasoning models govern by default; coding agents may deliberate and vote where
> executable evidence is central.

> Independent opinions first. The right questions second. Evidence third. Decision last.

### The rule modules are deliberately outside the engine

These hold pure, engine-free logic so each rule can be read and tested without running a
deliberation. Change the rule *there*, not in `engine.py`:

| Module | Question it answers |
| --- | --- |
| `franchise.py` | who is enfranchised for this question type |
| `voting.py` | when a group of members carries the room |
| `question.py` | what kind of question this is |
| `sealing.py` | when an opening position may be read |
| `disputes.py` | what is at issue, and when a question closes |
| `claims.py` | claim identity, evidence attachment, whether a member moved |

`engine.py` orchestrates; it should not grow membership, counting, docket, or
change-detection logic of its own.

### Membership is a function of the question, not a property of the agent

An agent declares an `AgentProfile` of `Capability` values. Any execution capability
(`repository-access`, `code-execution`, `test-execution`, `benchmarking`, `static-analysis`,
`patch-authoring`) puts it in `Chamber.ENGINEERING`; none puts it in `Chamber.GENERAL`.
Nothing declares its own chamber — `AgentProfile.chamber` derives it.

`franchise.select()` then seats: general chamber for `GENERAL_DELIBERATION`, engineering
chamber for `ENGINEERING`, both for `MIXED`. If the preferred chamber cannot reach quorum
the franchise widens to the other and the roster is marked `franchise_fallback`; with
nowhere to widen, the shortfall surfaces as a lost quorum instead.

`CommitteeRoster` keeps four states apart, and code that conflates them is wrong:
**attached** (configured) / **voting** (enfranchised for this question) / **participating**
(enfranchised and available) / **unavailable** (enfranchised and absent). A member the
question does not enfranchise goes in `excluded_members` with a reason — it is *not* an
empty seat and must not degrade the session.

### Adapters supply four things

`DeliberatingAgent` (`agents/deliberating.py`) implements every phase once. An adapter
supplies `name`, `profile`, `available()`, and `_ask(prompt) -> dict`. Do not reimplement a
phase in an adapter — which prompt each phase uses and how the reply is validated is
protocol, and belongs in `deliberating.py` and `prompting.py`.

Coding agents (`claude.py`, `codex.py`, `gemini.py`) drive CLIs and carry `CODING_AGENT`.
API deliberators (`anthropic_api.py`, `openai_api.py`, `gemini_api.py`) POST via stdlib
`urllib` in `api_common.py` and carry `DELIBERATOR` — no repository, no shell, no SDK
dependency. `configured` (credential present) is distinct from `available()`: an
unconfigured provider is not attached at all, so it never reports as a missing member.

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

Each round, members with an execution environment run `investigate()`. The accumulated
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
- **One member, one vote.** `tally_votes` has no capability term. Execution capability buys
  relevance to a question, never weight in it.
- **N-agent, no fixed threshold.** Nothing may assume three members or simple majority;
  the threshold is a `DecisionRule`.
- **Derived roster fields stay derived.** `attendance`, `degraded`, `joint`, and
  `chambers_represented` are `@computed_field`s so a record can never contradict its own
  membership lists.
- **Old records must still load.** Every field added to `CommitteeRoster`, `FinalReport`, or
  `NoteProvenance` needs a default; tests load v0.1.0-era JSON, and `.avfd/cases/` in this
  repo holds real ones. The one deliberate break is v0.2.0 evidence, whose `claim` field
  became `finding` in v0.3.0 — v0.2.0 never left this repository, so no shim exists. Renaming
  a *required* field again would break reports for real.

## Tests

`tests/fakes.py` provides `FakeAgent` (general chamber), `CodingFake` (execution
environment, returns canned evidence), `FramingFake` (raises disputed questions and can
declare them resolved), `NonDeliberatingFake`, `UnavailableFake`, and `NoteFake`. Nothing in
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

New membership or counting rules belong in `tests/test_franchise.py`, protocol safeguards in
`tests/test_sealing.py` and `tests/test_disputes.py`. All of them use anonymous members
(`reasoner-1`, `coder-1`) so a rule cannot be satisfied by naming a provider.

## Docs

Three files, three audiences — keep them apart:

- `README.md` — the user's manual. Task-shaped: how to configure members, run a case, and
  read the output. Its sample terminal output is copied from real runs, so re-check it when
  you change what `cli.py` prints.
- `docs/ARCHITECTURE.md` — the design rationale and the constitutional principles. Update it
  when you change how membership, evidence, disputes, or outcomes work.
- `CHANGELOG.md` — one section per version, newest first.
