from __future__ import annotations
import asyncio
from pathlib import Path
from avfd.agents.base import Agent
from avfd.models import FinalReport, TerminalStatus
from avfd.storage import CaseStore, make_case_id


class QuorumError(RuntimeError):
    pass


class Committee:
    def __init__(self, agents: list[Agent], *, max_rounds: int = 3, min_quorum: int = 2, root: Path | None = None):
        self.agents = agents
        self.max_rounds = max_rounds
        self.min_quorum = min_quorum
        self.root = root or Path.cwd()

    async def available_agents(self) -> list[Agent]:
        checks = await asyncio.gather(*(a.available() for a in self.agents))
        return [a for a, ok in zip(self.agents, checks) if ok]

    async def consider(self, problem: str) -> FinalReport:
        agents = await self.available_agents()
        if len(agents) < self.min_quorum:
            raise QuorumError(f"Committee quorum not met: {len(agents)}/{self.min_quorum} available")

        case_id = make_case_id()
        store = CaseStore(self.root, case_id)
        store.write("case.json", {"case_id": case_id, "problem": problem, "agents": [a.name for a in agents], "max_rounds": self.max_rounds})

        positions = dict(zip([a.name for a in agents], await asyncio.gather(*(a.propose(problem) for a in agents))))

        last_revisions = None
        last_assessments = None
        for round_no in range(1, self.max_rounds + 1):
            round_dir = f"round-{round_no:02d}"
            store.write(f"{round_dir}/proposals.json", positions)

            challenge_sets = await asyncio.gather(*(a.challenge(problem, positions) for a in agents))
            challenges = [c for group in challenge_sets for c in group]
            store.write(f"{round_dir}/challenges.json", [c.model_dump(mode="json") for c in challenges])

            revisions_list = await asyncio.gather(*(
                a.revise(problem, positions[a.name], [c for c in challenges if c.target_agent == a.name])
                for a in agents
            ))
            revisions = {r.agent: r for r in revisions_list}
            store.write(f"{round_dir}/revisions.json", revisions)

            assessments_list = await asyncio.gather(*(a.assess(problem, revisions) for a in agents))
            assessments = {a.agent: a for a in assessments_list}
            store.write(f"{round_dir}/assessments.json", assessments)

            last_revisions, last_assessments = revisions, assessments
            ready = all(a.ready_to_conclude for a in assessments_list)
            statuses = {a.status for a in assessments_list if a.status is not None}
            if ready and len(statuses) == 1:
                status = next(iter(statuses))
                return self._finish(store, case_id, problem, agents, round_no, status, revisions, assessments)

            positions = {name: rev.position for name, rev in revisions.items()}

        # No unanimous procedural conclusion after the hard limit.
        status = TerminalStatus.REFERRED_TO_PRIME_MINISTER
        return self._finish(store, case_id, problem, agents, self.max_rounds, status, last_revisions, last_assessments)

    def _finish(self, store, case_id, problem, agents, rounds, status, revisions, assessments):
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
        )
        store.write("report.json", report)
        return report
