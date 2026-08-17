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
)
from avfd.storage import CaseStore, make_case_id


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
        checks = await asyncio.gather(*(a.available() for a in members))
        return CommitteeRoster(
            voting_members=[a.name for a in members],
            participating_members=[a.name for a, ok in zip(members, checks) if ok],
            unavailable_members=[a.name for a, ok in zip(members, checks) if not ok],
            minimum_quorum=self.min_quorum,
        )

    def seat(self, roster: CommitteeRoster) -> list[Agent]:
        """The agent objects for the members participating in this case, in roster order."""
        by_name = {a.name: a for a in self.voting_members}
        return [by_name[name] for name in roster.participating_members if name in by_name]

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

        positions = dict(zip(
            [a.name for a in agents],
            await asyncio.gather(*(a.propose(contexts[a.name], problem) for a in agents)),
        ))

        last_revisions = None
        last_assessments = None
        for round_no in range(1, self.max_rounds + 1):
            round_dir = f"round-{round_no:02d}"
            store.write(f"{round_dir}/proposals.json", positions)

            challenge_sets = await asyncio.gather(*(a.challenge(contexts[a.name], problem, positions) for a in agents))
            challenges = [c for group in challenge_sets for c in group]
            store.write(f"{round_dir}/challenges.json", [c.model_dump(mode="json") for c in challenges])

            revisions_list = await asyncio.gather(*(
                a.revise(contexts[a.name], problem, positions[a.name], [c for c in challenges if c.target_agent == a.name])
                for a in agents
            ))
            revisions = {r.agent: r for r in revisions_list}
            store.write(f"{round_dir}/revisions.json", revisions)

            assessments_list = await asyncio.gather(*(a.assess(contexts[a.name], problem, revisions) for a in agents))
            assessments = {a.agent: a for a in assessments_list}
            store.write(f"{round_dir}/assessments.json", assessments)

            last_revisions, last_assessments = revisions, assessments
            ready = all(a.ready_to_conclude for a in assessments_list)
            statuses = {a.status for a in assessments_list if a.status is not None}
            if ready and len(statuses) == 1:
                status = next(iter(statuses))
                return self._finish(store, case_id, problem, agents, round_no, status, revisions, assessments, roster)

            positions = {name: rev.position for name, rev in revisions.items()}

        # No unanimous procedural conclusion after the hard limit.
        status = TerminalStatus.REFERRED_TO_PRIME_MINISTER
        return self._finish(store, case_id, problem, agents, self.max_rounds, status, last_revisions, last_assessments, roster)

    def _finish(self, store, case_id, problem, agents, rounds, status, revisions, assessments, roster):
        recommendations = {name: rev.position.recommendation for name, rev in revisions.items()}
        rationale = "; ".join(f"{name}: {a.rationale}" for name, a in assessments.items())
        report = FinalReport(
            case_id=case_id,
            problem=problem,
            status=status,
            rounds=rounds,
            participating_agents=[a.name for a in agents],
            recommendations=recommendations,
            rationale=rationale,
            committee=roster,
        )
        store.write("report.json", report)
        return report
