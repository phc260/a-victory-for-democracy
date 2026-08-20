# Changelog

## Unreleased

- **A sitting that collapses now explains itself.** A member whose adapter failed took the
  diagnosis with it: `QuorumError` reported only *who* failed, and the `MembershipEvent`
  holding the exception died in memory because `_finish` — which files the events with the
  report — is never reached. The error now names the phase and carries the exception type
  and message (`describe_failure`, flattened and truncated with a mark), and points at the
  case directory.
- **`membership.json`.** New `MembershipJournal` (`storage.py`) flushes every seating,
  summons, and withdrawal to disk as it happens, together with the roster as it then stands.
  A case that stops mid-deliberation now says which member left, in which round and phase,
  what was raised, and when. `case.json` still records the Committee as convened and is
  still never rewritten; the journal is what says what it became.
- **Unanimity is read off the ballots, not the wording.** `tally_votes` forms blocs on
  motion identity so two members wanting the same thing in different words are one bloc —
  but the Implementation Note flow then compared normalized *prose* and raised
  `FalseUnanimityError`, refusing a note to exactly the cases motions were introduced to
  make legible. `carried_motion` (`notes.py`) accepts a case where every participating
  member voted for one motion, and the note records the motion's registered wording.
  Reports with no register are still read on their prose, so v0.1.0-era cases are
  unaffected. Strict either way: a dissent, or a member outside the majority, still
  defeats a recorded unanimity.
- **A ceiling of zero no longer prints as no ceiling.** `max_witness_calls=0` is the
  tightest limit there is and was rendered `unbounded` by `value or 'unbounded'`.
- **The distribution version matches the runtime one.** `pyproject.toml` said 0.3.0 while
  `avfd.__version__` — which stamps Implementation Note provenance — said 0.5.0.
- **The failure this was written from, named.** A coding agent's round-one revision call
  did not answer within `run_command`'s 600s ceiling, and surfaced as
  `RuntimeError: Command timed out: <command>` — reproduced from the case record, and
  again at twice the ceiling from the repository the sitting was about. The ceiling
  itself is unchanged: how long a sitting may cost is an operator's decision, not a bug.

## v0.5.0 — Commissioning

The architecture is frozen; this pass makes it safe to run. Each item closes a failure
that a reader of the record could not have detected afterwards, which is the difference
between a machine that behaves well and one that can be trusted to.

- **No phantom votes.** A member that answers one phase and fails the next leaves the
  Committee, and leaving is total: `_finish` counts only members still on the roster,
  so `set(recommendations) == set(participating_members)` holds by construction. A
  revision from an agent that died before the votes were counted is no longer a vote,
  a majority, or a dissent.
- **Votes are cast on motions, not on prose.** New rule module `motions.py` keeps a
  register of what the Committee is actually voting on. Two members who want the same
  thing in different words are one bloc; their reasoning survives separately in the
  positions. Matching is textual and deterministic — no model is ever asked whether
  two recommendations mean the same thing. `abstain` and `insufficient-evidence` are
  dispositions that carry no motion, and are left out of the totals rather than
  counted as support.
- **The round ceiling is the engine's.** `max_rounds` was already a bound on the loop;
  it is now also a deterministic disposition. At the limit a motion that carries is
  reported with its surviving dissent, and anything short of that — a split, an
  abstaining room, a Committee of one — goes to the Prime Minister with its unresolved
  questions intact. `terminated_at_limit` marks the record either way, and no reply
  insisting that further deliberation is required adds a round.
- **`DeliberationLimits`** groups `max_rounds`, `max_witness_calls`, and `max_reframes`
  on the policy, so the ways a proceeding could grow sideways have somewhere to be
  bounded. Witness calls are counted and capped.
- **The Civil Service attends when summoned.** Being an available witness no longer
  means being invoked. Witnesses attend on an explicit summons — the Prime Minister's
  (`--summon`), the Committee's (named in an assessment, checked against the witnesses
  already available), or a policy that authorises automatic invocation. An ordinary
  proceeding now spends nobody's context but the Committee's.
- **Qualified failure beats the wrong room.** Widening the franchise to another chamber
  requires `allow_fallback` on the policy or `--allow-fallback`. Without it, a question
  whose chamber cannot reach quorum produces no Committee and a referral to the Prime
  Minister, rather than a committee of the wrong specialists.
- **Collision-safe case ids.** `20260818T054822Z-a81f42c7`: still sortable, no longer
  able to collide within a second. A new proceeding refuses to open over an existing
  record instead of overwriting it.
- **`ant` is identified, not assumed.** Apache Ant has carried that executable name
  since 2000. The adapter asks the command what it is and attaches only what
  identifies itself as an Anthropic client; `doctor` reports *Anthropic CLI*, *Apache
  Ant (not a Claude provider)*, *unrecognized*, or *not installed*. The invocation is a
  configured argv template (`AVFD_ANT_ARGV`), so a change in the CLI's surface costs a
  line of configuration.
- **Open Government, hardened.** The report carries `initial_committee` beside the
  final one and a `membership_events` log, so a member that vanished mid-proceeding is
  reconstructable rather than merely absent. The ballot box knows who it is waiting
  for, refuses to close over a missing opening from a member still present, and
  verifies the record **on disk** rather than only the copy in memory.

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
