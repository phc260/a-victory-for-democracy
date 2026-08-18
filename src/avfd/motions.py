"""What is actually being voted on.

A recommendation is prose, and prose is a bad ballot. *"Use generic marker-class
validation"* and *"Adopt Implementation B with class-generic root validation"* are
the same decision written by two members, and counting them as two positions
manufactures a split that nobody holds. Counting them as one requires knowing they
mean the same thing.

The wrong way to know that is to ask a model, which makes the tally depend on a
judgement nobody voted on and cannot be reproduced from the record. So the Committee
does what a committee does: it puts a **motion**, and members vote on the motion.
Identity comes from the register, not from the wording — two members supporting `M2`
support the same thing however differently they explain it, and their reasoning is
kept apart from their vote rather than mixed into it.

Pure and engine-free, like `franchise.py`, `voting.py`, and `disputes.py`. The
matching here is textual and deterministic: exact wording after normalization, which
merges the trivially-identical and leaves everything else to be moved as its own
motion and voted down if the Committee disagrees.
"""
from __future__ import annotations

from avfd.models import Ballot, Disposition, Motion, Position


def normalize(text: str) -> str:
    """Compare motions on their words, not their whitespace, casing, or full stop."""
    return " ".join(text.split()).casefold().rstrip(".;:")


class MotionRegister:
    """The motions before the Committee, numbered as they are moved.

    Deliberately narrow: it merges two members who moved the same motion in the same
    words, and does nothing cleverer. A member that means an existing motion says so
    by its identifier — which is what the register exists to make possible.
    """

    def __init__(self) -> None:
        self.motions: list[Motion] = []
        self._by_text: dict[str, Motion] = {}

    def __len__(self) -> int:
        return len(self.motions)

    def __iter__(self):
        return iter(self.motions)

    @property
    def ids(self) -> list[str]:
        return [m.id for m in self.motions]

    def by_id(self, motion_id: str) -> Motion | None:
        return next((m for m in self.motions if m.id == motion_id), None)

    def text_of(self, motion_id: str) -> str:
        motion = self.by_id(motion_id)
        return motion.text if motion else ""

    def move(self, text: str, *, member: str, round_no: int = 0) -> Motion:
        """Enter a motion, or join the one already on the table in those words."""
        key = normalize(text)
        existing = self._by_text.get(key)
        if existing is not None:
            if member not in existing.moved_by:
                existing.moved_by.append(member)
            return existing
        motion = Motion(
            id=f"M{len(self.motions) + 1}",
            text=" ".join(text.split()),
            moved_by=[member],
            round_moved=round_no,
        )
        self.motions.append(motion)
        self._by_text[key] = motion
        return motion

    def resolve(self, *, motion_id: str, text: str, member: str, round_no: int = 0) -> Motion | None:
        """Which motion is this member voting for?

        An identifier that exists wins: a member saying `M2` means `M2`, whatever it
        then writes. Otherwise the text is moved as a motion of its own — new wording
        is a new motion, and the Committee decides whether to support it. A member
        that supplies neither is voting for nothing, which is an abstention and is
        handled by the caller.
        """
        known = self.by_id(motion_id) if motion_id else None
        if known is not None:
            if member not in known.supported_by:
                known.supported_by.append(member)
            return known
        if text.strip():
            motion = self.move(text, member=member, round_no=round_no)
            if member not in motion.supported_by:
                motion.supported_by.append(member)
            return motion
        return None

    def snapshot(self) -> list[dict]:
        return [m.model_dump(mode="json") for m in self.motions]


def stamp(
    register: MotionRegister,
    position: Position,
    *,
    member: str,
    round_no: int = 0,
    motion_id: str | None = None,
    text: str | None = None,
) -> Position:
    """Fix which motion a position votes for, and record the member behind it.

    Stamped by the engine for the same reason claim ids and evidence attribution are:
    a member that could assign its own motion identity could join a bloc it was not
    part of, or leave one it was.

    `motion_id` and `text` let the caller supply the vote from *this round's* reply
    rather than from the position object. That distinction is load-bearing: a member
    revising by amending a copy of its previous position carries the previous
    motion id inside that copy, and honouring it would vote the member for a motion
    it has just argued against. A vote is what a member said this round.
    """
    if position.disposition is not Disposition.SUPPORT:
        # A member that abstains votes for no motion, and must not be counted into
        # one by the text it happened to write.
        return position.model_copy(update={"motion_id": ""})
    motion = register.resolve(
        motion_id=position.motion_id if motion_id is None else motion_id,
        # A position with no motion of its own moves its recommendation as one, so
        # every vote has an identity in the register rather than in its prose.
        text=(position.motion or position.recommendation) if text is None else text,
        member=member,
        round_no=round_no,
    )
    if motion is None:
        return position.model_copy(update={"motion_id": ""})
    return position.model_copy(update={"motion_id": motion.id, "motion": motion.text})


def ballot_for(position: Position) -> Ballot:
    """The vote a position casts, separated from the prose explaining it."""
    return Ballot(
        motion_id=position.motion_id,
        recommendation=position.recommendation,
        disposition=position.disposition,
    )
