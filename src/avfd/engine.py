from __future__ import annotations
import asyncio
from pathlib import Path
from avfd.agents.base import Agent
from avfd.models import (
    CommitteeContext,
    CommitteeRole,
    CommitteeRoster,
    FinalReport,
    TerminalStatus,
    VoteTally,
)
from avfd.storage import CaseStore, make_case_id
from avfd.voting import status_for, tally_votes


class QuorumError(RuntimeError):
    pass


class Committee:
    def __init__(self, agents: list[Agent], *, max_rounds: int = 3, min_quorum: int = 2, root: Path | None = None):
        self.agents = agents
        self.max_rounds = max_rounds
        self.min_quorum = min_quorum
        self.root = root or Path.cwd()

    @property
    def voting_members(self) -> list[Agent]:
        """Configured members entitled to a vote. Attachment alone does not confer one."""
        return [a for a in self.agents if a.role is CommitteeRole.VOTING_MEMBER]

    async def survey(self) -> CommitteeRoster:
        """Establish who is a member, who is participating, and who is unavailable."""
        members = self.voting_members
        # An adapter that raises while reporting availability is simply absent; a
        # broken third member must not stop the other two from sitting.
        checks = await asyncio.gather(*(a.available() for a in members), return_exceptions=True)
        present = [ok is True for ok in checks]
        return CommitteeRoster(
            voting_members=[a.name for a in members],
            participating_members=[a.name for a, ok in zip(members, present) if ok],
            unavailable_members=[a.name for a, ok in zip(members, present) if not ok],
            minimum_quorum=self.min_quorum,
            display_names={a.name: a.label for a in members},
        )

    def seat(self, roster: CommitteeRoster) -> list[Agent]:
        """The agent objects for the members participating in this case, in roster order."""
        by_name = {a.name: a for a in self.voting_members}
        return [by_name[name] for name in roster.participating_members if name in by_name]

    async def _run_phase(self, agents: list[Agent], calls, roster: CommitteeRoster):
        """Run one phase across the seated members, tolerating individual failures.

        A member whose CLI dies mid-case leaves the deliberation rather than ending it.
        Quorum is re-checked immediately, so losing too many members still stops the
        Committee — it just does so deliberately instead of by traceback.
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

    def context_for(self, agent: Agent, case_id: str, roster: CommitteeRoster) -> CommitteeContext:
        """The authoritative institutional context handed to one member."""
        return CommitteeContext(case_id=case_id, identity=agent.name, role=agent.role, roster=roster)

    async def consider(self, problem: str, *, roster: CommitteeRoster | None = None) -> FinalReport:
        # A caller that has already surveyed (the CLI, to show the roster before
        # composing) passes it in rather than probing every member twice.
        roster = roster or await self.survey()
        if not roster.has_quorum:
            raise QuorumError(
                f"Committee quorum not met: {len(roster.participating_members)}/{roster.minimum_quorum} available"
            )
        agents = self.seat(roster)

        case_id = make_case_id()
        store = CaseStore(self.root, case_id)
        store.write("case.json", {
            "case_id": case_id,
            "problem": problem,
            "agents": [a.name for a in agents],
            "committee": roster.model_dump(mode="json"),
            "max_rounds": self.max_rounds,
        })

        contexts = {a.name: self.context_for(a, case_id, roster) for a in agents}

        agents, proposals = await self._run_phase(
            agents, [a.propose(contexts[a.name], problem) for a in agents], roster
        )
        positions = dict(zip([a.name for a in agents], proposals))

        last_revisions = None
        last_assessments = None
        for round_no in range(1, self.max_rounds + 1):
            round_dir = f"round-{round_no:02d}"
            store.write(f"{round_dir}/proposals.json", positions)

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
            revisions = {r.agent: r for r in revisions_list}
            store.write(f"{round_dir}/revisions.json", revisions)

            agents, assessments_list = await self._run_phase(
                agents, [a.assess(contexts[a.name], problem, revisions) for a in agents], roster
            )
            assessments = {a.agent: a for a in assessments_list}
            store.write(f"{round_dir}/assessments.json", assessments)

            last_revisions, last_assessments = revisions, assessments
            ready = all(a.ready_to_conclude for a in assessments_list)
            statuses = {a.status for a in assessments_list if a.status is not None}
            if ready and len(statuses) == 1:
                declared = next(iter(statuses))
                return self._finish(store, case_id, problem, agents, round_no, declared, revisions, assessments, roster)

            positions = {name: rev.position for name, rev in revisions.items()}

        # No procedural conclusion after the hard limit: the matter goes upward.
        return self._finish(
            store, case_id, problem, agents, self.max_rounds,
            TerminalStatus.REFERRED_TO_PRIME_MINISTER, last_revisions, last_assessments, roster,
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

    def _finish(self, store, case_id, problem, agents, rounds, declared, revisions, assessments, roster):
        recommendations = {name: rev.position.recommendation for name, rev in revisions.items()}
        rationale = "; ".join(f"{name}: {a.rationale}" for name, a in assessments.items())
        tally = tally_votes(recommendations)
        # Keep the dissenters' unresolved objections with the dissent itself.
        objections = [
            objection
            for member in tally.dissenting_members
            for objection in revisions[member].unresolved_objections
        ] if revisions else []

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
        )
        store.write("report.json", report)
        return report
