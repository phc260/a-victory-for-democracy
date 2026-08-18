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
from avfd.franchise import select
from avfd.models import (
    AgentProfile,
    Appointment,
    Capability,
    CommitteeContext,
    CommitteeRole,
    CommitteeRoster,
    DisputedQuestion,
    Evidence,
    FinalReport,
    Position,
    PositionChange,
    QuestionType,
    TerminalStatus,
    VoteTally,
)
from avfd.sealing import SealedProposals
from avfd.storage import CaseStore, make_case_id
from avfd.voting import DEFAULT_RULE, DecisionRule, status_for, tally_votes


class QuorumError(RuntimeError):
    pass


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
        # It is a ceiling, never a floor: policy can spend less, never more.
        self.max_rounds = min(max_rounds, self.policy.max_rounds or max_rounds)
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
            display_names={a.name: a.label for a in self.agents},
            excluded_members=selection.excluded,
            member_chambers=dict(selection.chambers),
            member_capabilities={a.name: list(a.profile.capabilities) for a in self.agents},
            franchise_note=selection.note,
            franchise_fallback=selection.fallback,
            # An absent witness is not an empty seat, so only those actually here are
            # recorded: nothing is owed to the Committee by an agent with no vote.
            witnesses=[n for n in selection.witnesses if n in available],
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

    async def _run_phase(self, agents: list[Agent], calls, roster: CommitteeRoster):
        """Run one phase across the seated members, tolerating individual failures.

        A member whose adapter dies mid-case leaves the deliberation rather than
        ending it. Quorum is re-checked immediately, so losing too many members still
        stops the Committee — it just does so deliberately instead of by traceback.
        """
        results = await asyncio.gather(*calls, return_exceptions=True)
        survivors, outputs, lost = [], [], []
        for agent, result in zip(agents, results):
            if isinstance(result, Exception):
                lost.append(agent)
            else:
                survivors.append(agent)
                outputs.append(result)

        if lost:
            for agent in lost:
                if agent.name in roster.participating_members:
                    roster.participating_members.remove(agent.name)
                if agent.name not in roster.unavailable_members:
                    roster.unavailable_members.append(agent.name)
            if not roster.has_quorum:
                names = ", ".join(a.name for a in lost)
                raise QuorumError(
                    f"Committee quorum lost during deliberation ({names} failed): "
                    f"{len(roster.participating_members)}/{roster.minimum_quorum} remaining"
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
        ] + [(a, Appointment.WITNESS) for a in summoned if a.profile.has_execution_environment]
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
                        evidence=record, disputes=docket.questions,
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
        # Summoned, not seated. The Committee may put its docket to the Civil
        # Service; the Civil Service does not thereby acquire a seat at the table.
        summoned = self.summon(roster)

        case_id = make_case_id()
        store = CaseStore(self.root, case_id)
        store.write("case.json", {
            "case_id": case_id,
            "problem": problem,
            "question_type": str(roster.question_type),
            "agents": [a.name for a in agents],
            "witnesses": [a.name for a in summoned],
            "committee": roster.model_dump(mode="json"),
            "max_rounds": self.max_rounds,
            "decision_rule": self.decision_rule.name,
            "policy": self.policy.summary(),
        })

        record: list[Evidence] = []
        docket = Docket()

        def contexts_for(round_no: int) -> dict[str, CommitteeContext]:
            # Rebuilt at each stage so evidence and disputed questions raised in one
            # round are in front of every member in the next. Keyed on the
            # enfranchised members rather than those still present, so a member lost
            # mid-case can still be looked up.
            return {
                a.name: self.context_for(
                    a, case_id, roster, round_no=round_no,
                    evidence=record, disputes=docket.questions,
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
        agents, proposals = await self._run_phase(
            agents, [a.propose(contexts[a.name], problem) for a in agents], roster
        )
        opening = SealedProposals()
        for agent, position in zip(agents, proposals):
            opening.seal(agent.name, stamp_claims(agent.name, 0, position))
        opening.commit()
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
                agents, [a.challenge(contexts[a.name], problem, positions) for a in agents], roster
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
            )
            revisions = {
                r.agent: r.model_copy(update={"position": stamp_claims(r.agent, round_no, r.position)})
                for r in revisions_list
            }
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
                agents, [a.assess(contexts[a.name], problem, revisions) for a in agents], roster
            )
            assessments = {a.agent: a for a in assessments_list}
            store.write(f"{round_dir}/assessments.json", assessments)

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
                )

            positions = {name: rev.position for name, rev in revisions.items()}
            previous = {name: rev.position for name, rev in revisions.items()}

        # No procedural conclusion after the hard limit: the matter goes upward.
        return self._finish(
            store, case_id, problem, agents, self.max_rounds,
            TerminalStatus.REFERRED_TO_PRIME_MINISTER, last_revisions, last_assessments,
            roster, record, opening, docket, changes,
        )

    @staticmethod
    def _outcome(declared: TerminalStatus, tally: VoteTally) -> TerminalStatus:
        """Classify the result.

        Whether the evidence sufficed, or the matter must go to the Prime Minister, is
        the members' judgement to declare. How the votes fell is arithmetic, and is
        counted rather than asked for — so a dissent cannot be reported away.
        """
        if declared in (TerminalStatus.INSUFFICIENT_EVIDENCE, TerminalStatus.REFERRED_TO_PRIME_MINISTER):
            return declared
        return status_for(tally)

    def _finish(self, store, case_id, problem, agents, rounds, declared, revisions, assessments,
                roster, evidence, opening, docket, changes):
        recommendations = {name: rev.position.recommendation for name, rev in revisions.items()}
        rationale = "; ".join(f"{name}: {a.rationale}" for name, a in assessments.items())
        tally = tally_votes(recommendations, rule=self.decision_rule)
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
            status=self._outcome(declared, tally),
            rounds=rounds,
            participating_agents=[a.name for a in agents],
            recommendations=recommendations,
            rationale=rationale,
            committee=roster,
            tally=tally,
            dissent_objections=objections,
            question_type=roster.question_type,
            evidence=list(evidence),
            opening_positions=opening.reveal(),
            opening_intact=opening.intact(),
            disputed_questions=list(docket.questions),
            position_changes=list(changes),
            evidence_summary=summarize_evidence(evidence),
            unfalsifiable_claims=unfalsifiable(final_positions),
            confidence=committee_confidence(final_positions, behind),
        )
        store.write("report.json", report)
        return report
