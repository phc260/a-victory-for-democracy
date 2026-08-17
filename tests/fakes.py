from avfd.agents.base import Agent
from avfd.models import (
    Assessment,
    Challenge,
    Claim,
    CommitteeRole,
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
        self.contexts = []  # every context this agent was handed, in order

    @property
    def name(self): return self._name
    async def available(self): return True

    async def propose(self, context, problem):
        self.contexts.append(context)
        return Position(recommendation=self.recommendation, claims=[Claim(statement="claim", reasoning="reason", confidence=.8)])

    async def challenge(self, context, problem, positions):
        self.contexts.append(context)
        return []

    async def revise(self, context, problem, own, challenges):
        self.contexts.append(context)
        return Revision(agent=self.name, position=own)

    async def assess(self, context, problem, revisions):
        self.contexts.append(context)
        return Assessment(agent=self.name, ready_to_conclude=self.ready, status=self.status if self.ready else None, rationale="fake assessment")


class UnavailableFake(FakeAgent):
    async def available(self): return False


class NonVotingFake(FakeAgent):
    """Attached to AVFD, but not entitled to a vote."""
    role = CommitteeRole.NON_VOTING_REVIEWER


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
        self.note_contexts = []

    async def draft_note(self, context, problem, report, shared_recommendation):
        self.draft_calls += 1
        self.note_contexts.append(context)
        return NoteDraft(
            objective=f"Carry out: {shared_recommendation}",
            required_changes=["change one", "change two"],
            constraints=["stay advisory"],
            acceptance_criteria=["criterion one"],
            verification=["uv run pytest"],
            unresolved_questions=[],
        )

    async def review_note(self, context, problem, note):
        self.review_calls += 1
        self.note_contexts.append(context)
        self.reviewed_notes.append(note)
        return NoteReview(
            agent=self.name,
            approved=self.approves,
            objections=list(self.objections),
            comment=self.comment,
        )
