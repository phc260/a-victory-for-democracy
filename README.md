# A Victory for Democracy

> “Oh, what a tangled web we weave,  
> When first we practise to deceive!”  
> — Sir Walter Scott

**Adversarial multi-agent deliberation for tangled problems.**

**The Committee advises. The Prime Minister decides.**

A Victory for Democracy (`avfd`) convenes independent AI agents, asks each to form a position, forces them to challenge one another, gives them a chance to revise, and repeats the process under a hard deliberation limit. It does not turn an AI committee into the final authority: the human remains the decision-maker.

## v0.1.0 — Committee Room

The Committee is Claude Code and Codex. A Gemini adapter exists but is not seated yet.
See [The Committee](#the-committee).

## v0.1.1 — Implementation Notes

A concluded case can now be written up as a structured **Implementation Note**: what to do, under what constraints, and how to check it was done. The note is drafted once and ratified once. See [Implementation Notes](#implementation-notes) below.

## The Committee

For v0.x the Committee is deliberately small and fixed. Currently **two members are
seated**:

| Member | CLI | Status |
| --- | --- | --- |
| **Claude Code** | `claude` | Voting Committee Member |
| **Codex** | `codex` | Voting Committee Member |
| **Gemini** | `gemini` | implemented, not seated — awaiting a subscription |

Seated members are independent peers with advisory authority. This is a product decision,
not a technical limit: v0.x is a small recognizable institution rather than a general
multi-agent framework, and no further candidates are configured.

The Gemini adapter is complete and tested. It is left out of `default_agents()` because a
configured-but-absent member would make every session report as a degraded 2/3 instead of
a full Committee of two. Seating it later is adding `GeminiAgent()` to that one list —
the protocol, engine, and outcome semantics already handle a third seat, including
majority-with-dissent.

Every member is told, on every invocation, who sits on the Committee and what it is
there to do. The governing principle:

> Identity and membership are shared context. Opinions remain private until the challenge phase.

Three things are kept deliberately distinct, because conflating them is how a Committee
quietly loses a member without noticing:

| | meaning |
| --- | --- |
| **Voting member** | configured and entitled to a vote |
| **Participating member** | a voting member available for *this* case |
| **Unavailable member** | a voting member absent for this case — still a member |

An agent attached to AVFD is not automatically a voting member. Each carries a role
(`Voting Committee Member`, `Non-voting Reviewer`, `Specialist Adviser`,
`Implementation Note Drafter`), and only voting members are seated or counted toward
quorum. Every invocation states identity, role, and authority explicitly, so an adapter
that also does other work cannot mistake which hat it is wearing.

The roster is built once per case by the engine and rendered through a single function,
so every adapter receives the same authoritative membership rather than assembling its
own. It is persisted with the case:

```json
"committee": {
  "voting_members": ["claude", "codex"],
  "participating_members": ["claude", "codex"],
  "unavailable_members": [],
  "minimum_quorum": 2,
  "attendance": "2/2",
  "degraded": false
}
```

`attendance` and `degraded` are derived from the membership lists rather than stored
independently, so a record can never claim an attendance its own roster contradicts.

What each phase may see:

- **Proposal** — identities of the other members, but *not* their positions. Members are
  told explicitly that opinions have been withheld, so independence is a stated
  expectation rather than an accident of ordering.
- **Challenge** — every other participating member's position, attributed by name, with
  the instruction to challenge reasoning and evidence, not membership or authority.
- **Revision** — a reminder that the member still votes, may change its mind, may adopt a
  better argument, need not defend its original proposal, and that unresolved
  disagreement beats artificial consensus.

Provider names appear only in configuration. The deliberation protocol names no model, so
a new adapter joins by being configured, not by editing the protocol.

### Full and degraded sessions

A full session is every seated member present:

```text
● Claude Code    Participating
● Codex          Participating

Attendance: 2/2
```

Any member may be absent — install, authentication, quota, API, or CLI failure. With a
third seat filled, that is an ordinary degraded session rather than an error:

```text
COMMITTEE STATUS: DEGRADED

● Claude Code    Participating
● Codex          Participating
○ Gemini         Unavailable

Attendance: 2/3
```

A member whose CLI dies *mid-case* is dropped the same way and deliberation continues,
provided quorum survives. Below quorum — fewer than two — the Committee does not sit. With
two members seated and a quorum of two, any absence therefore stops the Committee; the
degraded path becomes available as soon as a third member is seated.

Agreement among a partial Committee is recorded with its attendance and is never presented
as a finding of the full Committee. The distinction is carried in the record, the terminal,
and the GUI.

### Outcomes

Status is counted from the members' final recommendations rather than asked for, so a
dissent cannot be reported away:

| Vote | Status |
| --- | --- |
| all members agree (2–0, or 3–0) | `UNANIMOUS_RECOMMENDATION` |
| a strict majority with a dissenter (2–1) | `MAJORITY_RECOMMENDATION_WITH_DISSENT` |
| no majority (an even split, or 1–1–1) | `SPLIT_RECOMMENDATION` |

With two members seated, a disagreement is a `SPLIT_RECOMMENDATION` — two members cannot
produce a majority. `MAJORITY_RECOMMENDATION_WITH_DISSENT` becomes reachable when a third
member is seated.

`INSUFFICIENT_EVIDENCE` and `REFERRED_TO_PRIME_MINISTER` remain the members' own
judgement to declare, and are preserved as they were.

A 2–1 result keeps the dissent in full — the dissenting member's recommendation and its
unresolved objections are reported alongside the majority, in the terminal and on the
case's `outcome.html` page. No member is asked to abandon its position to manufacture
unanimity. **Dissent is part of the output, not a protocol failure.**

### Constitutional principles

1. **The matter must eventually be concluded.** Deliberation has a hard round limit (three by default). If the Committee cannot achieve a common procedural conclusion, the matter is referred to the Prime Minister.
2. **The Committee shall avoid unintended consequences.** AVFD is advisory and read-only by design. The engine contains no implementation or repository-editing path — an Implementation Note is a document for a human, not a warrant for the Committee to edit code.
3. **Membership is explicit.** A member absent for one case has not resigned; quorum is configurable, and losing an optional member does not crash deliberation as long as quorum holds.

## Installation

```bash
uv sync
```

For development (installs the `dev` extra and runs the test suite):

```bash
uv sync --extra dev
uv run pytest -q
```

## Usage

Check quorum:

```bash
uv run avfd doctor
```

Convene the Committee:

```bash
uv run avfd consider "Should this desktop application bundle its ML model or download it on first launch?"
```

### Composing longer problems

Tangled problems need paragraphs, and a shell argument is a poor place to type them — no
newlines, no wrapping, no undo, and quoting hazards from apostrophes and `$`. There are four
ways to hand the Committee a problem, and the first match wins:

```bash
uv run avfd consider "a short problem"        # 1. directly, as today
uv run avfd consider --file problem.md        # 2. from a file ('-' reads stdin)
cat problem.md | uv run avfd consider         # 3. piped in
uv run avfd consider --gui                    # 4. in the composer
```

`uv run avfd consider` with no argument opens the composer too, so an interactive run never
forces you to type into the shell. `Ctrl+Enter` submits, `Esc` cancels, and cancelling
convenes nothing. A problem given alongside `--gui` seeds the composer rather than being
discarded, so you can start a thought in the shell and finish it in the editor.

The composer is a local page, served by the standard library and opened in your browser — no
desktop toolkit, no system packages, and no dependencies beyond what avfd already installs.
It renders with your system fonts and follows your light or dark theme. The server binds
loopback only, on an ephemeral port, and carries a single-use random token, so nothing else
on the machine can read or answer it; it shuts down the moment you submit or cancel.

Because it is just a URL, it also works over SSH: forward the port, or open the printed
address yourself in any browser.

Every case is persisted under:

```text
.avfd/cases/<case-id>/
├── case.json
├── round-01/
│   ├── proposals.json
│   ├── challenges.json
│   ├── revisions.json
│   └── assessments.json
├── report.json
├── implementation-note.json   # v0.1.1, if a note was attempted
├── implementation-note.md     # v0.1.1, only if the note was ratified
└── outcome.html               # voting alignment, readable in a browser
```

`case.json` and `report.json` both carry the `committee` roster, so a case record shows
who was entitled to vote, who actually did, and who was absent.

## Implementation Notes

Turn a concluded case into a written brief:

```bash
uv run avfd implementation-note 20260817T022122Z
```

The procedure is deliberately narrow:

- **Only unanimous cases are eligible.** A `SPLIT_RECOMMENDATION`, `INSUFFICIENT_EVIDENCE`, or `REFERRED_TO_PRIME_MINISTER` case is refused. Those are the Prime Minister's to resolve, not the Committee's to write up.
- **Unanimity is verified, not trusted.** Before drafting, AVFD checks that the participating agents actually recorded the same final recommendation. A case labelled unanimous whose members disagree is rejected as false unanimity.
- **One draft, one vote.** The first participating member drafts the note; it goes once to every participating member. Every member must approve. Any objection rejects it, and AVFD does not enter a revision loop — a rejected note is reported with its objections for a human to resolve.
- **JSON is canonical.** `implementation-note.json` is the record; the Markdown is rendered deterministically from it, so the same record always yields the same document.

A note carries seven things — `objective`, `required_changes`, `constraints`, `acceptance_criteria`, `verification`, `unresolved_questions`, and provenance metadata identifying the case, the drafter, and the ratifying members.

Exit codes: `0` ratified, `1` rejected by the Committee, `2` refused (ineligible, unknown, or falsely unanimous case).

An Implementation Note is advisory. It records what the Committee agreed so a human can act on it; it never authorizes AVFD to modify a repository.

## Protocol

```text
problem
  ↓
independent proposals (parallel)
  ↓
cross-examination (parallel)
  ↓
revision (parallel)
  ↓
committee assessment
  ↓
conclude or repeat (maximum 3 rounds)
```

Terminal outcomes are:

- `UNANIMOUS_RECOMMENDATION`
- `SPLIT_RECOMMENDATION`
- `INSUFFICIENT_EVIDENCE`
- `REFERRED_TO_PRIME_MINISTER`

The Committee must unanimously agree that deliberation can conclude and agree on the terminal status. Otherwise it continues until the hard limit and refers the matter upward.

Ratification of an Implementation Note is a separate, strictly bounded procedure:

```text
concluded case (UNANIMOUS_RECOMMENDATION only)
  ↓
verify the shared recommendation is real
  ↓
one draft
  ↓
one review by every participating member (parallel)
  ↓
ratified (all approve) or rejected (any objection) — no revision round
```

## Current CLI integration

`ClaudeAgent` invokes Claude Code in non-interactive print mode. `CodexAgent` invokes `codex exec --ephemeral`; Codex's documented default for `exec` is a read-only sandbox. The adapters deliberately expect JSON-only answers from the agents and validate them with Pydantic.

`GeminiAgent` is written but not seated. It invokes the documented non-interactive form
`gemini -p <prompt>`. No structured-output flag is passed, because support varies by
release and the shared JSON extraction already recovers an object from surrounding prose —
the adapter works across versions instead of failing on an unrecognized argument. Once
seated, an absent or unauthenticated `gemini` leaves the Committee sitting 2/3 rather
than failing.

## A note on democracy

The software does not claim that consensus equals truth. It merely makes disagreement explicit, preserves a transcript of the argument, and prevents deliberation from continuing indefinitely.

If the Committee remains divided, the matter is referred to the Prime Minister.

A victory for democracy.
