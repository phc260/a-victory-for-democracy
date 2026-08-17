from __future__ import annotations
from abc import ABC, abstractmethod
from avfd.models import Assessment, Challenge, Position, Revision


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
