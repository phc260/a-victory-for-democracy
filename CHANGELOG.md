# Changelog

## v0.4.0 — Capability is not entitlement

> **Capability determines who may serve. Policy determines who does serve.**

Being able to answer a question was, until now, a right to vote on it. It no longer is.

- **An appointment layer.** New rule module `appointment.py`, engine-free like `franchise.py`
  and `voting.py` and reading no capability at all. A `CommitteePolicy` carries the members
  it does not appoint — each with its reason — the Prime Minister's explicit appointments,
  which override it, and the resource terms a Treasury would need.
- **Two-stage selection.** `question → capability matching → eligible candidates →
  appointment policy → the actual Committee`. The policy is applied first and cannot be
  overturned from below: a barred agent is seated by no chamber, no fallback, and no
  shortfall. A committee left short by appointment is reported short.
- **Three standings, kept apart.** `Appointment` records what an agent is *for a case* —
  **Committee Member** (votes), **Witness** (gives evidence, holds no vote), **Executor**
  (carries the decision out; named in the Implementation Note, never invoked, since AVFD
  still writes to no repository). `CommitteeRole` remains the hat worn for one invocation.
  An agent may hold several, and none implies another.
- **Membership and execution are separate appointments.** The executor is chosen from every
  agent present that can author a patch — seated, summoned, or neither — preferring one that
  did not vote on the recommendation. A member is not preferred, and not disqualified: where
  every capable agent also voted, `executor_conflict` marks the nomination as wanting the
  Prime Minister's approval rather than dropping it. Testifying is neither necessary nor
  sufficient for the job.
- **Witnesses are summoned, and vote on nothing.** The Committee's docket goes to every
  witness each round; their evidence is stamped, attributed, and weighed exactly as a
  member's is. A witness never appears in `participating_members`, in the quorum
  arithmetic, or in the tally, and an absent witness is not an empty seat. On a question of
  judgement none is summoned at all — nothing there is settled by running something.
- **Claude Code is a witness and executor by default.** Its context belongs to the
  implementation work, and an agent that wrote the code under review should not vote on
  whether the code is right. Neither reason is about what it can do, and neither is
  permanent: `--allow-member claude` seats it for a case. `--recuse` is the other direction,
  withdrawing a seat on conflict-of-interest grounds while leaving the evidence.
- **Room for a Treasury.** `CommitteePolicy.max_rounds` is enforced as a ceiling — policy may
  spend fewer rounds than the caller asked for, never more. `token_budget` is recorded in the
  case file and **not enforced**, and the record says so (`token_budget_enforced: false`).
- **The record says who sat, who was summoned, and under what terms.** `CommitteeRoster`
  gains `witnesses`, `appointed_members`, `executor_candidates`, and derived `executors` and
  `executor_conflict`; the case file carries
  the policy; an Implementation Note names its evidence sources and a suggested executor.
  All defaulted — older records load unchanged.

## v0.3.1 — Sitting with the members you have

A deployment change, not a protocol one. AVFD now convenes cleanly on whatever this
machine can actually reach, and says plainly when that is one member.

- **A general-purpose deliberator reached by a local command.** `AntCliAgent` attaches
  Claude through the `ant` CLI with no repository and no shell, so it sits in the general
  chamber — a deployment whose entitlement is a subscription rather than separately billed
  API access now has a chamber for questions of judgement. Chamber follows capability, never
  transport. Override the command with `AVFD_ANT_COMMAND`.
- **Attachment is what the machine has.** A CLI that is not installed is no longer attached,
  the same way a provider with no credential was already not attached. An absent provider is
  a capability this deployment lacks — not a configuration error, not a missing member, and
  not grounds to degrade a session. **No particular provider is required**, `OPENAI_API_KEY`
  included. `doctor` reports `not installed` or `no credential` so the fix stays visible.
  The hardcoded exclusion of the Gemini CLI is gone: installing the command attaches it.
- **A committee of one is a committee.** The default quorum is one. A question that
  enfranchises a single member is heard by that member, and no member the question does not
  enfranchise is seated to make up the numbers.
- **A room of one is never reported as agreement.** Every decision rule holds that one member
  carries the room; `status_for` now checks for a sole member first and returns
  `REFERRED_TO_PRIME_MINISTER`. The advice survives verbatim, the decision goes upward, and
  the sole member is told it is sitting alone rather than left to write as though it had been
  agreed with. `CommitteeRoster.sole_member` records the condition; the terminal and the
  outcome page show `SOLE MEMBER`.
- **Requiring a member is explicit.** `AVFD_REQUIRED_MEMBERS` names members this deployment
  insists on, and `--quorum N` insists on a size. Neither is set by default.

## v0.3.0 — Procedural safeguards

> “The trick is not finding the right answers, it's finding the right questions.”

The deliberation protocol gains four stages of structure, in the order
*independent opinions first, the right questions second, evidence third, decision last*.

- **Blind opening positions, enforced.** Every member commits a position before any other
  is visible. The ledger in `sealing.py` refuses to be read until the box is closed, the
  opening call carries no positions, evidence, or docket, and each opening is digested and
  kept verbatim so a later change of mind can be read against it.
- **Disputed questions are first-class.** A framing phase between the openings and the
  argument establishes what the members actually disagree about. Questions are numbered,
  merged when two members raise the same one, tracked through
  `open → evidence-offered → resolved`, and — when the case ends without settling them —
  reported as unresolved by name. A question closes only on unanimity among participating
  members.
- **Evidence arrives attached.** Artifacts carry an id, a stance (supports / undercuts /
  inconclusive), the claim ids they bear on, and the disputed question they answer.
  Dangling references are dropped.
- **Claims carry falsification criteria.** Every claim is asked what result would make its
  proponent withdraw it; claims with no answer are counted and reported.
- **Position changes are recorded, and computed.** Whether a member moved, whether it moved
  from its opening, and which way its confidence went are derived from the positions; only
  the reason comes from the member.
- **The report says what was not settled.** `unresolved_questions`, `position_changes`,
  `opening_positions`, `evidence_summary`, `unfalsifiable_claims`, and `confidence` join the
  recommendation, tally, and dissent.

## v0.2.0 — Question-dependent committees

Membership is no longer a standing property of an agent. It is decided per case, by the kind
of question being asked.

- Agents declare **capabilities**; an execution environment places a member in the
  engineering chamber, its absence in the general chamber.
- `--question-type general|engineering|mixed|auto` selects the committee. `auto` reads the
  problem statement and defaults to general deliberation.
- General-purpose deliberators attach over the Claude Messages API, the OpenAI Responses
  API, and the Gemini API — no repository, no shell, no new dependency.
- Coding agents deliberate *and* give evidence: test results, benchmarks, diffs, corpus
  measurements, profiler output, reproductions. The record carries into later rounds.
- Voting weight is uniform; the threshold is a pluggable `DecisionRule`.
- A committee that cannot form the preferred chamber widens and says so
  (`FALLBACK MEMBERSHIP`) rather than answering as though it were the right room.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## v0.1.1 — Implementation Notes

A concluded case can be written up as a structured Implementation Note: what to do, under
what constraints, and how to check it was done. Drafted once, ratified once, no revision
loop.

## v0.1.0 — Committee Room

Independent proposals, cross-examination, revision, and a counted outcome under a hard round
limit. Membership, participation, and availability kept distinct; dissent preserved in the
record.
