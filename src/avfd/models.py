from __future__ import annotations
from enum import StrEnum
from pydantic import BaseModel, Field, computed_field, field_validator


class TerminalStatus(StrEnum):
    UNANIMOUS_RECOMMENDATION = "UNANIMOUS_RECOMMENDATION"
    MAJORITY_RECOMMENDATION_WITH_DISSENT = "MAJORITY_RECOMMENDATION_WITH_DISSENT"
    SPLIT_RECOMMENDATION = "SPLIT_RECOMMENDATION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    REFERRED_TO_PRIME_MINISTER = "REFERRED_TO_PRIME_MINISTER"


class QuestionType(StrEnum):
    """What kind of question is before the Committee.

    Membership follows from this. A question about architecture, policy, or risk is
    not answered by the same room as a question about which patch fixes a bug.
    """
    GENERAL_DELIBERATION = "GENERAL_DELIBERATION"
    ENGINEERING = "ENGINEERING"
    MIXED = "MIXED"


class Chamber(StrEnum):
    """Which side of a joint committee a member sits on.

    Derived from capability, never declared by the agent: an agent with an execution
    environment sits in the engineering chamber whatever it calls itself.
    """
    GENERAL = "General deliberation"
    ENGINEERING = "Engineering"


class Capability(StrEnum):
    """What an agent can *do*.

    Capabilities are the unit of enfranchisement. An agent is not permanently a
    "deliberator" or an "executor"; it holds capabilities, and each question decides
    which of them are relevant.
    """
    DELIBERATE = "deliberate"
    REPOSITORY_ACCESS = "repository-access"
    CODE_EXECUTION = "code-execution"
    TEST_EXECUTION = "test-execution"
    BENCHMARKING = "benchmarking"
    STATIC_ANALYSIS = "static-analysis"
    PATCH_AUTHORING = "patch-authoring"
    NOTE_DRAFTING = "note-drafting"


# The capabilities that constitute an execution environment: those that can produce
# an artifact a third party could reproduce. Holding them is what makes an agent's
# evidence first-hand on an engineering question — and what makes its harness a
# possible source of bias on a general one.
EXECUTION_CAPABILITIES = frozenset({
    Capability.REPOSITORY_ACCESS,
    Capability.CODE_EXECUTION,
    Capability.TEST_EXECUTION,
    Capability.BENCHMARKING,
    Capability.STATIC_ANALYSIS,
    Capability.PATCH_AUTHORING,
})


class AgentProfile(BaseModel):
    """What one agent brings to the Committee.

    Deliberately says nothing about authority. Capability answers "what evidence can
    this member produce"; it never answers "whose vote counts for more".
    """
    capabilities: list[Capability] = [Capability.DELIBERATE]

    @field_validator("capabilities")
    @classmethod
    def _canonical(cls, value: list[Capability]) -> list[Capability]:
        # Stable order, so two profiles with the same powers persist identically.
        return sorted(set(value), key=lambda c: c.value)

    def has(self, capability: Capability) -> bool:
        return capability in self.capabilities

    @property
    def can_deliberate(self) -> bool:
        return Capability.DELIBERATE in self.capabilities

    @property
    def execution_capabilities(self) -> list[Capability]:
        return [c for c in self.capabilities if c in EXECUTION_CAPABILITIES]

    @property
    def has_execution_environment(self) -> bool:
        """Can this member produce reproducible artifacts about a running system?"""
        return bool(self.execution_capabilities)

    @property
    def chamber(self) -> Chamber:
        return Chamber.ENGINEERING if self.has_execution_environment else Chamber.GENERAL


class Appointment(StrEnum):
    """What an agent has been appointed as for one case.

    Distinct from `Capability`, which says what it *could* do, and from
    `CommitteeRole`, which says which hat it wears for one invocation. An agent may
    be capable of judging a dispute and appointed only to give evidence in it.
    """
    MEMBER = "Committee Member"
    WITNESS = "Witness"
    EXECUTOR = "Executor"


class CommitteeRole(StrEnum):
    """The hat an agent wears for one invocation. Not a permanent classification."""
    VOTING_MEMBER = "Voting Committee Member"
    NON_VOTING_REVIEWER = "Non-voting Reviewer"
    SPECIALIST_ADVISER = "Specialist Adviser"
    NOTE_DRAFTER = "Implementation Note Drafter"
    EVIDENCE_WITNESS = "Evidence Witness"


ADVISORY_ONLY = "Advisory only"


class CommitteeRoster(BaseModel):
    """Who sits on the Committee for *this* question, and who actually turned up.

    Four things are kept apart, because conflating them is how a Committee quietly
    answers a question the wrong room was chosen for:

    - attached: configured and offered to the Committee;
    - voting: enfranchised for this question type *and* appointed to sit;
    - participating: enfranchised and available for this case;
    - unavailable: enfranchised but absent — still a member.

    Witnesses are a fifth thing and deliberately not a member list: an agent the
    Committee may summon for evidence, which gives it no vote and does not count
    towards quorum. An absent witness is not an empty seat.
    """
    voting_members: list[str] = []
    participating_members: list[str] = []
    unavailable_members: list[str] = []
    minimum_quorum: int
    # id -> human label, supplied by the adapters so the protocol names no provider.
    display_names: dict[str, str] = {}

    # --- question-dependent membership (v0.2.0) ---
    # Defaulted so records written before dynamic committees still load unchanged.
    question_type: QuestionType = QuestionType.GENERAL_DELIBERATION
    attached_members: list[str] = []
    # member -> why it was not enfranchised for this question type.
    excluded_members: dict[str, str] = {}
    member_chambers: dict[str, Chamber] = {}
    member_capabilities: dict[str, list[Capability]] = {}
    franchise_note: str = ""
    # True when the preferred committee for this question type could not be formed.
    franchise_fallback: bool = False

    # --- appointment (v0.4.0) ---
    # Non-voting agents this Committee may summon for evidence: available, holding an
    # execution environment, and not seated — whether the question did not enfranchise
    # them or policy did not appoint them. Defaulted, so older records load unchanged.
    witnesses: list[str] = []
    # Members seated against standing policy, by explicit appointment.
    appointed_members: list[str] = []
    # Every agent present and able to author a patch, whether or not it sat and
    # whether or not it testified. Execution is its own appointment: an agent does
    # not have to give evidence to be fit to implement the decision.
    executor_candidates: list[str] = []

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

    @computed_field
    @property
    def sole_member(self) -> bool:
        """One member turned up. Advice was taken; a Committee did not deliberate.

        A legitimate condition, not an error — a question may enfranchise exactly one
        of the attached members, and manufacturing a second to keep the room company
        would be worse. It is recorded so nothing downstream can present one member's
        view as the agreement of a Committee.
        """
        return len(self.participating_members) == 1

    @property
    def _unconflicted_executors(self) -> list[str]:
        """Executor candidates that did not vote on the recommendation."""
        return [c for c in self.executor_candidates if c not in self.participating_members]

    @computed_field
    @property
    def executors(self) -> list[str]:
        """Who is suggested to carry the decision out.

        Committee membership and execution are separate appointments, so the pool is
        every agent that can author a patch — a witness, an agent that did neither,
        or in the last resort a member. A member is not preferred: an agent should
        not implement its own recommendation while somebody else could. Nor is
        Committee service a disqualification, so when no other candidate exists the
        member is still named, with `executor_conflict` set against it.

        Derived, and advisory in the strictest sense: AVFD names an executor and
        never invokes one. No code path here writes to a repository.
        """
        return self._unconflicted_executors or list(self.executor_candidates)

    @computed_field
    @property
    def executor_conflict(self) -> bool:
        """True when everyone fit to implement also voted on what to implement.

        Not an error and not a bar. It is the fact a human needs in order to decide
        whether to approve the nomination anyway.
        """
        return bool(self.executor_candidates) and not self._unconflicted_executors

    def appointment(self, member: str) -> Appointment | None:
        """What this agent is for this case, if anything."""
        if member in self.voting_members:
            return Appointment.MEMBER
        if member in self.witnesses:
            return Appointment.WITNESS
        return None

    @computed_field
    @property
    def chambers_represented(self) -> list[Chamber]:
        """Which chambers actually turned up, in constitutional order."""
        present = {self.member_chambers.get(m) for m in self.participating_members}
        return [c for c in (Chamber.GENERAL, Chamber.ENGINEERING) if c in present]

    @computed_field
    @property
    def joint(self) -> bool:
        """A joint committee: both chambers are represented among those present."""
        return len(self.chambers_represented) == 2

    def chamber_members(self, chamber: Chamber) -> list[str]:
        return [m for m in self.participating_members if self.member_chambers.get(m) is chamber]

    def label(self, member: str) -> str:
        return self.display_names.get(member, member)

    def labels(self, members: list[str]) -> list[str]:
        return [self.label(m) for m in members]


class EvidenceKind(StrEnum):
    """The forms of reproducible artifact a member may put before the Committee."""
    TEST_RESULT = "test-result"
    BENCHMARK = "benchmark"
    DIFF = "diff"
    FAILING_EXAMPLE = "failing-example"
    CORPUS_MEASUREMENT = "corpus-measurement"
    PROFILER_OUTPUT = "profiler-output"
    STATIC_ANALYSIS = "static-analysis"
    REPRODUCTION = "reproduction"
    SOURCE_READING = "source-reading"


class EvidenceStance(StrEnum):
    """Which way an artifact cuts. Recorded, so evidence against one's own position counts."""
    SUPPORTS = "supports"
    UNDERCUTS = "undercuts"
    INCONCLUSIVE = "inconclusive"


class Evidence(BaseModel):
    """One reproducible artifact, attached to what it bears on.

    `id`, `agent`, and `round` are stamped by the engine, never taken from the agent:
    a member may not attribute its own evidence to someone else, or backdate it.

    `bears_on` and `answers` are what make this a record rather than a transcript —
    an artifact arrives fastened to the claim it tests and the disputed question it
    was gathered to answer.
    """
    id: str = ""
    agent: str = ""
    round: int = 0
    kind: EvidenceKind
    finding: str
    stance: EvidenceStance = EvidenceStance.INCONCLUSIVE
    bears_on: list[str] = []
    answers: str = ""
    command: str = ""
    result: str = ""
    location: str = ""


class DisputeStatus(StrEnum):
    """How far a disputed question has got."""
    OPEN = "open"
    EVIDENCE_OFFERED = "evidence-offered"
    RESOLVED = "resolved"
    # Terminal, set by the engine when a case concludes with the question still live.
    UNRESOLVED = "unresolved"


class DisputedQuestion(BaseModel):
    """A proposition the members actually disagree about.

    The point of the deliberation is often not the question that was asked but the
    one underneath it. Those are numbered, tracked, and reported, so the Committee
    can say what it failed to settle as precisely as what it settled.

    `id`, `raised_by`, `round_raised`, and `status` are the engine's to set.
    """
    id: str = ""
    question: str
    raised_by: list[str] = []
    bears_on: list[str] = []
    proposed_tests: list[str] = []
    # False when no artifact could settle it — a question of judgement, not of fact.
    answerable_by_evidence: bool = True
    status: DisputeStatus = DisputeStatus.OPEN
    round_raised: int = 0

    @property
    def settled(self) -> bool:
        return self.status is DisputeStatus.RESOLVED


class ConfidenceShift(StrEnum):
    INCREASED = "increased"
    DECREASED = "decreased"
    UNCHANGED = "unchanged"


class PositionChange(BaseModel):
    """What one member did with its position in one round, and why.

    Everything factual here is computed by the engine from the positions themselves;
    only `reason` and `prompted_by` come from the member. Changing your mind under
    evidence is successful deliberation, and is recorded as such rather than being
    left to be inferred from two transcripts.
    """
    agent: str
    round: int
    changed: bool
    moved_from_opening: bool
    previous_recommendation: str
    revised_recommendation: str
    confidence_before: float
    confidence_after: float
    shift: ConfidenceShift
    reason: str = ""
    prompted_by: list[str] = []
    concessions: list[str] = []


class EvidenceSummary(BaseModel):
    """What the Committee was actually shown, counted rather than characterized."""
    total: int = 0
    reproducible: int = 0
    supporting: int = 0
    undercutting: int = 0
    inconclusive: int = 0
    by_kind: dict[str, int] = {}




class CommitteeContext(BaseModel):
    """The institutional context handed to one agent for one invocation."""
    case_id: str
    identity: str
    # What this agent is for the case, and which hat it wears for this call. A
    # witness invoked for evidence and a member invoked for evidence do the same
    # work; only one of them then votes on what it found.
    appointment: Appointment = Appointment.MEMBER
    role: CommitteeRole = CommitteeRole.VOTING_MEMBER
    authority: str = ADVISORY_ONLY
    roster: CommitteeRoster
    # What this member may do, and what the Committee has been shown so far. Both
    # travel with the context so no adapter has to be handed a new argument to
    # learn either.
    profile: AgentProfile = AgentProfile()
    round: int = 0
    evidence: list[Evidence] = []
    # The propositions the Committee has established it actually disagrees about.
    # Empty during the opening round, by construction: disagreement cannot be named
    # before anyone has committed a position.
    disputed_questions: list[DisputedQuestion] = []

    @property
    def question_type(self) -> QuestionType:
        return self.roster.question_type


class Claim(BaseModel):
    """One proposition a member advances, and what would make it withdraw it.

    `id` is stamped by the engine so evidence can be fastened to a specific claim
    rather than to a member's prose. `falsification` is the load-bearing field: a
    proposition its proponent cannot say how to refute is advocacy, and the record
    keeps track of how many of those the Committee was given.
    """
    id: str = ""
    statement: str
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)
    # Free-text citations into the evidence record.
    evidence: list[str] = []
    # What result would make the proponent withdraw this.
    falsification: list[str] = []

    @property
    def falsifiable(self) -> bool:
        return any(c.strip() for c in self.falsification)


class Position(BaseModel):
    recommendation: str
    claims: list[Claim] = []
    assumptions: list[str] = []
    risks: list[str] = []
    uncertainties: list[str] = []

    @computed_field
    @property
    def confidence(self) -> float:
        """The member's own stated confidence, averaged over its claims.

        Derived rather than asked for, so a position cannot report a confidence its
        own claims do not support.
        """
        if not self.claims:
            return 0.0
        return round(sum(c.confidence for c in self.claims) / len(self.claims), 3)


class SealedPosition(BaseModel):
    """One member's opening position, with the digest taken when it was committed."""
    agent: str
    position: Position
    digest: str
    sealed_at: str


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
    # Why the position moved, and which artifacts moved it. Whether it moved at all
    # is not asked — the engine compares the positions.
    change_reason: str = ""
    prompted_by: list[str] = []


class Assessment(BaseModel):
    agent: str
    status: TerminalStatus | None = None
    ready_to_conclude: bool = False
    rationale: str
    # Disputed questions this member considers settled. A question is marked resolved
    # only when every participating member names it, so one member cannot close a
    # question the others still hold open.
    resolved_questions: list[str] = []


class VoteTally(BaseModel):
    """How the participating members' final recommendations fell.

    Every seated member carries one vote. An execution environment buys relevance,
    not weight. Dissent is recorded, not resolved: a member is never asked to
    abandon its position so the Committee can present a tidier result.
    """
    majority_members: list[str] = []
    dissenting_members: list[str] = []
    majority_recommendation: str | None = None
    dissenting_recommendations: dict[str, str] = {}
    unanimous: bool = False
    decision_rule: str = "strict majority"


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
    question_type: QuestionType = QuestionType.GENERAL_DELIBERATION
    evidence: list[Evidence] = []

    # --- the deliberation record (v0.3.0) ---
    # The positions each member committed before seeing any other, kept verbatim so a
    # later change of mind can be read against the reasoning it replaced.
    opening_positions: dict[str, Position] = {}
    opening_intact: bool = True
    disputed_questions: list[DisputedQuestion] = []
    position_changes: list[PositionChange] = []
    evidence_summary: EvidenceSummary = EvidenceSummary()
    # Claims advanced with no stated way to refute them. Counted, not suppressed.
    unfalsifiable_claims: list[str] = []
    # Mean stated confidence of the members behind the reported recommendation.
    confidence: float = 0.0

    @property
    def unresolved_questions(self) -> list[DisputedQuestion]:
        """What the Committee could not settle. Reported, never quietly dropped."""
        return [q for q in self.disputed_questions if not q.settled]

    @property
    def minds_changed(self) -> list[PositionChange]:
        return [c for c in self.position_changes if c.changed]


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
    question_type: QuestionType = QuestionType.GENERAL_DELIBERATION
    # Who is to carry the note out, and who gave evidence without voting on it.
    # Named, never invoked: AVFD writes to no repository, so an executor is a
    # recommendation to a human about who should do the work. Defaulted, so notes
    # written before appointments existed still load.
    executors: list[str] = []
    witnesses: list[str] = []
    # True when every agent fit to implement also voted on the recommendation. The
    # nomination stands; it wants the Prime Minister's approval before it is acted on.
    executor_conflict: bool = False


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
