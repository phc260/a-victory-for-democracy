"""A general-purpose deliberator driven by Anthropic's `ant` CLI.

A member sits in the general chamber because of what it *lacks* — no repository, no
shell, no test runner — not because of how it is reached. `ant` is a plain
prompt-in, text-out command, so the member it attaches holds no execution
capability and its answer to a question of judgement cannot be shaped by whatever
its harness found in a working tree.

This is what makes it distinct from `ClaudeCodeAgent`: the same provider, reached
without a harness, and therefore a different chamber.

**The name is not the tool.** `ant` is also Apache Ant, a Java build tool that has
carried that name since 2000 and is on the PATH of a great many developer machines.
Attaching it as a Committee member would produce a member that answers every prompt
with a usage message, and — worse — a deployment that believes it has a general
chamber when it has a build tool. So presence on the PATH is not enough: this
adapter asks the command what it is, and attaches only what identifies itself as an
Anthropic client.
"""
from __future__ import annotations

import os
from enum import StrEnum

from avfd.agents.base import DELIBERATOR
from avfd.agents import cli_common
from avfd.agents.cli_common import extract_json, probe_command, run_command
from avfd.agents.deliberating import DeliberatingAgent

# The command is configuration: an operator running the CLI under another name, or
# through a local shim, points AVFD at it without editing an adapter.
DEFAULT_COMMAND = "ant"

# How the prompt is handed over. A template rather than a literal so a change in the
# CLI's surface is a line of configuration instead of a patch to this file:
# AVFD_ANT_ARGV="-p {prompt}" is the default, and {prompt} is substituted verbatim.
DEFAULT_ARGV = "-p {prompt}"

# What the command says about itself. Apache Ant prints its own name and its project
# URL; an Anthropic client names the vendor or the model family.
APACHE_MARKERS = ("apache ant", "ant.apache.org", "buildfile")
ANTHROPIC_MARKERS = ("anthropic", "claude")
VERSION_FLAGS = ("--version", "--help")


class Identity(StrEnum):
    """What the `ant` on this machine turned out to be."""
    ANTHROPIC = "Anthropic CLI"
    APACHE = "Apache Ant (not a Claude provider)"
    UNRECOGNIZED = "unrecognized command named ant"
    MISSING = "not installed"


def identify(command: str) -> Identity:
    """Ask the command what it is, and believe only a clear answer.

    Anything that does not identify itself as an Anthropic client is left unattached.
    A silent or unfamiliar tool is not given the benefit of the doubt: the cost of
    refusing a real one is a line of configuration, and the cost of accepting a wrong
    one is a Committee member that cannot deliberate and a record that says it did.
    """
    # Looked up through the module so one patch point governs every adapter's idea
    # of what this machine has installed.
    if not cli_common.have_command(command):
        return Identity.MISSING
    for flag in VERSION_FLAGS:
        banner = probe_command([command, flag]).casefold()
        if any(marker in banner for marker in APACHE_MARKERS):
            return Identity.APACHE
        if any(marker in banner for marker in ANTHROPIC_MARKERS):
            return Identity.ANTHROPIC
    return Identity.UNRECOGNIZED


class AntCliAgent(DeliberatingAgent):
    """Claude as a Committee member, reached through the `ant` CLI.

    Attached where the entitlement is a subscription rather than separately billed
    API access, which is the ordinary case for a deployment that has a CLI to hand
    and no key.
    """
    name = "ant"
    display_name = "Claude (ant CLI)"
    profile = DELIBERATOR

    def __init__(self, command: str | None = None, argv: str | None = None):
        self.command = command or os.environ.get("AVFD_ANT_COMMAND") or DEFAULT_COMMAND
        self.argv_template = argv or os.environ.get("AVFD_ANT_ARGV") or DEFAULT_ARGV
        self._identity: Identity | None = None

    @property
    def identity(self) -> Identity:
        """What this machine's `ant` is. Probed once; the answer will not change."""
        if self._identity is None:
            self._identity = identify(self.command)
        return self._identity

    @property
    def configured(self) -> bool:
        return self.identity is Identity.ANTHROPIC

    async def available(self) -> bool:
        return self.configured

    def argv_for(self, prompt: str) -> list[str]:
        """The command line for one prompt, from the configured template."""
        return [self.command] + [
            part.replace("{prompt}", prompt) for part in self.argv_template.split()
        ]

    async def _ask(self, prompt: str) -> dict:
        out, _ = await run_command(self.argv_for(prompt))
        return extract_json(out)
