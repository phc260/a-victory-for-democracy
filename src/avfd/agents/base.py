from __future__ import annotations
from abc import ABC, abstractmethod
from avfd.models import (
    Assessment,
    Challenge,
    FinalReport,
    ImplementationNote,
    NoteDraft,
    NoteReview,
    Position,
    Revision,
)


class Agent(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def available(self) -> bool: ...

    @abstractmethod
    async def propose(self, problem: str) -> Position: ...

    @abstractmethod
    async def challenge(self, problem: str, positions: dict[str, Position]) -> list[Challenge]: ...

    @abstractmethod
    async def revise(self, problem: str, own: Position, challenges: list[Challenge]) -> Revision: ...

    @abstractmethod
    async def assess(self, problem: str, revisions: dict[str, Revision]) -> Assessment: ...

    # Implementation Notes (v0.1.1). Not abstract: an agent may sit on the Committee
    # without being able to draft or ratify notes.
    async def draft_note(self, problem: str, report: FinalReport, shared_recommendation: str) -> NoteDraft:
        raise NotImplementedError(f"{self.name} cannot draft implementation notes")

    async def review_note(self, problem: str, note: ImplementationNote) -> NoteReview:
        raise NotImplementedError(f"{self.name} cannot review implementation notes")
