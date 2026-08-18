# Changelog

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
