from __future__ import annotations
from avfd.agents.base import Agent
from avfd.agents.cli_common import command_exists, extract_json, run_command
from avfd.agents.prompting import assess_prompt, challenge_prompt, proposal_prompt, revision_prompt
from avfd.models import Assessment, Challenge, Position, Revision


class CodexAgent(Agent):
    name = "codex"

    async def available(self) -> bool:
        return await command_exists("codex")

    async def _ask(self, prompt: str) -> dict:
        # codex exec prints the final agent message to stdout; read-only is the default sandbox.
        out, _ = await run_command(["codex", "exec", "--ephemeral", prompt])
        return extract_json(out)

    async def propose(self, problem: str) -> Position:
        return Position.model_validate(await self._ask(proposal_prompt(problem)))

    async def challenge(self, problem: str, positions: dict[str, Position]) -> list[Challenge]:
        data = await self._ask(challenge_prompt(problem, positions, self.name))
        return [Challenge(challenger=self.name, **x) for x in data.get("challenges", [])]

    async def revise(self, problem: str, own: Position, challenges: list[Challenge]) -> Revision:
        data = await self._ask(revision_prompt(problem, own, [c.model_dump() for c in challenges]))
        return Revision(agent=self.name, **data)

    async def assess(self, problem: str, revisions: dict[str, Revision]) -> Assessment:
        return Assessment(agent=self.name, **(await self._ask(assess_prompt(problem, revisions))))
