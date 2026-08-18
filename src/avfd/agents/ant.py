"""A general-purpose deliberator driven by a local CLI.

A member sits in the general chamber because of what it *lacks* — no repository, no
shell, no test runner — not because of how it is reached. `ant` is a plain
prompt-in, text-out command, so the member it attaches holds no execution
capability and its answer to a question of judgement cannot be shaped by whatever
its harness found in a working tree.

This is what makes it distinct from `ClaudeCodeAgent`: the same provider, reached
without a harness, and therefore a different chamber.
"""
from __future__ import annotations

import os

from avfd.agents.base import DELIBERATOR
from avfd.agents.cli_common import CommandBacked, extract_json, run_command
from avfd.agents.deliberating import DeliberatingAgent

# The command is configuration: an operator running the CLI under another name, or
# through a local shim, points AVFD at it without editing an adapter.
DEFAULT_COMMAND = "ant"


class AntCliAgent(CommandBacked, DeliberatingAgent):
    """Claude as a Committee member, reached through the `ant` CLI.

    Attached where the entitlement is a subscription rather than separately billed
    API access, which is the ordinary case for a deployment that has a CLI to hand
    and no key. Not attached at all when the command is not installed.
    """
    name = "ant"
    display_name = "Claude (ant CLI)"
    profile = DELIBERATOR

    def __init__(self, command: str | None = None):
        self.command = command or os.environ.get("AVFD_ANT_COMMAND") or DEFAULT_COMMAND

    async def _ask(self, prompt: str) -> dict:
        out, _ = await run_command([self.command, "-p", prompt])
        return extract_json(out)
