from __future__ import annotations
from avfd.agents.base import CODING_AGENT
from avfd.agents.cli_common import CommandBacked, extract_json, run_command
from avfd.agents.deliberating import DeliberatingAgent


class ClaudeCodeAgent(CommandBacked, DeliberatingAgent):
    """Claude Code, attached as a coding agent.

    It carries an execution environment, so it is seated where executable evidence
    settles the question — engineering and mixed cases — and stands down on general
    governance questions, where its harness could bias the answer.
    """
    name = "claude"
    display_name = "Claude Code"
    profile = CODING_AGENT
    command = "claude"

    async def _ask(self, prompt: str) -> dict:
        out, _ = await run_command(["claude", "-p", prompt, "--output-format", "json"])
        wrapper = extract_json(out)
        payload = wrapper.get("result", wrapper)
        return extract_json(payload) if isinstance(payload, str) else payload
