from __future__ import annotations
from enum import StrEnum
from pydantic import BaseModel, Field, computed_field


class TerminalStatus(StrEnum):
    UNANIMOUS_RECOMMENDATION = "UNANIMOUS_RECOMMENDATION"
    MAJORITY_RECOMMENDATION_WITH_DISSENT = "MAJORITY_RECOMMENDATION_WITH_DISSENT"
    SPLIT_RECOMMENDATION = "SPLIT_RECOMMENDATION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    REFERRED_TO_PRIME_MINISTER = "REFERRED_TO_PRIME_MINISTER"


class CommitteeRole(StrEnum):
    """What an agent is attached to AVFD *as*. Not every agent votes."""
    VOTING_MEMBER = "Voting Committee Member"
    NON_VOTING_REVIEWER = "Non-voting Reviewer"
    SPECIALIST_ADVISER = "Specialist Adviser"
    NOTE_DRAFTER = "Implementation Note Drafter"


ADVISORY_ONLY = "Advisory only"


class CommitteeRoster(BaseModel):
    """Who sits on the Committee, and who actually turned up for this case.

    Membership, participation, and availability are three different things and are
    deliberately kept apart: a configured voting member may be unavailable for a
    given case without ceasing to be a member.
    """
    voting_members: list[str] = []
    participating_members: list[str] = []
    unavailable_members: list[str] = []
    minimum_quorum: int
    # id -> human label, supplied by the adapters so the protocol names no provider.
    display_names: dict[str, str] = {}

    @property
    def has_quorum(self) -> bool:
        return len(self.participating_members) >= self.minimum_quorum

    # Derived, not stored: persisted for readers, but never able to disagree
    # with the membership lists above.
    @computed_field
    @property
    def attendance(self) -> str:
        return f"{len(self.participating_members)}/{len(self.voting_members)}"

    @computed_field
    @property
    def degraded(self) -> bool:
        """A seat is empty. The Committee still sits, but not at full strength."""
        return bool(self.unavailable_members)

    def label(self, member: str) -> str:
        return self.display_names.get(member, member)

    def labels(self, members: list[str]) -> list[str]:
        return [self.label(m) for m in members]


class CommitteeContext(BaseModel):
    """The institutional context handed to one agent for one invocation."""
    case_id: str
    identity: str
    role: CommitteeRole = CommitteeRole.VOTING_MEMBER
    authority: str = ADVISORY_ONLY
    roster: CommitteeRoster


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


class VoteTally(BaseModel):
    """How the participating members' final recommendations fell.

    Dissent is recorded, not resolved: a member is never asked to abandon its
    position so the Committee can present a tidier result.
    """
    majority_members: list[str] = []
    dissenting_members: list[str] = []
    majority_recommendation: str | None = None
    dissenting_recommendations: dict[str, str] = {}
    unanimous: bool = False


class FinalReport(BaseModel):
    case_id: str
    problem: str
    status: TerminalStatus
    rounds: int
    participating_agents: list[str]
    recommendations: dict[str, str]
    rationale: str
    # Optional so reports written before rosters existed still load unchanged.
    committee: CommitteeRoster | None = None
    tally: VoteTally | None = None
    # Objections the dissenting members left standing, kept with the dissent.
    dissent_objections: list[str] = []


class RatificationOutcome(StrEnum):
    RATIFIED = "RATIFIED"
    REJECTED = "REJECTED"


class NoteProvenance(BaseModel):
    """Where an Implementation Note came from. Set by the engine, never by an agent."""
    case_id: str
    source_status: TerminalStatus
    shared_recommendation: str
    drafted_by: str
    participating_agents: list[str]
    avfd_version: str
    generated_at: str


class NoteDraft(BaseModel):
    """The part of a note an agent is allowed to author."""
    objective: str
    required_changes: list[str] = []
    constraints: list[str] = []
    acceptance_criteria: list[str] = []
    verification: list[str] = []
    unresolved_questions: list[str] = []


class ImplementationNote(NoteDraft):
    provenance: NoteProvenance


class NoteReview(BaseModel):
    agent: str
    approved: bool
    objections: list[str] = []
    comment: str = ""

    @property
    def is_approval(self) -> bool:
        # An objection overrides a stated approval: agreement must be unqualified.
        return self.approved and not self.objections


class ImplementationNoteRecord(BaseModel):
    case_id: str
    outcome: RatificationOutcome
    note: ImplementationNote
    reviews: list[NoteReview] = []
