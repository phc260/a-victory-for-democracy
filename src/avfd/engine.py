from __future__ import annotations
import asyncio
from pathlib import Path
from avfd.agents.base import Agent
from avfd.appointment import NO_POLICY, CommitteePolicy
from avfd.claims import (
    committee_confidence,
    index_claims,
    position_change,
    stamp_claims,
    summarize_evidence,
    unfalsifiable,
)
from avfd.disputes import Docket
from avfd.motions import MotionRegister, ballot_for, stamp as stamp_motion
from avfd.franchise import select
from avfd.models import (
    AgentProfile,
    Appointment,
    Ballot,
    Capability,
    CommitteeContext,
    CommitteeRole,
    CommitteeRoster,
    DisputedQuestion,
    Evidence,
    FinalReport,
    MembershipEvent,
    MembershipEventKind,
    Motion,
    Position,
    PositionChange,
    QuestionType,
    TerminalStatus,
    VoteTally,
)
from avfd.sealing import SealedProposals
from avfd.storage import CaseStore, MembershipJournal, make_case_id, utc_now_iso
from avfd.voting import DEFAULT_RULE, DecisionRule, status_for, tally_votes


class QuorumError(RuntimeError):
    """The Committee can no longer sit.

    Carries where the proceeding's record is, when there is one. A sitting that
    collapses mid-deliberation has already written openings, evidence and a
    membership journal; an operator told only that quorum was lost has no way to
    find them.
    """

    def __init__(self, message: str, *, case_id: str = "", case_path: Path | None = None):
        super().__init__(message)
        self.case_id = case_id
        self.case_path = case_path


def describe_failure(error: BaseException, limit: int = 300) -> str:
    """A one-line account of an adapter failure, fit for a terminal and a case file.

    The exception type is kept because it is the part that says *which* way the
    adapter failed — a timeout, a non-zero exit, and a reply that would not parse are
    three different bugs and read identically once the type is dropped. The text is
    flattened and cut because the rest of it is frequently a provider's entire
    response, which buries the diagnosis it is supposed to deliver. The limit is on
    that text alone — the type is never cut.
    """
    detail = " ".join(str(error).split())
    if len(detail) > limit:
        detail = detail[:limit].rstrip() + "…"
    return f"{type(error).__name__}: {detail}" if detail else type(error).__name__


class Committee:
    """The deliberation protocol.

    N members, no assumption about how many. Which of the attached agents are seated
    is decided per case by the question type (see `avfd.franchise`); how their final
    recommendations are counted is decided by the `DecisionRule` in force. Neither
    the count nor the threshold is hardcoded here.

    N includes one. A Committee that can seat only a single member still sits, and
    the record says plainly that it was a room of one — the alternative, seating a
    member the question does not enfranchise to make up the numbers, would answer
    the question in the wrong room to avoid admitting the first fact.

    Capability decides who may serve; `policy` decides who does. An agent the policy
    bars still gives evidence, as a witness, and still never votes.
    """

    def __init__(
        self,
        agents: list[Agent],
        *,
        max_rounds: int = 3,
        # One. A question that enfranchises a single attached member is a legitimate
        # question, and the protocol answers it rather than refusing to sit: what a
        # room of one may conclude is settled in `voting.status_for`, not by a
        # threshold here. Raise it to insist on a larger room.
        min_quorum: int = 1,
        root: Path | None = None,
        decision_rule: DecisionRule | None = None,
        policy: CommitteePolicy | None = None,
    ):
        self.agents = agents
        self.policy = policy or NO_POLICY
        # A policy may hold the Committee to fewer rounds than the caller asked for.
        # It is a ceiling, never a floor: policy can spend less, never more. Whatever
        # comes out of this is absolute — the deliberation loop is bounded by it, and
        # no reply from any member can add a round.
        self.max_rounds = max(1, min(max_rounds, self.policy.limits.max_rounds))
        self.min_quorum = min_quorum
        self.root = root or Path.cwd()
        self.decision_rule = decision_rule or DEFAULT_RULE

    @property
    def profiles(self) -> dict[str, AgentProfile]:
        """What each attached agent can do, in configuration order."""
        return {a.name: a.profile for a in self.agents}

    async def survey(
        self, question_type: QuestionType = QuestionType.GENERAL_DELIBERATION
    ) -> CommitteeRoster:
        """Establish who is enfranchised for this question, who is participating, and who is absent.

        Enfranchisement comes from the question type and the members' capabilities;
        participation comes from availability. Keeping them apart is what lets an
        absent member be reported as an empty seat rather than silently dropped.
        """
        # An adapter that raises while reporting availability is simply absent; a
        # broken member must not stop the others from sitting.
        checks = await asyncio.gather(*(a.available() for a in self.agents), return_exceptions=True)
        available = {a.name for a, ok in zip(self.agents, checks) if ok is True}

        selection = select(
            self.profiles, question_type,
            available=available, quorum=self.min_quorum, policy=self.policy,
        )
        seated = selection.seated
        return CommitteeRoster(
            question_type=question_type,
            attached_members=[a.name for a in self.agents],
            voting_members=seated,
            participating_members=[n for n in seated if n in available],
            unavailable_members=[n for n in seated if n not in available],
            minimum_quorum=self.min_quorum,
            max_rounds=self.max_rounds,
            display_names={a.name: a.label for a in self.agents},
            excluded_members=selection.excluded,
            member_chambers=dict(selection.chambers),
            member_capabilities={a.name: list(a.profile.capabilities) for a in self.agents},
            franchise_note=selection.note,
            franchise_fallback=selection.fallback,
            # An absent witness is not an empty seat, so only those actually here are
            # recorded: nothing is owed to the Committee by an agent with no vote.
            witnesses=[n for n in selection.witnesses if n in available],
            # Only those actually called. Availability costs nothing; attendance does.
            summoned_witnesses=[
                n for n in selection.witnesses
                if n in available and (self.policy.auto_summon or n in self.policy.summoned)
            ],
            appointed_members=list(selection.appointed),
            # Independent of both seat and witness box: an agent that neither sat nor
            # testified may still be the right one to do the work afterwards.
            executor_candidates=[
                a.name for a in self.agents
                if a.name in available and a.profile.has(Capability.PATCH_AUTHORING)
            ],
        )

    def seat(self, roster: CommitteeRoster) -> list[Agent]:
        """The agent objects for the members participating in this case, in roster order."""
        by_name = {a.name: a for a in self.agents}
        return [by_name[name] for name in roster.participating_members if name in by_name]

    def summon(self, roster: CommitteeRoster) -> list[Agent]:
        """The agent objects for the witnesses this Committee may call.

        Kept apart from `seat` throughout: witnesses are never passed to a
        deliberation phase, never counted towards quorum, and never appear in the
        tally. They are asked what is true and nothing else.
        """
        by_name = {a.name: a for a in self.agents}
        return [by_name[name] for name in roster.witnesses if name in by_name]

    async def _run_phase(
        self,
        agents: list[Agent],
        calls,
        roster: CommitteeRoster,
        *,
        phase: str = "",
        round_no: int = 0,
        journal: MembershipJournal | None = None,
    ):
        """Run one phase across the seated members, tolerating individual failures.

        A member whose adapter dies mid-case leaves the deliberation rather than
        ending it. Quorum is re-checked immediately, so losing too many members still
        stops the Committee — it just does so deliberately instead of by traceback.

        Leaving is total. A member that answered an earlier phase and failed this one
        keeps nothing from the earlier answer: it is off the roster, and everything
        counted at the end is counted from the roster.

        The withdrawal is journalled — and so written to disk — *before* quorum is
        re-checked, because the case that most needs the account of why a member left
        is the one where its leaving ends the proceeding. Filing it afterwards would
        file it never.
        """
        results = await asyncio.gather(*calls, return_exceptions=True)
        survivors, outputs, lost = [], [], []
        for agent, result in zip(agents, results):
            if isinstance(result, Exception):
                lost.append((agent, result))
            else:
                survivors.append(agent)
                outputs.append(result)

        if lost:
            for agent, error in lost:
                if agent.name in roster.participating_members:
                    roster.participating_members.remove(agent.name)
                if agent.name not in roster.unavailable_members:
                    roster.unavailable_members.append(agent.name)
                if journal is not None:
                    journal.append(MembershipEvent(
                        member=agent.name,
                        event=MembershipEventKind.WITHDRAWN,
                        round=round_no,
                        phase=phase,
                        reason=describe_failure(error),
                        at=utc_now_iso(),
                    ))
            if not roster.has_quorum:
                # What actually failed, not merely who. "codex failed" tells an
                # operator nothing they can act on; the exception the adapter raised
                # is the whole diagnosis, and it is already in hand here.
                failures = "; ".join(
                    f"{agent.name} failed during {phase or 'deliberation'}: "
                    f"{describe_failure(error, limit=200)}"
                    for agent, error in lost
                )
                raise QuorumError(
                    f"Committee quorum lost during deliberation ({failures}): "
                    f"{len(roster.participating_members)}/{roster.minimum_quorum} remaining",
                    case_id=journal.case_id if journal else "",
                    case_path=journal.path if journal else None,
                )
        return survivors, outputs

    def context_for(
        self,
        agent: Agent,
        case_id: str,
        roster: CommitteeRoster,
        *,
        role: CommitteeRole = CommitteeRole.VOTING_MEMBER,
        appointment: Appointment = Appointment.MEMBER,
        round_no: int = 0,
        evidence: list[Evidence] | None = None,
        disputes: list[DisputedQuestion] | None = None,
        motions: list[Motion] | None = None,
    ) -> CommitteeContext:
        """The authoritative institutional context handed to one member."""
        return CommitteeContext(
            case_id=case_id,
            identity=agent.name,
            appointment=appointment,
            role=role,
            roster=roster,
            profile=agent.profile,
            round=round_no,
            evidence=list(evidence or []),
            disputed_questions=[q.model_copy(deep=True) for q in (disputes or [])],
            motions=[m.model_copy(deep=True) for m in (motions or [])],
        )

    async def _frame_disputes(
        self,
        agents: list[Agent],
        contexts: dict[str, CommitteeContext],
        problem: str,
        positions: dict[str, Position],
        docket: Docket,
        round_no: int,
    ) -> list[DisputedQuestion]:
        """Ask every member what the Committee actually disagrees about.

        Tolerant of failure for the same reason the evidence phase is: naming no
        dispute is a legitimate answer, and a member's actual deliberation is still
        ahead of it. Questions are entered in configuration order so the docket is
        numbered deterministically rather than by whoever answered first.
        """
        results = await asyncio.gather(
            *(a.frame(contexts[a.name], problem, positions) for a in agents),
            return_exceptions=True,
        )
        entered: list[DisputedQuestion] = []
        for agent, result in zip(agents, results):
            if isinstance(result, Exception):
                continue
            entered.extend(docket.add(result or [], member=agent.name, round_no=round_no))
        return entered

    async def _gather_evidence(
        self,
        agents: list[Agent],
        summoned: list[Agent],
        case_id: str,
        roster: CommitteeRoster,
        problem: str,
        positions: dict[str, Position],
        record: list[Evidence],
        docket: Docket,
        round_no: int,
        motions: list[Motion] | None = None,
    ) -> list[Evidence]:
        """Ask everyone holding an execution environment what is actually true.

        Two kinds of agent answer, on identical terms and to identical scrutiny: the
        seated members that can run something, and the witnesses the Committee has
        summoned but not seated. The evidence is stamped and weighed the same way
        either way. What differs is afterwards — a witness does not vote on what its
        own artifacts established, which is the whole reason it can be asked about an
        implementation it wrote.

        Unlike a deliberation phase, a failure here does not cost a seat. A member
        whose investigation errors has produced no evidence, which is a normal
        outcome — not grounds to remove it from the Committee it was elected to. A
        witness that fails simply gave no evidence; it had nothing to lose.

        Identity, attribution, and round are stamped here, never taken from the reply.
        An artifact may only be fastened to a claim or a question that exists.
        """
        investigating = [
            (a, Appointment.MEMBER) for a in agents if a.profile.has_execution_environment
        ] + [
            (a, Appointment.WITNESS)
            for a in summoned
            if a.profile.has_execution_environment and a.name in roster.summoned_witnesses
        ]
        if not investigating:
            return []
        witnesses = [a for a, _ in investigating]
        known_claims = set(index_claims(positions))
        known_questions = set(docket.ids)
        results = await asyncio.gather(
            *(
                a.investigate(
                    self.context_for(
                        a, case_id, roster,
                        role=CommitteeRole.EVIDENCE_WITNESS, appointment=appointment,
                        round_no=round_no,
                        evidence=record, disputes=docket.questions, motions=motions,
                    ),
                    problem,
                    positions,
                )
                for a, appointment in investigating
            ),
            return_exceptions=True,
        )
        gathered: list[Evidence] = []
        for agent, result in zip(witnesses, results):
            if isinstance(result, Exception):
                continue
            for item in result or []:
                gathered.append(item.model_copy(update={
                    "id": f"E{len(record) + len(gathered) + 1}",
                    "agent": agent.name,
                    "round": round_no,
                    # An artifact cannot be attached to a claim or question that was
                    # never made: a dangling reference reads as corroboration of
                    # something nobody said.
                    "bears_on": [c for c in item.bears_on if c in known_claims],
                    "answers": item.answers if item.answers in known_questions else "",
                }))
        return gathered

    def _summon_witnesses(
        self,
        assessments: list,
        roster: CommitteeRoster,
        available: list[Agent],
        journal: MembershipJournal,
        round_no: int,
        *,
        called: int,
    ) -> int:
        """Call the witnesses the Committee asked for. Returns how many were newly called.

        Three gates, all of them cheap to check and none of them a model's decision:
        the witness must already be available to this case, it must not already have
        been called, and the policy's ceiling on witness calls must not be reached.
        Anything else a member names is dropped, since a summons is an instruction to
        spend somebody's context and a member should not be able to spend it by
        inventing a name.
        """
        attending = {a.name for a in available}
        ceiling = self.policy.limits.max_witness_calls
        newly = 0
        for assessment in assessments:
            for name in getattr(assessment, "summon", []) or []:
                if name not in attending or name in roster.summoned_witnesses:
                    continue
                if ceiling is not None and called + newly >= ceiling:
                    continue
                roster.summoned_witnesses.append(name)
                newly += 1
                journal.append(MembershipEvent(
                    member=name,
                    event=MembershipEventKind.SUMMONED,
                    round=round_no,
                    phase="assessment",
                    reason=f"summoned by {assessment.agent}",
                    at=utc_now_iso(),
                ))
        return newly

    async def consider(
        self,
        problem: str,
        *,
        roster: CommitteeRoster | None = None,
        question_type: QuestionType | None = None,
    ) -> FinalReport:
        # A caller that has already surveyed (the CLI, to show the roster before
        # composing) passes it in rather than probing every member twice. The roster
        # carries the question type it was formed for, so the two cannot drift apart.
        if roster is None:
            roster = await self.survey(question_type or QuestionType.GENERAL_DELIBERATION)
        if not roster.has_quorum:
            raise QuorumError(
                f"Committee quorum not met: {len(roster.participating_members)}/{roster.minimum_quorum} available"
            )
        agents = self.seat(roster)
        # Available to be summoned. The Committee may put its docket to the Civil
        # Service; the Civil Service does not thereby acquire a seat at the table —
        # nor is it required to attend every meeting. Nothing here is invoked until
        # it appears in `roster.summoned_witnesses`.
        summoned = self.summon(roster)

        # The Committee as it was formed. Kept beside the roster the case ends with,
        # which the engine edits as members withdraw.
        initial_roster = roster.model_copy(deep=True)
        witness_calls = 0

        case_id = make_case_id()
        store = CaseStore(self.root, case_id, new=True)
        # The Committee as convened. Historical, and never rewritten: what the roster
        # became is `membership.json`'s to say, and what it ended as is the report's.
        store.write("case.json", {
            "case_id": case_id,
            "problem": problem,
            "question_type": str(roster.question_type),
            "agents": [a.name for a in agents],
            "witnesses": [a.name for a in summoned],
            "summoned_witnesses": list(roster.summoned_witnesses),
            "committee": roster.model_dump(mode="json"),
            "max_rounds": self.max_rounds,
            "decision_rule": self.decision_rule.name,
            "policy": self.policy.summary(),
        })

        # Opened here, before a single member is asked anything, so that every change
        # in who is in the room reaches the disk as it happens rather than at the end
        # — an end a collapsed proceeding never reaches.
        journal = MembershipJournal(store, roster, case_id=case_id)
        journal.extend([
            MembershipEvent(
                member=name, event=MembershipEventKind.SEATED, phase="convening", at=utc_now_iso(),
            )
            for name in roster.participating_members
        ] + [
            MembershipEvent(
                member=name, event=MembershipEventKind.SUMMONED, phase="convening",
                reason="summoned before the proceeding opened", at=utc_now_iso(),
            )
            for name in roster.summoned_witnesses
        ])

        record: list[Evidence] = []
        docket = Docket()
        register = MotionRegister()

        def contexts_for(round_no: int) -> dict[str, CommitteeContext]:
            # Rebuilt at each stage so evidence and disputed questions raised in one
            # round are in front of every member in the next. Keyed on the
            # enfranchised members rather than those still present, so a member lost
            # mid-case can still be looked up.
            return {
                a.name: self.context_for(
                    a, case_id, roster, round_no=round_no,
                    evidence=record, disputes=docket.questions, motions=register.motions,
                )
                for a in self.agents
                if a.name in roster.voting_members
            }

        # --- opening positions, under seal -----------------------------------
        # Every member answers the problem alone. The contexts handed out here carry
        # no positions, no evidence, and no docket, and `propose` takes no positions
        # argument, so there is nothing to converge on: the invariant is a property of
        # the call, not a request in the prompt. What comes back goes into a sealed
        # box that refuses to be read until every member has posted.
        contexts = contexts_for(0)
        opening = SealedProposals(expected=[a.name for a in agents])
        agents, proposals = await self._run_phase(
            agents, [a.propose(contexts[a.name], problem) for a in agents], roster,
            phase="opening", round_no=0, journal=journal,
        )
        for agent, position in zip(agents, proposals):
            # The motion each member moves is entered here, in roster order, so two
            # members who moved the same thing are one bloc from the first round.
            stamped = stamp_motion(
                register, stamp_claims(agent.name, 0, position), member=agent.name, round_no=0
            )
            opening.seal(agent.name, stamped)
        opening.commit(present=[a.name for a in agents])
        store.write("opening-positions.json", opening.record())
        positions = opening.reveal()

        last_revisions = None
        last_assessments = None
        previous = {name: position for name, position in positions.items()}
        changes: list[PositionChange] = []

        for round_no in range(1, self.max_rounds + 1):
            round_dir = f"round-{round_no:02d}"
            store.write(f"{round_dir}/proposals.json", positions)

            # --- 1. what do we actually disagree about? ----------------------
            contexts = contexts_for(round_no)
            await self._frame_disputes(agents, contexts, problem, positions, docket, round_no)
            store.write(f"{round_dir}/disputes.json", docket.snapshot())

            # --- 2. what would answer it? ------------------------------------
            new_evidence = await self._gather_evidence(
                agents, summoned, case_id, roster, problem, positions, record, docket, round_no
            )
            record.extend(new_evidence)
            docket.note_evidence(new_evidence)
            store.write(f"{round_dir}/evidence.json", [e.model_dump(mode="json") for e in new_evidence])

            # --- 3. argue it -------------------------------------------------
            contexts = contexts_for(round_no)
            agents, challenge_sets = await self._run_phase(
                agents, [a.challenge(contexts[a.name], problem, positions) for a in agents], roster,
                phase="challenge", round_no=round_no, journal=journal,
            )
            challenges = [c for group in challenge_sets for c in group]
            store.write(f"{round_dir}/challenges.json", [c.model_dump(mode="json") for c in challenges])

            agents, revisions_list = await self._run_phase(
                agents,
                [
                    a.revise(contexts[a.name], problem, positions[a.name],
                             [c for c in challenges if c.target_agent == a.name])
                    for a in agents
                ],
                roster,
                phase="revision", round_no=round_no, journal=journal,
            )
            revisions = {
                r.agent: r.model_copy(update={"position": stamp_motion(
                    register,
                    stamp_claims(r.agent, round_no, r.position),
                    member=r.agent,
                    round_no=round_no,
                    # This round's ballot, from this round's reply.
                    motion_id=r.motion_id,
                    text=r.motion or r.position.recommendation,
                )})
                for r in revisions_list
            }
            store.write(f"{round_dir}/motions.json", register.snapshot())
            store.write(f"{round_dir}/revisions.json", revisions)

            # Whether a member moved is read off the positions, not reported by it.
            round_changes = [
                position_change(
                    revision, previous[name], opening.opening(name), round_no=round_no
                )
                for name, revision in revisions.items()
                if name in previous
            ]
            changes.extend(round_changes)
            store.write(
                f"{round_dir}/position-changes.json",
                [c.model_dump(mode="json") for c in round_changes],
            )

            # --- 4. is it settled? -------------------------------------------
            agents, assessments_list = await self._run_phase(
                agents, [a.assess(contexts[a.name], problem, revisions) for a in agents], roster,
                phase="assessment", round_no=round_no, journal=journal,
            )
            assessments = {a.agent: a for a in assessments_list}
            store.write(f"{round_dir}/assessments.json", assessments)

            # The Committee may call a witness it has not yet called. Only a witness
            # already available to this case, only once, and only within whatever
            # ceiling the policy set on witness calls.
            witness_calls += self._summon_witnesses(
                assessments_list, roster, summoned, journal, round_no, called=witness_calls
            )

            # A question closes only when every participating member says it has.
            docket.resolve(
                {a.agent: a.resolved_questions for a in assessments_list},
                [a.name for a in agents],
            )

            last_revisions, last_assessments = revisions, assessments
            ready = all(a.ready_to_conclude for a in assessments_list)
            statuses = {a.status for a in assessments_list if a.status is not None}
            if ready and len(statuses) == 1:
                declared = next(iter(statuses))
                return self._finish(
                    store, case_id, problem, agents, round_no, declared,
                    revisions, assessments, roster, record, opening, docket, changes,
                    events=journal, initial_roster=initial_roster, register=register,
                )

            positions = {name: rev.position for name, rev in revisions.items()}
            previous = {name: rev.position for name, rev in revisions.items()}

        # The ceiling. The loop cannot run again — no reply, however insistent that
        # further deliberation is required, adds a round — so the proceeding is
        # finished here on what the Committee actually holds. `_outcome` decides the
        # disposition from the votes: a motion that carries is reported with its
        # surviving dissent; anything short of that goes to the Prime Minister.
        return self._finish(
            store, case_id, problem, agents, self.max_rounds,
            TerminalStatus.REFERRED_TO_PRIME_MINISTER, last_revisions, last_assessments,
            roster, record, opening, docket, changes,
            events=journal, initial_roster=initial_roster, register=register,
            at_limit=True,
        )

    @staticmethod
    def _outcome(declared: TerminalStatus, tally: VoteTally, *, at_limit: bool = False) -> TerminalStatus:
        """Classify the result.

        Whether the evidence sufficed, or the matter must go to the Prime Minister, is
        the members' judgement to declare. How the votes fell is arithmetic, and is
        counted rather than asked for — so a dissent cannot be reported away.

        At the round ceiling nobody declared anything, so the disposition is read off
        the votes alone and is deterministic: a motion that carries under the rule in
        force is reported with whatever dissent survived it, and anything short of
        that — a split, an abstaining room, a Committee of one — goes upward.
        """
        if at_limit:
            carried = bool(tally.majority_members) and tally.majority_recommendation is not None
            return status_for(tally) if carried else TerminalStatus.REFERRED_TO_PRIME_MINISTER
        if declared in (TerminalStatus.INSUFFICIENT_EVIDENCE, TerminalStatus.REFERRED_TO_PRIME_MINISTER):
            return declared
        return status_for(tally)

    def _finish(self, store, case_id, problem, agents, rounds, declared, revisions, assessments,
                roster, evidence, opening, docket, changes, *, events=None, initial_roster=None,
                register=None, at_limit=False):
        # Only members still on the Committee are counted. A member that answered an
        # earlier phase and then failed has withdrawn, and a withdrawn member's last
        # answer is not a vote: leaving it in `revisions` would let it carry a motion,
        # swell a majority, or file a dissent from outside the room. Everything below
        # is derived from this filtered set, so the invariant
        # `set(recommendations) == set(participating_members)` holds by construction.
        seated = [a.name for a in agents]
        revisions = {name: rev for name, rev in (revisions or {}).items() if name in seated}
        assessments = {name: a for name, a in (assessments or {}).items() if name in seated}
        if set(revisions) != set(seated):
            # Reachable only if a member left the roster without leaving `agents`, or
            # the reverse. Both would silently corrupt the count, so stop instead.
            raise QuorumError(
                "Committee record is inconsistent: "
                f"{sorted(set(seated) ^ set(revisions))} counted but not participating"
            )

        recommendations = {name: rev.position.recommendation for name, rev in revisions.items()}
        rationale = "; ".join(f"{name}: {a.rationale}" for name, a in assessments.items())
        # Votes are cast on motions; the prose travels with the ballot rather than
        # defining it.
        tally = tally_votes(
            {name: ballot_for(rev.position) for name, rev in revisions.items()},
            rule=self.decision_rule,
        )
        # Keep the dissenters' unresolved objections with the dissent itself.
        objections = [
            objection
            for member in tally.dissenting_members
            for objection in revisions[member].unresolved_objections
        ] if revisions else []

        # Whatever the Committee did not settle is named, not dropped.
        docket.close()
        final_positions = {name: rev.position for name, rev in revisions.items()}
        behind = tally.majority_members or list(final_positions)

        report = FinalReport(
            case_id=case_id,
            problem=problem,
            status=self._outcome(declared, tally, at_limit=at_limit),
            rounds=rounds,
            participating_agents=list(revisions),
            recommendations=recommendations,
            rationale=rationale,
            committee=roster,
            initial_committee=initial_roster,
            membership_events=list(events or []),
            motions=list(register.motions) if register else [],
            terminated_at_limit=at_limit,
            tally=tally,
            dissent_objections=objections,
            question_type=roster.question_type,
            evidence=list(evidence),
            opening_positions=opening.reveal(),
            opening_intact=opening.intact(store.path / "opening-positions.json"),
            disputed_questions=list(docket.questions),
            position_changes=list(changes),
            evidence_summary=summarize_evidence(evidence),
            unfalsifiable_claims=unfalsifiable(final_positions),
            confidence=committee_confidence(final_positions, behind),
        )
        store.write("report.json", report)
        return report
