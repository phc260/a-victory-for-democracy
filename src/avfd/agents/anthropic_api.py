"""A general-purpose deliberator on the Claude Messages API."""
from __future__ import annotations

import os

from avfd.agents.api_common import ApiError, credential, post_json
from avfd.agents.base import DELIBERATOR
from avfd.agents.cli_common import extract_json
from avfd.agents.deliberating import DeliberatingAgent

ENDPOINT = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
KEYS = ("ANTHROPIC_API_KEY",)
# Model identifiers are configuration, not protocol.
DEFAULT_MODEL = "claude-opus-5"
MAX_TOKENS = 8192


def _text_from(response: dict) -> str:
    parts = [
        block.get("text", "")
        for block in response.get("content", [])
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    text = "\n".join(p for p in parts if p)
    if not text.strip():
        raise ApiError("Claude response carried no text content")
    return text


class ClaudeApiAgent(DeliberatingAgent):
    """Claude as a Committee member, with no repository and no tools.

    Distinct from `ClaudeCodeAgent`: same provider, different standing. This adapter
    has no execution environment, so it sits in the general chamber and its evidence
    is argument rather than artifact.
    """
    name = "claude-api"
    display_name = "Claude (Messages API)"
    profile = DELIBERATOR

    def __init__(self, model: str | None = None):
        self.model = model or os.environ.get("AVFD_ANTHROPIC_MODEL") or DEFAULT_MODEL

    @property
    def configured(self) -> bool:
        return credential(*KEYS) is not None

    async def available(self) -> bool:
        return self.configured

    async def _ask(self, prompt: str) -> dict:
        key = credential(*KEYS)
        if key is None:
            raise ApiError("ANTHROPIC_API_KEY is not set")
        response = await post_json(
            ENDPOINT,
            {
                "model": self.model,
                "max_tokens": MAX_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            },
            {"x-api-key": key, "anthropic-version": API_VERSION},
        )
        return extract_json(_text_from(response))
