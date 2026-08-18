"""Talking to a model API directly, with no harness in between.

A general-purpose deliberator is defined by what it *lacks*: no repository, no shell,
no test runner, no agent loop. It receives the Committee's prompt and returns text.
That is the whole point — its answer to a governance question cannot be shaped by
what its harness happened to find in a working tree.

Written on the standard library so attaching a provider costs no new dependency and
no vendored SDK. One `urllib` POST, run off the event loop.
"""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from typing import Any

DEFAULT_TIMEOUT = 300


class ApiError(RuntimeError):
    """The provider could not be reached, or refused the request."""


def credential(*names: str) -> str | None:
    """The first credential present in the environment, if any."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return None


def _post(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace").strip()
        raise ApiError(f"{url} returned {exc.code}: {detail[:400]}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"{url} unreachable: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ApiError(f"{url} timed out after {timeout}s") from exc


async def post_json(
    url: str, payload: dict[str, Any], headers: dict[str, str], *, timeout: int = DEFAULT_TIMEOUT
) -> dict[str, Any]:
    """POST JSON and return the decoded reply, without blocking the event loop.

    Members are polled in parallel, so a slow provider must not hold up the others.
    """
    return await asyncio.to_thread(_post, url, payload, headers, timeout)
