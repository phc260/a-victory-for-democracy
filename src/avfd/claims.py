"""Claims, and what the evidence did to them.

Three jobs, all of them arithmetic on things the members already said:

- **Identity.** Every claim gets an engine-assigned id, so an artifact can be
  fastened to the proposition it tests rather than gestured at in prose.
- **Standing.** A claim's status is derived from the artifacts pointed at it, not
  declared by its proponent.
- **Movement.** Whether a member changed its mind, and which way its confidence went,
  is computed by comparing positions — never asked. Only the *reason* comes from the
  member.

Pure and engine-free, like `franchise.py`, `voting.py`, and `disputes.py`.
"""
from __future__ import annotations

from avfd.models import (
    Claim,
    ConfidenceShift,
    Evidence,
    EvidenceStance,
    EvidenceSummary,
    Position,
    PositionChange,
    Revision,
)


def claim_id(agent: str, round_no: int, index: int) -> str:
    """Readable and unique: whose claim, from which round, which one."""
    return f"{agent}-r{round_no}-c{index}"


def stamp_claims(agent: str, round_no: int, position: Position) -> Position:
    """Give every claim in a position its identifier.

    Assigned by the engine for the same reason evidence attribution is: a member that
    could number its own claims could renumber someone else's.
    """
    claims = [
        claim.model_copy(update={"id": claim_id(agent, round_no, index)})
        for index, claim in enumerate(position.claims, start=1)
    ]
    return position.model_copy(update={"claims": claims})


def index_claims(positions: dict[str, Position]) -> dict[str, Claim]:
    return {claim.id: claim for position in positions.values() for claim in position.claims if claim.id}


def evidence_for(record: list[Evidence], claim_id: str) -> list[Evidence]:
    return [e for e in record if claim_id in e.bears_on]


def supporting(record: list[Evidence], claim_id: str) -> list[Evidence]:
    return [e for e in evidence_for(record, claim_id) if e.stance is EvidenceStance.SUPPORTS]


def counter(record: list[Evidence], claim_id: str) -> list[Evidence]:
    return [e for e in evidence_for(record, claim_id) if e.stance is EvidenceStance.UNDERCUTS]


def unfalsifiable(positions: dict[str, Position]) -> list[str]:
    """Claims advanced with no stated way to refute them.

    Not an error, and not suppressed. A member is entitled to hold a position it
    cannot say how to test; the Committee is entitled to know how many of those it
    was given.
    """
    return [
        claim.id or claim.statement
        for position in positions.values()
        for claim in position.claims
        if not claim.falsifiable
    ]


def summarize_evidence(record: list[Evidence]) -> EvidenceSummary:
    """Count what was shown. Characterizing it is the members' job, not the record's."""
    by_kind: dict[str, int] = {}
    for item in record:
        by_kind[str(item.kind)] = by_kind.get(str(item.kind), 0) + 1
    return EvidenceSummary(
        total=len(record),
        reproducible=sum(1 for e in record if e.command.strip()),
        supporting=sum(1 for e in record if e.stance is EvidenceStance.SUPPORTS),
        undercutting=sum(1 for e in record if e.stance is EvidenceStance.UNDERCUTS),
        inconclusive=sum(1 for e in record if e.stance is EvidenceStance.INCONCLUSIVE),
        by_kind=dict(sorted(by_kind.items())),
    )


def same_recommendation(left: str, right: str) -> bool:
    return " ".join(left.split()).casefold() == " ".join(right.split()).casefold()


def shift_of(before: float, after: float) -> ConfidenceShift:
    if after > before:
        return ConfidenceShift.INCREASED
    if after < before:
        return ConfidenceShift.DECREASED
    return ConfidenceShift.UNCHANGED


def position_change(
    revision: Revision, previous: Position, opening: Position | None, *, round_no: int
) -> PositionChange:
    """What one member did with its position this round.

    `changed`, `moved_from_opening`, and `shift` are read off the positions. A member
    that quietly reverses itself while reporting no change is recorded as having
    changed; a member that reports a change it did not make is not.
    """
    revised = revision.position
    return PositionChange(
        agent=revision.agent,
        round=round_no,
        changed=not same_recommendation(previous.recommendation, revised.recommendation),
        moved_from_opening=(
            opening is not None
            and not same_recommendation(opening.recommendation, revised.recommendation)
        ),
        previous_recommendation=previous.recommendation,
        revised_recommendation=revised.recommendation,
        confidence_before=previous.confidence,
        confidence_after=revised.confidence,
        shift=shift_of(previous.confidence, revised.confidence),
        reason=revision.change_reason,
        prompted_by=list(revision.prompted_by),
        concessions=list(revision.concessions),
    )


def committee_confidence(positions: dict[str, Position], members: list[str]) -> float:
    """Mean stated confidence of the members behind the reported recommendation.

    An average of what the members said about themselves — not a probability that the
    recommendation is correct, and never presented as one.
    """
    held = [positions[m].confidence for m in members if m in positions]
    if not held:
        return 0.0
    return round(sum(held) / len(held), 3)
