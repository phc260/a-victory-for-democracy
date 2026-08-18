from __future__ import annotations
import asyncio, json, shutil, subprocess
from typing import Any


def have_command(command: str) -> bool:
    return bool(command) and shutil.which(command) is not None


async def command_exists(command: str) -> bool:
    return have_command(command)


class CommandBacked:
    """An adapter whose member is reached by running a local command.

    Attachment follows the command being installed. A CLI that is not on PATH is an
    absent capability, not a misconfiguration and not an empty seat: AVFD does not
    attach it, so no session is reported as degraded for want of a tool the operator
    never had. Installing it is the whole of the configuration.
    """

    # The executable this adapter drives. Set by the adapter, or by the operator via
    # the adapter's environment variable where a local shim stands in for it.
    command: str = ""

    @property
    def configured(self) -> bool:
        return have_command(self.command)

    async def available(self) -> bool:
        return have_command(self.command)


def probe_command(argv: list[str], timeout: int = 15) -> str:
    """Run a short command and return whatever it said, however it exited.

    Identity probes are not deliberation: a tool that prints its banner to stderr and
    exits non-zero has still told us what it is, and refusing to read that would make
    the check fail exactly where it is most needed.
    """
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return f"{done.stdout}\n{done.stderr}"


async def run_command(argv: list[str], timeout: int = 600) -> tuple[str, str]:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"Command timed out: {argv[0]}")
    if proc.returncode != 0:
        # Both streams: a CLI that fronts an API commonly prints the transport failure
        # on stderr and the provider's own account of it on stdout, and the second is
        # the one an operator can act on.
        stderr = err.decode(errors="replace").strip()
        stdout = out.decode(errors="replace").strip()
        detail = " | ".join(part for part in (stderr, stdout[:500]) if part)
        raise RuntimeError(f"{argv[0]} exited {proc.returncode}: {detail}")
    return out.decode(errors="replace"), err.decode(errors="replace")


def extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end+1])
        raise ValueError("Agent did not return valid JSON")
