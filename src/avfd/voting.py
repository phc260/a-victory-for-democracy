"""Counting the Committee's votes.

Kept apart from the engine so the arithmetic of majority and dissent can be read,
and tested, without running a deliberation.
"""
from __future__ import annotations

from avfd.models import TerminalStatus, VoteTally


def normalize_recommendation(text: str) -> str:
    """Compare recommendations on their words, not their whitespace or casing."""
    return " ".join(text.split()).casefold()


def tally_votes(recommendations: dict[str, str]) -> VoteTally:
    """Group members by what they actually recommended.

    A clean majority is a group holding strictly more than half the votes. Anything
    less — an even split, or three members holding three views — is not a majority,
    and is not reported as one.
    """
    groups: dict[str, list[str]] = {}
    for member, recommendation in recommendations.items():
        groups.setdefault(normalize_recommendation(recommendation), []).append(member)

    if not groups:
        return VoteTally()

    total = len(recommendations)
    largest = max(groups.values(), key=len)
    unanimous = len(largest) == total
    clean_majority = len(largest) * 2 > total

    if not clean_majority:
        # No group carries the room: every member is recorded as holding their own view.
        return VoteTally(
            majority_members=[],
            dissenting_members=sorted(recommendations),
            majority_recommendation=None,
            dissenting_recommendations={m: recommendations[m] for m in sorted(recommendations)},
        )

    dissenters = sorted(m for m in recommendations if m not in largest)
    return VoteTally(
        majority_members=sorted(largest),
        dissenting_members=dissenters,
        majority_recommendation=recommendations[largest[0]],
        dissenting_recommendations={m: recommendations[m] for m in dissenters},
        unanimous=unanimous,
    )


def status_for(tally: VoteTally) -> TerminalStatus:
    """Classify a concluded deliberation by how the votes actually fell."""
    if tally.unanimous:
        return TerminalStatus.UNANIMOUS_RECOMMENDATION
    if tally.majority_members and tally.dissenting_members:
        return TerminalStatus.MAJORITY_RECOMMENDATION_WITH_DISSENT
    return TerminalStatus.SPLIT_RECOMMENDATION
