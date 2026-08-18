# Architecture

Why AVFD is built the way it is. For how to *use* it, see the [README](../README.md).

## The governing principle

> **Reasoning models govern by default; coding agents may deliberate and vote where
> executable evidence is central.**

Earlier versions drew a line between models that *deliberate* and agents that *execute*.
That line was in the wrong place. A coding agent's opinion about acceptable legal risk is
not improved by its ability to run `pytest`; a reasoning model's opinion about whether a
parser handles the corpus is not worth much without one. What matters is not what an agent
*is*, but whether its environment produces evidence relevant to *this* question.

So the constitutional rule is:

> Agents may vote on questions for which their execution environment provides relevant
> evidence; execution capability itself does not confer superior voting weight.

## Capabilities, not ranks

Every attached agent declares capabilities. An agent holding any of `repository-access`,
`code-execution`, `test-execution`, `benchmarking`, `static-analysis`, or `patch-authoring`
has an **execution environment** and sits in the **engineering chamber**. An agent holding
none sits in the **general chamber**. Nothing declares its own chamber; the capability list
decides ([`franchise.py`](../src/avfd/franchise.py)).

This is what makes the model dynamic rather than a rename. The same adapter is excluded
from a policy question and seated on a bug reproduction, and in neither case does it
out-vote anyone. The Gemini CLI and the Gemini API are attached as different members in
different chambers — same provider, different standing, because the harness is what makes
the difference.

## Membership follows the question

| Question type | Who is seated | Why |
| --- | --- | --- |
| `GENERAL_DELIBERATION` | the general chamber | architecture, policy, risk, product tradeoffs, epistemics — decisions where a coding harness could bias the outcome |
| `ENGINEERING` | the engineering chamber | which implementation is correct, which patch fixes the bug, which algorithm is faster, which refactor is safer, whether a bug reproduces |
| `MIXED` | both, as a joint committee | a dispute with an engineering part *and* a design or risk part |

```text
GPT / Claude / Gemini  (Responses API, Messages API, Gemini API)
        +
Codex / Claude Code    (repository, tests, benchmarks, profiler)
        |
        v
   AVFD deliberation
```

The legal-RAG citation problem is the canonical mixed case:

- *“Does this parser implementation actually behave correctly on the corpus?”* — an
  engineering question. The coding agents participate fully, and their answer is expected
  to arrive with a corpus measurement attached.
- *“What level of citation risk is acceptable in a legal-answering system?”* — a design
  and risk question. The general-purpose deliberators carry it.

The same case, one deliberation, two chambers.

### Four states, kept apart

Conflating these is how a Committee quietly answers a question the wrong room was chosen
for:

| | meaning |
| --- | --- |
| **Attached** | configured and offered to the Committee |
| **Voting member** | enfranchised for *this question type* |
| **Participating** | enfranchised and available for this case |
| **Unavailable** | enfranchised but absent — still a member |

A member the question does not enfranchise is *not* an empty seat and does not degrade the
session; it is listed as not seated, with the reason. A member that *is* enfranchised and
absent is an empty seat, and says so.

### When the right room cannot sit

If the preferred chamber cannot reach quorum, AVFD does not refuse the question and does
not pretend. The franchise widens to the other chamber, and the session is marked
`FALLBACK MEMBERSHIP` — in the terminal, on the outcome page, and in the context handed to
every member:

```text
COMMITTEE STATUS: FALLBACK MEMBERSHIP
The preferred Committee for this kind of question could not be formed.
Record this limitation in your position rather than answering past it.
```

If there is no other chamber to widen to, that is a lost quorum, reported as one. A
committee too small to deliberate is never disguised by seating the wrong members.

### Classifying the question

`question.py` reads the problem statement for signals and prints its reading before the
Committee sits. It is a heuristic over wording, it says so, and it can always be
overridden. **An unrecognized question defaults to general deliberation** — the default
belongs to the reasoning models, not to whichever agent happens to hold a repository.

Because the reading needs the problem and the roster is shown *before* you write one, the
provisional committee is displayed first and re-formed once the problem has been read.

## The order of deliberation

> **Independent opinions first. The right questions second. Evidence third. Decision last.**

Each stage exists to stop a specific failure of the one before it.

### 1. Opening positions, under seal

> No committee member may see another member's initial position before committing its own.

A prompt asking for independence is a request. `sealing.py` makes it a property of the
machine: openings go into a box one at a time, and `reveal()` raises `SealBroken` until the
box is closed. The opening contexts carry no positions, no evidence, and no docket, and
`propose()` takes no positions argument — there is nothing to leak, so the invariant holds
by construction rather than by good behaviour.

```text
question
   ├──▶ Agent A ──▶ sealed opening A
   ├──▶ Agent B ──▶ sealed opening B
   └──▶ Agent C ──▶ sealed opening C
                         │
              all openings committed
                         ▼
                 reveal / deliberate
```

Each opening is digested when it is sealed and preserved verbatim, so a later change of
position can be read against the reasoning it replaced, and the report can state whether the
openings it quotes are the ones that were sealed (`opening_intact`).

This is what stops premature convergence, anchoring, and imitation — and the *Yes, Prime
Minister* failure of presenting several nominal options that were never genuinely
independent alternatives.

### 2. The right questions

> “The trick is not finding the right answers, it's finding the right questions.”

Revealing the openings does not start an argument. It starts a **framing** phase, in which
every member is asked what the Committee actually disagrees *about*.

"Codex prefers A, Claude prefers B, who wins?" is rarely the real dispute. Underneath it
there is normally a proposition — *does accepting digit-root subsection sequences materially
reduce citation precision?* — which is both more useful than the question that was asked
and, often, answerable.

`disputes.py` keeps those as numbered objects with a lifecycle:

```text
OPEN ──▶ EVIDENCE_OFFERED ──▶ RESOLVED
  └──────────────┴───────────▶ UNRESOLVED   (the case concluded without settling it)
```

Identifiers and attribution are the docket's to assign, never the member's. Two members
naming the same dispute produce one entry with both names against it, rather than two
questions that then have to be argued separately. A question no artifact could settle is
marked as such — a question of judgement is not a defective question of fact, and it is not
handed to the evidence phase.

**A question closes only when every participating member names it settled**, counted rather
than asserted: the same unanimity standard the Committee applies to concluding at all. One
member cannot close a question the others are still arguing.

### 3. Evidence, fastened to what it bears on

Members with an execution environment are then asked to answer the docket — and what they
produce re-enters the deliberation everyone else is having:

```text
opening positions (sealed)
  ↓
framing            ← what do we actually disagree about?
  ↓
evidence           ← engineering chamber answers the docket
  ↓
cross-examination  ← docket and evidence record in front of every member
  ↓
revision           ← evidence since your last position is a reason to change it
  ↓
assessment         ← which questions are settled? can we conclude?
  ↓
next round         ← docket and record carry forward, and grow
```

An entry carries a kind (`test-result`, `benchmark`, `diff`, `failing-example`,
`corpus-measurement`, `profiler-output`, `static-analysis`, `reproduction`,
`source-reading`), the finding, and — where another member could re-run it — the exact
command. Crucially it also arrives **attached**: `bears_on` names the claim identifiers it
tests, `answers` names the disputed question it was gathered to settle, and `stance` says
which way it cuts. That is what keeps the dispute out of the prose transcript.

Identity, attribution, and round are **stamped by the engine**, never accepted from the
reply, so a member cannot sign its evidence with someone else's name. References are
checked too: an artifact fastened to a claim or question that was never made has the
reference dropped, since a dangling citation reads as corroboration of something nobody
said.

Four rules make this evidence rather than assertion:

- **A member without an execution environment is never asked**, and produces nothing if it
  is. It is told explicitly not to report test results or file contents as though it had
  observed them.
- **A failed investigation costs no seat.** Producing no evidence is a normal outcome;
  losing a vote over a dead sandbox is not. A failure in a *deliberation* phase still drops
  the member.
- **Nothing is applied.** `patch-authoring` submits a diff as evidence. AVFD has no code
  path that writes to a repository.
- **Evidence buys relevance, never weight.** Two reasoning models outvote one coding agent
  whatever it ran.

## Falsification

Every claim is asked the same question: *what would make you withdraw this?*

```text
"I recommend A."                                   ← a position
"I recommend A, and I would withdraw it if the     ← a claim that can be tested
 corpus measurement showed precision below 0.9."
```

A `Claim` therefore carries `falsification` alongside its statement and confidence. A
proposition whose proponent cannot say how to refute it is advocacy, and the Committee is
entitled to know how many of those it was handed: `unfalsifiable_claims` is counted and
reported rather than suppressed. A member is still entitled to hold such a claim — it is
simply on the record that it did.

This is also what makes disagreement experimentally resolvable. A disputed question with
proposed tests, and claims with stated refutation conditions, is a dispute the evidence
phase can actually work on.

## Changing your mind

A change of position under evidence is the deliberation succeeding, and is recorded as such
rather than left to be inferred by diffing two transcripts. Each round produces a
`PositionChange` per member:

| field | source |
| --- | --- |
| `changed`, `moved_from_opening` | **computed** by comparing recommendations |
| `confidence_before`, `confidence_after`, `shift` | **computed** from the claims |
| `reason`, `prompted_by` | the member's own account |

Everything factual is read off the positions. A member that quietly reverses itself while
reporting no change is recorded as having changed; a member that reports a change it did not
make is not. `Position.confidence` is itself derived — the mean of the claim confidences —
so a position cannot report a confidence its own claims do not support.

## Counting

Status is counted from the members' final recommendations rather than asked for, so a
dissent cannot be reported away. What "carries the room" means is a `DecisionRule`, not a
constant: `StrictMajority` is the default, `Supermajority(fraction)` and `Unanimity` ship
with it, and the engine takes any implementation.

```python
Committee(agents, decision_rule=Supermajority(2 / 3))
```

The protocol is N-agent throughout. Nothing assumes three members, an odd number, or a
simple majority. `INSUFFICIENT_EVIDENCE` and `REFERRED_TO_PRIME_MINISTER` remain the
members' own judgement to declare.

A dissent is kept in full — the dissenting member's recommendation and its unresolved
objections are reported alongside the majority. No member is asked to abandon its position
to manufacture unanimity. **Dissent is part of the output, not a protocol failure.**

A `FinalReport` therefore carries rather more than a recommendation:

| | |
| --- | --- |
| `recommendations`, `tally` | who held what, and how it fell |
| `confidence` | mean stated confidence of the members behind the result |
| `dissent_objections` | what the dissent would not concede |
| `disputed_questions` / `unresolved_questions` | what was at issue, and what was never settled |
| `opening_positions`, `opening_intact` | what each member thought before it heard anyone |
| `position_changes` / `minds_changed` | who moved, when, which way, and why |
| `evidence`, `evidence_summary` | the artifacts, and a count of them |
| `unfalsifiable_claims` | claims advanced with no stated way to refute them |

`confidence` is an average of what the members said about themselves. It is not a
probability that the recommendation is correct and is never presented as one.

## What each member is told

Every member is told, on every invocation, what kind of question this is, why this
Committee was convened, who else is on it, what it may itself do, and that its capabilities
buy it no extra authority:

```text
Question type:
- ENGINEERING

Why this Committee was convened:
- Engineering question: members whose execution environment can produce
- reproducible evidence are seated.

Your capabilities:
- deliberate
- test-execution
...

Every seated member carries one vote.
Capability decides which questions you may sit on. It never decides how much
your vote weighs, and the ability to modify code confers no additional authority.
```

The roster is built once per case by the engine and rendered through a single function, so
every adapter receives the same authoritative membership rather than assembling its own.

What each phase may see:

- **Proposal** — identities of the other members, but *not* their positions, evidence, or
  docket. Members are told the answer is sealed and that a later change will be read against
  it, so independence is a stated expectation on top of a structural guarantee.
- **Framing** — every opening position, and the docket so far. Explicitly *not* an
  invitation to argue yet.
- **Evidence** — the docket, every position on the table, and the record so far. Asked only
  of members with an execution environment.
- **Challenge** — every other participating member's position, attributed by name, plus the
  docket and the evidence record, with the instruction to challenge reasoning and evidence,
  not membership or authority.
- **Revision** — a reminder that the member still votes, may change its mind, may adopt a
  better argument, need not defend its original proposal, and that unresolved disagreement
  beats artificial consensus — plus a request to say *why* it moved, and a warning that
  whether it moved is determined by comparison rather than by what it reports.
- **Assessment** — which disputed questions this member considers settled, and whether the
  Committee can conclude at all.

Provider names appear only in configuration. The deliberation protocol names no model, so a
new adapter joins by being configured, not by editing the protocol.

## Persisted roster

```json
"committee": {
  "question_type": "MIXED",
  "attached_members": ["claude-api", "gpt", "claude", "codex"],
  "voting_members": ["claude-api", "gpt", "claude", "codex"],
  "participating_members": ["claude-api", "gpt", "claude", "codex"],
  "unavailable_members": [],
  "excluded_members": {},
  "member_chambers": {"gpt": "General deliberation", "codex": "Engineering"},
  "minimum_quorum": 2,
  "attendance": "4/4",
  "degraded": false,
  "joint": true
}
```

`attendance`, `degraded`, `joint`, and `chambers_represented` are derived from the
membership lists rather than stored independently, so a record can never claim an
attendance its own roster contradicts.

## Constitutional principles

1. **The matter must eventually be concluded.** Deliberation has a hard round limit (three
   by default). If the Committee cannot achieve a common procedural conclusion, the matter
   is referred to the Prime Minister.
2. **The Committee shall avoid unintended consequences.** AVFD is advisory and read-only by
   design. The engine contains no implementation or repository-editing path — an
   Implementation Note is a document for a human, not a warrant for the Committee to edit
   code, and a patch is submitted as evidence rather than applied.
3. **Membership is explicit, and depends on the question.** A member absent for one case
   has not resigned; a member the question does not enfranchise has not been demoted.
   Quorum is configurable, and losing an optional member does not crash deliberation as
   long as quorum holds.
4. **Capability confers relevance, not authority.** Every seated member carries one vote.
5. **Opinions are formed before they are compared.** No member may see another's opening
   position before committing its own, and the openings are kept.
6. **The Committee says what it did not settle.** A disputed question that no evidence
   answered and no member closed is reported as unresolved, by name.

## Module map

| Module | Responsibility |
| --- | --- |
| `franchise.py` | who is enfranchised for a question type |
| `voting.py` | decision rules, tallying, dissent |
| `question.py` | reading a question type from a problem statement |
| `sealing.py` | the ballot box for opening positions |
| `disputes.py` | the docket of disputed questions and its lifecycle |
| `claims.py` | claim identity, evidence attachment, movement, summaries |
| `engine.py` | orchestration: rounds, phases, quorum, persistence |
| `models.py` | the shared vocabulary — capabilities, roster, evidence, report |
| `agents/deliberating.py` | every phase, written once |
| `agents/prompting.py` | all protocol text; no adapter may reword it |
| `notes.py` | Implementation Note drafting and ratification |
| `gui.py` | composer page and outcome page |
| `storage.py` | the `.avfd/cases/<id>/` record |

## A note on democracy

The software does not claim that consensus equals truth. It merely makes disagreement
explicit, preserves a transcript of the argument, and prevents deliberation from continuing
indefinitely.

What it now also does is refuse to let the wrong room answer the question — and refuse to
let the room that can run the tests mistake that for the right to decide what should be
built.

If the Committee remains divided, the matter is referred to the Prime Minister.
