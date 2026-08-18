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
from pathlib import Path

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

    def __init__(self, expected: list[str] | None = None) -> None:
        self._sealed: dict[str, SealedPosition] = {}
        self._committed = False
        # Who the box was opened for. Knowing this is what lets `commit` tell a
        # Committee that all posted from one that lost a member on the way: without
        # it, a box holding two of three openings closes as happily as a full one.
        self._expected: list[str] = list(expected or [])
        self.absent: list[str] = []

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

    @property
    def expected(self) -> list[str]:
        return list(self._expected)

    def commit(self, present: list[str] | None = None) -> None:
        """Close the box. Only now may anything be read out of it.

        Every member still taking part must have posted. A member that failed during
        the opening phase has withdrawn and is not required to have posted — the
        caller says who is still there — but a member that is present and silent is a
        missing ballot, and closing the box over one would produce a deliberation
        whose opening record is quietly short of the room it claims to describe.
        """
        required = self._expected if present is None else list(present)
        missing = [name for name in required if name not in self._sealed]
        if missing:
            raise SealBroken(
                f"opening positions are missing for: {', '.join(sorted(missing))}"
            )
        self.absent = [name for name in self._expected if name not in self._sealed]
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

    def intact(self, persisted: Path | None = None) -> bool:
        """Recompute every digest. False if a sealed opening no longer matches it.

        With a path, the file on disk is checked too, and against the same rule: an
        integrity check that only reads memory attests to the copy nobody will audit.
        A persisted record that has lost an entry, gained one, or had a position
        edited under its digest fails here.
        """
        if not all(digest_of(entry.position) == entry.digest for entry in self._sealed.values()):
            return False
        if persisted is None:
            return True
        try:
            entries = json.loads(Path(persisted).read_text(encoding="utf-8"))
            stored = [SealedPosition.model_validate(e) for e in entries]
        except (OSError, ValueError):
            return False
        if {e.agent for e in stored} != set(self._sealed):
            return False
        return all(
            digest_of(entry.position) == entry.digest == self._sealed[entry.agent].digest
            for entry in stored
        )
