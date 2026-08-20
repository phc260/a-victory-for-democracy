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

And its companion, which stops that rule from becoming an automatic right to a seat:

> **Capability determines who may serve. Policy determines who does serve.**

Being fit to answer a question is not the same as being appointed to vote on it. See
[Capability is not entitlement](#capability-is-not-entitlement).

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
| **Voting member** | enfranchised for *this question type*, and appointed to sit |
| **Participating** | enfranchised and available for this case |
| **Unavailable** | enfranchised but absent — still a member |

A member the question does not enfranchise is *not* an empty seat and does not degrade the
session; it is listed as not seated, with the reason. A member that *is* enfranchised and
absent is an empty seat, and says so.

**Witness** is a fifth thing and deliberately not one of these states: a standing without a
vote, outside the quorum arithmetic, whose absence is nobody's empty seat. See
[Three standings, one agent](#three-standings-one-agent).

### When the right room cannot sit

A question whose chamber cannot reach quorum has an honest answer: this deployment holds
nobody appointed to hear it. That answer is better than a committee of the wrong
specialists, so widening the franchise is an authorisation rather than a reflex — policy
must set `allow_fallback`, or the Prime Minister must pass `--allow-fallback`. Without it,
no Committee is formed and the matter goes upward, where appointing a member or authorising
the other chamber are both available and both visible.

Where widening *is* authorised, AVFD does not pretend about it. The franchise widens to the
other chamber, and the session is marked `FALLBACK MEMBERSHIP` — in the terminal, on the outcome page, and in the context handed to
every member:

```text
COMMITTEE STATUS: FALLBACK MEMBERSHIP
The preferred Committee for this kind of question could not be formed.
Record this limitation in your position rather than answering past it.
```

If there is no other chamber to widen to, that is a lost quorum, reported as one. A
committee too small to deliberate is never disguised by seating the wrong members.

### A committee of one

N includes one. A question may enfranchise exactly one of the members a deployment has —
a single reasoning model on a question of judgement, with the coding agents standing down —
and that is a legitimate committee, not a deficient one. AVFD sits, and does two things it
would not do for a larger room.

It says so, in the terminal, on the outcome page, and in the context handed to the member:

```text
COMMITTEE STATUS: SOLE MEMBER
One member is not a Committee. A single participant's recommendation is advice,
not an agreement, and the matter goes to the Prime Minister for decision.
```

And it refuses to report the result as agreement. Every decision rule in `voting.py` holds
that one member carries the room — arithmetically true, institutionally false, since there
was nobody to disagree. `status_for` checks for a room of one before it checks anything
else and returns `REFERRED_TO_PRIME_MINISTER`: the advice stands, in full, and the decision
goes where it was always going to go. A case decided by one member is therefore also
ineligible for an Implementation Note, which requires unanimity.

What AVFD does *not* do is manufacture a second member. Seating an agent the question does
not enfranchise, to avoid admitting that only one turned up, answers the question in the
wrong room to conceal the first fact.

### Absence is not misconfiguration

An adapter is attached when this machine can actually reach it: the command is installed,
or the credential is present. A provider that fails either test is not attached at all —
it is a capability this deployment does not have. Nothing fails at startup, no committee
selection breaks, and no session is degraded for want of a member the operator never had.
`doctor` reports which is missing, `not installed` or `no credential`, so the fix is
visible without the absence being treated as a fault.

The one exception is stated by the operator, not inferred: `AVFD_REQUIRED_MEMBERS` names
members this deployment insists on, and a case that cannot seat one stops.

Membership is a function of capability, never of transport. A member reached by a local
command and one reached by an API sit in the same chamber if they hold the same
capabilities: what puts an agent in the engineering chamber is a repository and a shell,
not the fact that it is a CLI.

### Capability is not entitlement

> **Capability determines who may serve. Policy determines who does serve.**

Everything above answers a question about fitness: whose capabilities make them relevant to
this kind of question. That is necessary for a seat and not sufficient for one. Selection
therefore runs in two stages, and `franchise.select` performs them in this order:

```text
question → capability matching → eligible candidates
         → appointment policy  → the actual Committee
```

`appointment.py` holds the second stage and reads no capability at all. A `CommitteePolicy`
carries the members it does not appoint — each with the reason, so the record says *why*
rather than showing a bare absence — the Prime Minister's explicit appointments, which
override it, and the resource terms a Treasury would need.

The policy is applied **before** the chamber logic and is not negotiable by anything below
it. A barred agent is not a candidate for its own chamber, for the other chamber, or for a
fallback committee: if a shortfall could overturn the policy, the policy would mean nothing
precisely when it mattered. A committee left short by appointment is reported short.

Two reasons an agent may be capable and unseated recur, and neither is about competence:

- **Fiscal.** A coding agent's context is a real resource. Spending it arguing about the
  work is spending it instead of doing the work.
- **Institutional.** An agent that wrote or changed the implementation under review should
  not be one of the votes on whether that implementation is right. `--recuse` withdraws a
  seat for a single case on exactly this ground, and the reason goes into the record.

Neither is a property of the agent, and neither is permanent: `--allow-member` seats it.

### Three standings, one agent

An agent may hold several. What it is *for this case* is what decides what it may do in it.

| Standing | Powers | Vote |
| --- | --- | --- |
| **Committee Member** | sealed opening, framing, challenge, revision, one vote in the tally | yes |
| **Witness** | inspect the repository, reproduce, run tests, benchmark, produce a diff, explain code it wrote | no |
| **Executor** | carry the decision out afterwards | no |

`Appointment` records the standing for a case; `CommitteeRole` remains the hat worn for one
invocation. The two are deliberately separate: a member gathering evidence and a witness
gathering evidence are handed the same role and do the same work, and only one of them then
votes on what it found.

Witnesses are summoned through the docket. A member that wants something run raises it as a
disputed question; every witness sees the docket each round and answers with artifacts. The
evidence is stamped, attributed, and weighed exactly as a member's is — `_gather_evidence`
takes members and witnesses together and treats them identically. What a witness never does
is appear in `participating_members`, in the quorum arithmetic, or in the tally. An absent
witness is not an empty seat, because nothing was owed.

**Available is not attending.** A witness costs real time and context, so the roster keeps
`witnesses` (available to be called) apart from `summoned_witnesses` (called, and therefore
invoked). Three things can summon one: the Prime Minister, a member naming it in its
assessment — checked against the witnesses already available, since a summons spends
somebody else's context and a member must not be able to spend it by inventing a name — or a
policy that authorises automatic attendance. Ordinary proceedings invoke nobody they did not
call.

An **executor** is named and never invoked. AVFD writes to no repository, so the executor
appointment resolves to a line in the Implementation Note telling a human who should do the
work.

Its pool is every agent present that can author a patch — one that sat, one that testified,
or one that did neither. Witness and executor are separate appointments and neither implies
the other: an agent does not have to give evidence to be fit to implement, and giving
evidence does not make it fit either.

```text
executor-capable agents present
        ↓
prefer those that did not vote on this recommendation
        ↓
suggested executor
```

The preference is one-directional. A member should not implement its own recommendation
while an alternative exists, but Committee service is not a disqualification: where every
capable agent also voted, `executors` still names them and `executor_conflict` is set
against the nomination, which the terminal and the note both report as wanting the Prime
Minister's approval. Dropping the nomination silently and making it silently are equally
dishonest, and the record does neither.

    The Committee may summon the Civil Service. The Civil Service does not thereby
    acquire a seat at the table.

### Room for a Treasury

`CommitteePolicy` carries `max_rounds` and `token_budget` alongside its membership terms, so
resource policy has an existing home rather than needing a new one. `max_rounds` is enforced
as a ceiling — policy may spend fewer rounds than the caller asked for, never more.
`token_budget` is **recorded in the case file and not enforced**, and the record says so in
as many words (`token_budget_enforced: false`). A limit that is not applied must never be
reported as one that held.

### Assistance that is not membership

A vote is not the only way to take part — that is what the witness standing is for, and
`CommitteeRole` distinguishes the hats a member may wear for one invocation besides. What
none of that amounts to is a procedural clerk: nothing in the protocol requires one, and
none is implemented.

Help that reaches a case through a human — a second opinion sought outside the machinery,
a transcript read elsewhere — is exactly that: outside. It is not a member, it does not
appear on a roster, and the record does not claim it deliberated. A participant AVFD cannot
invoke is a participant AVFD does not model.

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

Everyone with an execution environment is then asked to answer the docket — the seated
members that can run something, and the witnesses the Committee has summoned — and what
they produce re-enters the deliberation everyone else is having:

```text
opening positions (sealed)
  ↓
framing            ← what do we actually disagree about?
  ↓
evidence           ← engineering chamber and summoned witnesses answer the docket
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

Five rules make this evidence rather than assertion:

- **A member without an execution environment is never asked**, and produces nothing if it
  is. It is told explicitly not to report test results or file contents as though it had
  observed them.
- **A witness is asked on exactly the same terms**, and its artifacts are stamped, attached,
  and weighed like anyone else's. What it does not get is a vote on what it found — which is
  what makes it safe to ask an agent about an implementation it wrote.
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

## What is being voted on

A recommendation is prose, and prose is a bad ballot. *"Use generic marker-class
validation"* and *"Adopt Implementation B with class-generic root validation"* are one
decision written by two members, and counting them as two positions manufactures a split
nobody holds.

The wrong way to fix that is to ask a model whether two recommendations mean the same thing.
It makes the tally depend on a judgement nobody voted on, and on a call that cannot be
reproduced from the record — the two properties a count must not have. So the Committee does
what a committee does: it puts a **motion**, and members vote on motions.

`motions.py` keeps the register. Identity is assigned there, never by a voter, for the same
reason claim ids and evidence attribution are: a member that could write its own motion
identity could join a bloc it was not part of. Matching is textual after normalization —
same wording, same motion — and everything else is moved as a new motion and voted on. That
is deliberately blunt. A register that merged cleverly would be a register that merged
wrongly, and the failure would be invisible in the record.

Two details are load-bearing:

- **The ballot belongs to the round, not to the position object.** A member revising by
  amending a copy of its previous position carries that position's motion id inside the
  copy. Honouring it would vote the member for a motion it has just argued against, so the
  vote is taken from `Revision.motion_id` — what the member said *this* round.
- **Abstention is not support.** `abstain` and `insufficient-evidence` carry no motion and
  are left out of the totals. Counting them towards a threshold would let silence carry a
  motion.

## Counting

Status is counted from the members' final recommendations rather than asked for, so a
dissent cannot be reported away. What "carries the room" means is a `DecisionRule`, not a
constant: `StrictMajority` is the default, `Supermajority(fraction)` and `Unanimity` ship
with it, and the engine takes any implementation.

```python
Committee(agents, decision_rule=Supermajority(2 / 3))
```

The protocol is N-agent throughout. Nothing assumes three members, an odd number, or a
simple majority — and nothing assumes two. `INSUFFICIENT_EVIDENCE` and
`REFERRED_TO_PRIME_MINISTER` remain the members' own judgement to declare, save that a room
of one is referred upward whatever it declares (see [A committee of one](#a-committee-of-one)).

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

Every agent is told, on every invocation, what kind of question this is, why this Committee
was convened, who else is on it, what it is *appointed as*, what it may itself do, and that
its capabilities buy it no extra authority:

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

Witnesses the Committee may summon (non-voting):
- Claude Code

Your appointment for this case:
- Committee Member

You are one voting member of this Committee.
The other voting members are independent peers.

Every seated member carries one vote.
Capability decides which questions you may sit on. It never decides how much
your vote weighs, and the ability to modify code confers no additional authority.
```

The roster is built once per case by the engine and rendered through a single function, so
every adapter receives the same authoritative membership rather than assembling its own. A
degraded session, a fallback committee, and a room of one each add a banner to that block,
so the limitation is in front of the member writing under it — and the room-of-one
instruction is addressed only to whoever holds the seat.

What each phase may see:

- **Proposal** — identities of the other members, but *not* their positions, evidence, or
  docket. Members are told the answer is sealed and that a later change will be read against
  it, so independence is a stated expectation on top of a structural guarantee.
- **Framing** — every opening position, and the docket so far. Explicitly *not* an
  invitation to argue yet.
- **Evidence** — the docket, every position on the table, and the record so far. Asked of
  members and witnesses with an execution environment. A witness is told in as many words
  that it holds no vote, that it will not be asked for a recommendation, and that explaining
  its own work is the job while defending it is not.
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
  "excluded_members": {"claude": "reserved for implementation work..."},
  "witnesses": ["claude"],
  "appointed_members": [],
  "member_chambers": {"gpt": "General deliberation", "codex": "Engineering"},
  "minimum_quorum": 1,
  "attendance": "4/4",
  "degraded": false,
  "sole_member": false,
  "executor_candidates": ["claude", "codex"],
  "executors": ["claude"],
  "executor_conflict": false,
  "joint": true
}
```

`attendance`, `degraded`, `sole_member`, `executors`, `executor_conflict`, `joint`, and
`chambers_represented` are derived from the membership lists rather than stored independently, so a record can
never claim an attendance its own roster contradicts. The case file also records the policy
that produced the roster, so a committee can be read back against the terms it sat under.

## Open Government

Sir Humphrey's objection to open government is that you can have openness or you can have
government, and the reason he is usually right is that openness is discretionary: someone
decides afterwards how much of what happened gets written down, and that someone has an
interest in the answer.

The design's response is to leave nobody that discretion. Three properties do most of the
work, and each already appears above in a narrower form:

**Facts are computed, opinions are asked.** Whether a member moved, how the votes fell,
whether a chamber was represented, how many claims came with no falsification criterion —
all derived from the record rather than reported by a participant with a stake in the
answer. `PositionChange`, `VoteTally`, and every `@computed_field` on `CommitteeRoster` exist
so that a flattering account of a case is not expressible.

**Absence is described, never elided.** A member not seated carries the reason it was not
seated. A question nobody answered is marked `UNRESOLVED` and named. A dissent is kept in
the dissenter's words alongside its unresolved objections. A committee that could not be
formed in the right room says so in the terminal, on the outcome page, *and* in the prompt
handed to the member writing under the limitation — which is the part that matters, since a
member told it is sitting alone writes differently from one left to assume it was agreed
with.

**A limit that did not hold is not reported as one.** `token_budget` is recorded with
`token_budget_enforced: false` beside it. The temptation to let a declared control read as
an applied one is exactly the failure mode this section exists to prevent, and it is worth
re-reading whenever a new control is added.

**A proceeding that collapses is the one that most needs a record.** The tempting place to
write the history of a case is at the end, with the report — and a sitting that loses quorum
mid-deliberation never reaches the end, so writing it there writes it never. Membership is
therefore journalled as it happens: `MembershipJournal` (`storage.py`) flushes
`membership.json` on every seating, summons, and withdrawal, carrying the roster *as it now
stands* beside the events that got it there. `case.json` keeps the Committee as convened and
is never rewritten, so the two together answer both "who was called" and "who was left" —
where `case.json` alone would show an interrupted case as a full room forever.

The same principle governs the exception. `QuorumError` carries what the adapter actually
raised, in which phase, and where the record is, because "codex failed" is a fact an operator
can do nothing with: a timeout, a non-zero exit, and a reply that would not parse are three
different bugs and read identically once the adapter's own words are dropped. The provider's
text is flattened and truncated with a mark (`describe_failure`), since the alternative to
an unhelpful diagnostic is not an entire model response pasted into a terminal.

The whole of a case is on disk as JSON under `.avfd/cases/<id>/`, phase by phase and round
by round, with `outcome.html` rendered from the same data. Nothing in the terminal is
privileged over what a reader can check later.

This does not make the Committee right. It makes it auditable, which is what software can
honestly offer in place of being right.

## Termination

> After three rounds, the Prime Minister would like his red box back.

`max_rounds` is a property of the loop, not a request in a prompt. The deliberation cannot
run more times than the ceiling, and no reply — however firmly it holds that further
deliberation is required — adds a round. `DeliberationLimits` on the policy carries it,
along with `max_witness_calls` and `max_reframes`, so the ways a proceeding could grow
sideways instead of forwards have somewhere to be bounded. A policy may lower the caller's
ceiling and may not raise it.

What happens *at* the ceiling is deterministic, because a rule applied at the moment a
proceeding runs out of time is a rule that will be tested exactly when nobody is watching:

```text
a motion carried under the rule in force  →  that recommendation, with surviving dissent
anything short of that                    →  unresolved, referred to the Prime Minister
```

Either way `terminated_at_limit` marks the record, the unresolved questions keep their names,
and the positions survive the referral. A forced ending is reported as a forced ending.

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
5. **No agent has an automatic right to a seat merely because it is capable of serving.**
   Appointment is policy, applied after capability and overridable only by the Prime
   Minister — never by a shortfall. An agent not appointed may still be summoned as a
   witness, and gives evidence without acquiring a vote.
6. **Opinions are formed before they are compared.** No member may see another's opening
   position before committing its own, and the openings are kept.
7. **The Committee says what it did not settle.** A disputed question that no evidence
   answered and no member closed is reported as unresolved, by name.
8. **Every proceeding ends.** The round ceiling is enforced by the engine, and the
   disposition at the ceiling is deterministic: what carried is reported, what did not is
   referred to the Prime Minister with its unresolved questions intact.
9. **Open Government.** Every reason, exclusion, artifact, dissent, and unmet limit is on
   the record, and the parts that reflect badly on the result are on it too. Openness here
   is mechanical rather than discretionary — see [Open Government](#open-government).

## Module map

| Module | Responsibility |
| --- | --- |
| `franchise.py` | who is enfranchised for a question type |
| `appointment.py` | who is permitted to sit, what an agent is for one case, and what a proceeding may spend |
| `motions.py` | what is being voted on, and which votes are the same vote |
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
