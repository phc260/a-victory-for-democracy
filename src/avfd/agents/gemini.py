from __future__ import annotations
from avfd.agents.base import CODING_AGENT
from avfd.agents.cli_common import CommandBacked, extract_json, run_command
from avfd.agents.deliberating import DeliberatingAgent


class GeminiCliAgent(CommandBacked, DeliberatingAgent):
    """The Gemini CLI, attached as a coding agent.

    Uses the documented non-interactive form `gemini -p <prompt>`. No structured-output
    flag is passed: support varies by version, and extract_json already recovers a JSON
    object from surrounding prose, so the adapter works across releases instead of
    failing on an unrecognized argument.

    This is the *harness*, not the model. `GeminiApiAgent` attaches the same provider
    through its API, with no repository and no shell, and the two sit in different
    chambers for exactly that reason.
    """
    name = "gemini-cli"
    display_name = "Gemini CLI"
    profile = CODING_AGENT
    command = "gemini"

    async def _ask(self, prompt: str) -> dict:
        out, _ = await run_command(["gemini", "-p", prompt])
        return extract_json(out)
