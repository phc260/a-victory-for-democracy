"""A general-purpose deliberator on the OpenAI Responses API."""
from __future__ import annotations

import os

from avfd.agents.api_common import ApiError, credential, post_json
from avfd.agents.base import DELIBERATOR
from avfd.agents.cli_common import extract_json
from avfd.agents.deliberating import DeliberatingAgent

ENDPOINT = "https://api.openai.com/v1/responses"
KEYS = ("OPENAI_API_KEY",)
# Model identifiers are configuration, not protocol: they change faster than this
# repository does, and the deliberation rules never name one.
DEFAULT_MODEL = "gpt-5.1"


def _text_from(response: dict) -> str:
    """Pull the assistant's text out of a Responses API reply.

    Walks the output items rather than trusting a single shape, so a reply that
    carries reasoning items alongside the message still yields its text.
    """
    if isinstance(response.get("output_text"), str) and response["output_text"].strip():
        return response["output_text"]
    parts: list[str] = []
    for item in response.get("output", []):
        for chunk in item.get("content", []) if isinstance(item, dict) else []:
            text = chunk.get("text") if isinstance(chunk, dict) else None
            if isinstance(text, str):
                parts.append(text)
    if not parts:
        raise ApiError("OpenAI response carried no text output")
    return "\n".join(parts)


class OpenAIAgent(DeliberatingAgent):
    """GPT as a Committee member, with no repository and no tools.

    Seated by default on general deliberation — architecture, policy, risk, product
    tradeoffs — where an execution harness is a source of bias rather than evidence.
    """
    name = "gpt"
    display_name = "GPT (Responses API)"
    profile = DELIBERATOR

    def __init__(self, model: str | None = None):
        self.model = model or os.environ.get("AVFD_OPENAI_MODEL") or DEFAULT_MODEL

    @property
    def configured(self) -> bool:
        return credential(*KEYS) is not None

    async def available(self) -> bool:
        return self.configured

    async def _ask(self, prompt: str) -> dict:
        key = credential(*KEYS)
        if key is None:
            raise ApiError("OPENAI_API_KEY is not set")
        response = await post_json(
            ENDPOINT,
            {"model": self.model, "input": prompt},
            {"Authorization": f"Bearer {key}"},
        )
        return extract_json(_text_from(response))
