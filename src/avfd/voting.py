"""Counting the Committee's votes.

Kept apart from the engine so the arithmetic of majority and dissent can be read,
and tested, without running a deliberation.

Three properties are structural rather than configurable:

- **One member, one vote.** A member that can run the test suite does not thereby
  out-vote one that cannot. Its execution environment decides which questions it may
  sit on, never how much its vote weighs.
- **Dissent survives.** A group that does not carry the room under the decision rule
  in force is recorded holding its own view, not folded into a tidier majority.
- **One member is not a Committee.** A sole participant's recommendation is advice.
  It is never reported as unanimity, whatever the arithmetic says.

The threshold itself *is* configurable: `StrictMajority` is the default, but the
protocol takes any `DecisionRule`, so nothing here assumes simple majority voting.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod

from avfd.models import Ballot, Disposition, TerminalStatus, VoteTally


class DecisionRule(ABC):
    """When a group of members is large enough to carry the Committee."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def carried(self, largest: int, total: int) -> bool:
        """Does a group of `largest` members carry a Committee of `total`?"""


class StrictMajority(DecisionRule):
    """More than half. An even split carries nothing."""

    name = "strict majority"

    def carried(self, largest: int, total: int) -> bool:
        return largest * 2 > total


class Supermajority(DecisionRule):
    """A stated fraction of the seated members, rounded up."""

    def __init__(self, fraction: float = 2 / 3):
        if not 0.5 < fraction <= 1.0:
            raise ValueError("a supermajority must exceed one half and cannot exceed unanimity")
        self.fraction = fraction

    @property
    def name(self) -> str:
        return f"supermajority ({self.fraction:.2f})"

    def carried(self, largest: int, total: int) -> bool:
        # The epsilon keeps an exact fraction (2/3 of 3) from being pushed up a seat
        # by binary floating point.
        return total > 0 and largest >= math.ceil(total * self.fraction - 1e-9)


class Unanimity(DecisionRule):
    """Every participating member, or nothing."""

    name = "unanimity"

    def carried(self, largest: int, total: int) -> bool:
        return total > 0 and largest == total


DEFAULT_RULE = StrictMajority()

# Said once, so the terminal, the case record, and the prompt handed to the member
# all give the same account of a room of one.
SOLE_MEMBER = (
    "One member is not a Committee. A single participant's recommendation is advice, "
    "not an agreement, and the matter goes to the Prime Minister for decision."
)


def sole_member(tally: VoteTally) -> bool:
    """Did exactly one member vote?

    Read off the tally rather than the roster, so a Committee reduced to one member
    part-way through a case counts the same as one seated alone.
    """
    return len(tally.majority_members) + len(tally.dissenting_members) == 1


def normalize_recommendation(text: str) -> str:
    """Compare recommendations on their words, not their whitespace or casing.

    Retained for the note flow, which checks that a case recorded as unanimous really
    does carry one shared recommendation. It is not how votes are counted.
    """
    return " ".join(text.split()).casefold()


def as_ballots(votes: dict[str, Ballot | str]) -> dict[str, Ballot]:
    """Accept ballots, or bare prose from a caller that has no motions.

    A recommendation with no motion behind it votes for itself: its own text becomes
    its identity, which is the old behaviour and still deterministic.
    """
    return {
        member: vote if isinstance(vote, Ballot) else Ballot(recommendation=vote)
        for member, vote in votes.items()
    }


def _identity(ballot: Ballot) -> str:
    """What this ballot is a vote *for*, as an identity two members can share."""
    return ballot.motion_id or normalize_recommendation(ballot.recommendation)


def tally_votes(
    votes: dict[str, Ballot | str], *, rule: DecisionRule | None = None
) -> VoteTally:
    """Group members by the motion they voted for.

    Each member contributes exactly one vote; the mapping is keyed by member, so a
    member cannot appear twice however many artifacts it brought.

    Blocs are formed on motion identity, never on prose. Two members supporting `M2`
    are one bloc whatever they wrote, and their reasoning survives separately in
    `dissenting_recommendations` and in the positions themselves.

    A member that abstains, or holds the evidence insufficient, has not voted for
    anything: it is recorded and left out of the totals, since counting an abstention
    towards a threshold would let silence carry a motion.
    """
    rule = rule or DEFAULT_RULE
    ballots = as_ballots(votes)
    abstaining = sorted(m for m, b in ballots.items() if b.disposition is not Disposition.SUPPORT)
    cast = {m: b for m, b in ballots.items() if m not in abstaining}

    groups: dict[str, list[str]] = {}
    for member, ballot in cast.items():
        groups.setdefault(_identity(ballot), []).append(member)

    abstentions = {m: ballots[m].disposition for m in abstaining}
    if not groups:
        return VoteTally(
            decision_rule=rule.name,
            abstaining_members=abstaining,
            abstentions=abstentions,
        )

    total = len(cast)
    largest = max(groups.values(), key=len)
    unanimous = len(largest) == total
    motions = {_identity(b): b.motion_id for b in cast.values() if b.motion_id}

    if not rule.carried(len(largest), total):
        # No group carries the room: every member is recorded as holding their own view.
        return VoteTally(
            majority_members=[],
            dissenting_members=sorted(cast),
            majority_recommendation=None,
            dissenting_recommendations={m: cast[m].recommendation for m in sorted(cast)},
            dissenting_motions={m: cast[m].motion_id for m in sorted(cast) if cast[m].motion_id},
            decision_rule=rule.name,
            abstaining_members=abstaining,
            abstentions=abstentions,
        )

    dissenters = sorted(m for m in cast if m not in largest)
    carried = cast[largest[0]]
    return VoteTally(
        majority_members=sorted(largest),
        dissenting_members=dissenters,
        majority_recommendation=carried.recommendation,
        majority_motion=carried.motion_id,
        dissenting_recommendations={m: cast[m].recommendation for m in dissenters},
        dissenting_motions={m: cast[m].motion_id for m in dissenters if cast[m].motion_id},
        unanimous=unanimous,
        decision_rule=rule.name,
        abstaining_members=abstaining,
        abstentions=abstentions,
        motions=sorted(set(motions.values())),
    )


def status_for(tally: VoteTally) -> TerminalStatus:
    """Classify a concluded deliberation by how the votes actually fell.

    A room of one is the first thing checked. Every decision rule in this module
    holds that a single member carries the room, which is arithmetically true and
    institutionally false: there was nobody to disagree. Rather than report that as
    unanimity, the matter is referred upward, where a decision was always going to
    be taken anyway.
    """
    if sole_member(tally):
        return TerminalStatus.REFERRED_TO_PRIME_MINISTER
    if tally.unanimous:
        return TerminalStatus.UNANIMOUS_RECOMMENDATION
    if tally.majority_members and tally.dissenting_members:
        return TerminalStatus.MAJORITY_RECOMMENDATION_WITH_DISSENT
    return TerminalStatus.SPLIT_RECOMMENDATION
