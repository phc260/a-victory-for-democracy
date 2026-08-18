from __future__ import annotations
from abc import ABC, abstractmethod
from avfd.models import (
    AgentProfile,
    Assessment,
    Capability,
    Challenge,
    Chamber,
    CommitteeContext,
    DisputedQuestion,
    Evidence,
    FinalReport,
    ImplementationNote,
    NoteDraft,
    NoteReview,
    Position,
    Revision,
)

# A member that reasons and nothing else: no repository, no shell, no test runner.
DELIBERATOR = AgentProfile(capabilities=[Capability.DELIBERATE, Capability.NOTE_DRAFTING])

# A member that reasons *and* can settle a question by running something. The
# capabilities are read-only by design: patches are authored as evidence, never
# applied. AVFD has no path that writes to a repository.
CODING_AGENT = AgentProfile(capabilities=[
    Capability.DELIBERATE,
    Capability.NOTE_DRAFTING,
    Capability.REPOSITORY_ACCESS,
    Capability.CODE_EXECUTION,
    Capability.TEST_EXECUTION,
    Capability.BENCHMARKING,
    Capability.STATIC_ANALYSIS,
    Capability.PATCH_AUTHORING,
])


class Agent(ABC):
    """An agent attached to AVFD.

    An agent is not permanently a deliberator or an executor. It declares what it can
    do; which questions it may vote on follows from that and from the question before
    the Committee (see `avfd.franchise`). The same adapter may deliberate on one case
    and give evidence on the next.
    """

    # What this agent can do. Attachment confers no vote by itself, and no capability
    # confers extra weight on the votes it does carry.
    profile: AgentProfile = DELIBERATOR
    # Human label for output; falls back to the identifier used in records.
    display_name: str | None = None

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    def label(self) -> str:
        return self.display_name or self.name

    @property
    def chamber(self) -> Chamber:
        return self.profile.chamber

    @property
    def configured(self) -> bool:
        """Whether this adapter is set up at all.

        Distinct from `available()`: an unconfigured provider is not attached to the
        Committee, so it is never a missing member. A *configured* provider that
        cannot be reached is an empty seat, and is reported as one.
        """
        return True

    def can(self, capability: Capability) -> bool:
        return self.profile.has(capability)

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

    # Framing (v0.3.0). Asked of every seated member once the opening positions are
    # revealed: what do we actually disagree about? Not abstract — naming no dispute
    # is a legitimate answer.
    async def frame(
        self, context: CommitteeContext, problem: str, positions: dict[str, Position]
    ) -> list[DisputedQuestion]:
        return []

    # Evidence (v0.2.0). Asked only of members whose profile claims an execution
    # environment. Not abstract: a member may deliberate without being able to run
    # anything, and saying so is not a failure.
    async def investigate(
        self, context: CommitteeContext, problem: str, positions: dict[str, Position]
    ) -> list[Evidence]:
        return []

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
