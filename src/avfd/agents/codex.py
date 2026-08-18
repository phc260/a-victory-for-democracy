from __future__ import annotations
from avfd.agents.base import CODING_AGENT
from avfd.agents.cli_common import command_exists, extract_json, run_command
from avfd.agents.deliberating import DeliberatingAgent


class CodexAgent(DeliberatingAgent):
    """Codex, attached as a coding agent.

    `codex exec` runs in a read-only sandbox by default, which is exactly the
    standing AVFD wants: it can reproduce a failure and time a benchmark, and it
    cannot change the repository it is reporting on.
    """
    name = "codex"
    display_name = "Codex"
    profile = CODING_AGENT

    async def available(self) -> bool:
        return await command_exists("codex")

    async def _ask(self, prompt: str) -> dict:
        # codex exec prints the final agent message to stdout; read-only is the default sandbox.
        out, _ = await run_command(["codex", "exec", "--ephemeral", prompt])
        return extract_json(out)
