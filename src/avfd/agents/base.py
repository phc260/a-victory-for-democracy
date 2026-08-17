from __future__ import annotations
from abc import ABC, abstractmethod
from avfd.models import (
    Assessment,
    Challenge,
    CommitteeContext,
    CommitteeRole,
    FinalReport,
    ImplementationNote,
    NoteDraft,
    NoteReview,
    Position,
    Revision,
)


class Agent(ABC):
    # Attachment to AVFD does not by itself confer a vote. Adapters that advise
    # without voting override this, and the Committee seats only voting members.
    role: CommitteeRole = CommitteeRole.VOTING_MEMBER
    # Human label for output; falls back to the identifier used in records.
    display_name: str | None = None

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    def label(self) -> str:
        return self.display_name or self.name

    @abstractmethod
    async def available(self) -> bool: ...

    @abstractmethod
    async def propose(self, context: CommitteeContext, problem: str) -> Position: ...

    @abstractmethod
    async def challenge(
        self, context: CommitteeContext, problem: str, positions: dict[str, Position]
    ) -> list[Challenge]: ...

    @abstractmethod
    async def revise(
        self, context: CommitteeContext, problem: str, own: Position, challenges: list[Challenge]
    ) -> Revision: ...

    @abstractmethod
    async def assess(
        self, context: CommitteeContext, problem: str, revisions: dict[str, Revision]
    ) -> Assessment: ...

    # Implementation Notes (v0.1.1). Not abstract: an agent may sit on the Committee
    # without being able to draft or ratify notes.
    async def draft_note(
        self, context: CommitteeContext, problem: str, report: FinalReport, shared_recommendation: str
    ) -> NoteDraft:
        raise NotImplementedError(f"{self.name} cannot draft implementation notes")

    async def review_note(
        self, context: CommitteeContext, problem: str, note: ImplementationNote
    ) -> NoteReview:
        raise NotImplementedError(f"{self.name} cannot review implementation notes")
