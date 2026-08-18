"""A general-purpose deliberator on the Gemini API."""
from __future__ import annotations

import os

from avfd.agents.api_common import ApiError, credential, post_json
from avfd.agents.base import DELIBERATOR
from avfd.agents.cli_common import extract_json
from avfd.agents.deliberating import DeliberatingAgent

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
# Model identifiers are configuration, not protocol.
DEFAULT_MODEL = "gemini-2.5-pro"


def _text_from(response: dict) -> str:
    parts: list[str] = []
    for candidate in response.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            text = part.get("text") if isinstance(part, dict) else None
            if isinstance(text, str):
                parts.append(text)
    if not parts:
        raise ApiError("Gemini response carried no text parts")
    return "\n".join(parts)


class GeminiApiAgent(DeliberatingAgent):
    """Gemini as a Committee member, with no repository and no tools."""
    name = "gemini"
    display_name = "Gemini (API)"
    profile = DELIBERATOR

    def __init__(self, model: str | None = None):
        self.model = model or os.environ.get("AVFD_GEMINI_MODEL") or DEFAULT_MODEL

    @property
    def configured(self) -> bool:
        return credential(*KEYS) is not None

    async def available(self) -> bool:
        return self.configured

    async def _ask(self, prompt: str) -> dict:
        key = credential(*KEYS)
        if key is None:
            raise ApiError("GEMINI_API_KEY is not set")
        response = await post_json(
            ENDPOINT.format(model=self.model),
            {"contents": [{"parts": [{"text": prompt}]}]},
            {"x-goog-api-key": key},
        )
        return extract_json(_text_from(response))
