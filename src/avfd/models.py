from __future__ import annotations
from enum import StrEnum
from pydantic import BaseModel, Field


class TerminalStatus(StrEnum):
    UNANIMOUS_RECOMMENDATION = "UNANIMOUS_RECOMMENDATION"
    SPLIT_RECOMMENDATION = "SPLIT_RECOMMENDATION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    REFERRED_TO_PRIME_MINISTER = "REFERRED_TO_PRIME_MINISTER"


class Claim(BaseModel):
    statement: str
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)


class Position(BaseModel):
    recommendation: str
    claims: list[Claim] = []
    assumptions: list[str] = []
    risks: list[str] = []
    uncertainties: list[str] = []


class Challenge(BaseModel):
    challenger: str
    target_agent: str
    target_claim: str
    objection: str
    severity: str = "material"
    evidence: list[str] = []


class Revision(BaseModel):
    agent: str
    position: Position
    concessions: list[str] = []
    unresolved_objections: list[str] = []


class Assessment(BaseModel):
    agent: str
    status: TerminalStatus | None = None
    ready_to_conclude: bool = False
    rationale: str


class FinalReport(BaseModel):
    case_id: str
    problem: str
    status: TerminalStatus
    rounds: int
    participating_agents: list[str]
    recommendations: dict[str, str]
    rationale: str
