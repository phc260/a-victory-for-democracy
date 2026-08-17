"""Deciding where a problem statement comes from.

A tangled problem needs paragraphs, and a shell argument is a poor place to type them.
This module holds the precedence rules and validation; it imports no GUI toolkit, so it
stays testable without a display and the composer stays swappable.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

Composer = Callable[[str], str | None]

# Returned by a composer the user closed or cancelled, as distinct from empty input.
CANCELLED = None


class InputError(RuntimeError):
    """No usable problem statement could be obtained."""


class GuiUnavailableError(InputError):
    """The graphical composer cannot run in this environment."""


NO_INPUT_HELP = (
    "No problem statement given. Supply one as an argument, with --file PATH, "
    "on stdin, or compose one with --gui."
)


def _read_stdin() -> str:
    return sys.stdin.read()


def _read_file(file: Path) -> str:
    if str(file) == "-":
        return _read_stdin()
    try:
        return file.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError(f"Could not read problem from {file}: {exc}") from exc


def clean(text: str) -> str:
    """Normalize a statement without disturbing the author's paragraphing."""
    return text.strip()


def resolve_problem(
    problem: str | None = None,
    *,
    file: Path | None = None,
    use_gui: bool = False,
    compose: Composer | None = None,
    stdin_is_tty: bool | None = None,
    initial: str = "",
) -> str | None:
    """Obtain a problem statement. Returns None if the user cancelled the composer.

    First match wins: explicit argument, --file, piped stdin, then the composer.
    """
    if use_gui:
        if compose is None:
            raise GuiUnavailableError("No graphical composer is available")
        return _validate(compose(initial), allow_cancel=True)

    if problem is not None:
        return _validate(problem, source="the command line")

    if file is not None:
        return _validate(_read_file(file), source=str(file))

    if stdin_is_tty is None:
        stdin_is_tty = sys.stdin.isatty()
    if not stdin_is_tty:
        return _validate(_read_stdin(), source="stdin")

    # Interactive terminal with nothing supplied: offer the composer rather than erroring.
    if compose is not None:
        return _validate(compose(initial), allow_cancel=True)

    raise InputError(NO_INPUT_HELP)


def _validate(text: str | None, *, source: str | None = None, allow_cancel: bool = False) -> str | None:
    if text is CANCELLED:
        if allow_cancel:
            return CANCELLED
        raise InputError(NO_INPUT_HELP)
    cleaned = clean(text)
    if not cleaned:
        where = f" from {source}" if source else ""
        raise InputError(f"The problem statement{where} is empty; the Committee needs something to consider.")
    return cleaned


def summarize(problem: str, *, width: int = 72) -> str:
    """A one-line receipt, so a botched paste is caught before deliberation starts."""
    first = problem.strip().splitlines()[0]
    if len(first) > width:
        first = first[: width - 1] + "…"
    lines = len(problem.splitlines())
    return f"{len(problem)} chars, {lines} line{'s' if lines != 1 else ''} — {first}"
