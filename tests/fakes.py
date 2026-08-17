from avfd.agents.base import Agent
from avfd.models import Assessment, Challenge, Claim, Position, Revision, TerminalStatus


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
