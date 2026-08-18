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

import json
import os
from enum import StrEnum

from avfd.agents import cli_common
from avfd.agents.anthropic_api import text_from
from avfd.agents.api_common import ApiError
from avfd.agents.base import DELIBERATOR
from avfd.agents.cli_common import extract_json, probe_command, run_command
from avfd.agents.deliberating import DeliberatingAgent

# The command is configuration: an operator running the CLI under another name, at an
# absolute path, or through a local shim, points AVFD at it without editing this file.
# Worth setting explicitly — the CLI installs into the Go bin directory, which is on
# an interactive shell's PATH and often not on a script's.
DEFAULT_COMMAND = "ant"

# `ant` is a client for the Claude Developer Platform, so a prompt goes to it the way
# a prompt goes to the API: one user message, a model, and a token ceiling. Model
# identifiers are configuration, not protocol.
DEFAULT_MODEL = "claude-opus-5"
MAX_TOKENS = 8192

# What the command says about itself. Apache Ant prints its own name and its project
# URL; an Anthropic client names the vendor or the model family.
APACHE_MARKERS = ("apache ant", "ant.apache.org", "buildfile")
ANTHROPIC_MARKERS = ("anthropic", "claude")
VERSION_FLAGS = ("--version", "--help")


def reply_text(output: str) -> str:
    """The assistant's text from one `messages create` reply.

    The CLI is an API client, so what comes back is a Messages envelope rather than
    bare text. An error envelope is turned into a legible failure instead of being
    parsed as though it were an answer.
    """
    envelope = extract_json(output)
    if envelope.get("type") == "error":
        error = envelope.get("error", {})
        raise ApiError(f"{error.get('type', 'error')}: {error.get('message', output[:200])}")
    return text_from(envelope)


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

    def __init__(self, command: str | None = None, model: str | None = None):
        self.command = command or os.environ.get("AVFD_ANT_COMMAND") or DEFAULT_COMMAND
        self.model = model or os.environ.get("AVFD_ANT_MODEL") or DEFAULT_MODEL
        self.max_tokens = int(os.environ.get("AVFD_ANT_MAX_TOKENS") or MAX_TOKENS)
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
        """The command line for one prompt.

        `--message` takes the API's own message object rather than a bare string, so
        the prompt is passed as JSON and needs no shell-level quoting rules of its own.
        """
        return [
            self.command, "messages", "create",
            "--model", self.model,
            "--max-tokens", str(self.max_tokens),
            "--message", json.dumps({"role": "user", "content": prompt}),
        ]

    async def _ask(self, prompt: str) -> dict:
        try:
            out, _ = await run_command(self.argv_for(prompt))
        except RuntimeError as exc:
            # The CLI prints the API's error object on stdout and exits non-zero. Say
            # what the provider actually said — "credit balance is too low" is a fact
            # an operator can act on, and a parse error is not.
            raise ApiError(f"{self.command}: {exc}") from exc
        return extract_json(reply_text(out))
