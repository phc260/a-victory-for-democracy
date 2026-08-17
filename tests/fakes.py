from avfd.agents.base import Agent
from avfd.models import (
    Assessment,
    Challenge,
    Claim,
    NoteDraft,
    NoteReview,
    Position,
    Revision,
    TerminalStatus,
)


class FakeAgent(Agent):
    def __init__(self, name: str, recommendation: str, status: TerminalStatus = TerminalStatus.UNANIMOUS_RECOMMENDATION, ready: bool = True):
        self._name = name
        self.recommendation = recommendation
        self.status = status
        self.ready = ready

    @property
    def name(self): return self._name
    async def available(self): return True
    async def propose(self, problem):
        return Position(recommendation=self.recommendation, claims=[Claim(statement="claim", reasoning="reason", confidence=.8)])
    async def challenge(self, problem, positions): return []
    async def revise(self, problem, own, challenges): return Revision(agent=self.name, position=own)
    async def assess(self, problem, revisions):
        return Assessment(agent=self.name, ready_to_conclude=self.ready, status=self.status if self.ready else None, rationale="fake assessment")


class UnavailableFake(FakeAgent):
    async def available(self): return False


class NoteFake(FakeAgent):
    """A member that can also draft and ratify implementation notes, and counts its turns."""

    def __init__(self, name, recommendation="X", *, approves=True, objections=(), comment="", **kw):
        super().__init__(name, recommendation, **kw)
        self.approves = approves
        self.objections = list(objections)
        self.comment = comment
        self.draft_calls = 0
        self.review_calls = 0
        self.reviewed_notes = []

    async def draft_note(self, problem, report, shared_recommendation):
        self.draft_calls += 1
        return NoteDraft(
            objective=f"Carry out: {shared_recommendation}",
            required_changes=["change one", "change two"],
            constraints=["stay advisory"],
            acceptance_criteria=["criterion one"],
            verification=["uv run pytest"],
            unresolved_questions=[],
        )

    async def review_note(self, problem, note):
        self.review_calls += 1
        self.reviewed_notes.append(note)
        return NoteReview(
            agent=self.name,
            approved=self.approves,
            objections=list(self.objections),
            comment=self.comment,
        )
