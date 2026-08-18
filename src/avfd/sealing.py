"""The ballot box for opening positions.

    No committee member may see another member's initial position before committing
    its own.

The prompt says this too, but a prompt is a request. This module makes it a property
of the machine: positions go in one at a time and cannot come out until the box is
closed. Any future refactor that reads the openings early raises `SealBroken` rather
than quietly producing a deliberation in which the second member answered the first.

The seal is also a record. Each opening is digested when it is committed, so a
position that changes later can be read against exactly what it replaced, and the
report can state whether the openings it quotes are the ones that were sealed.
"""
from __future__ import annotations

import hashlib
import json

from avfd.models import Position, SealedPosition
from avfd.storage import utc_now_iso


class SealBroken(RuntimeError):
    """An opening position was read before every member had committed one."""


def digest_of(position: Position) -> str:
    """A stable fingerprint of a position: same content, same digest, any run."""
    payload = json.dumps(position.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class SealedProposals:
    """Opening positions, sealed on arrival and readable only once all are in."""

    def __init__(self) -> None:
        self._sealed: dict[str, SealedPosition] = {}
        self._committed = False

    def __len__(self) -> int:
        return len(self._sealed)

    def __contains__(self, agent: str) -> bool:
        return agent in self._sealed

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def members(self) -> list[str]:
        return list(self._sealed)

    def seal(self, agent: str, position: Position) -> SealedPosition:
        """Commit one member's opening position. Once sealed it cannot be replaced."""
        if self._committed:
            raise SealBroken(f"{agent} cannot submit an opening position after the seal is closed")
        if agent in self._sealed:
            raise SealBroken(f"{agent} has already committed an opening position")
        entry = SealedPosition(
            agent=agent,
            position=position.model_copy(deep=True),
            digest=digest_of(position),
            sealed_at=utc_now_iso(),
        )
        self._sealed[agent] = entry
        return entry

    def commit(self) -> None:
        """Close the box. Only now may anything be read out of it."""
        self._committed = True

    def reveal(self) -> dict[str, Position]:
        """Every opening position, in the order they were sealed.

        Copies are returned, so a member reading the openings cannot edit the record
        of what anyone opened with.
        """
        if not self._committed:
            raise SealBroken(
                "opening positions cannot be revealed before every member has committed one"
            )
        return {name: entry.position.model_copy(deep=True) for name, entry in self._sealed.items()}

    def opening(self, agent: str) -> Position | None:
        """One member's sealed opening, for comparison against a later position."""
        if not self._committed:
            raise SealBroken("opening positions cannot be read before the seal is closed")
        entry = self._sealed.get(agent)
        return entry.position.model_copy(deep=True) if entry else None

    def record(self) -> list[dict]:
        """The persisted form: position, digest, and the moment it was sealed."""
        if not self._committed:
            raise SealBroken("the opening record cannot be written before the seal is closed")
        return [entry.model_dump(mode="json") for entry in self._sealed.values()]

    def intact(self) -> bool:
        """Recompute every digest. False if a sealed opening no longer matches it."""
        return all(digest_of(entry.position) == entry.digest for entry in self._sealed.values())
