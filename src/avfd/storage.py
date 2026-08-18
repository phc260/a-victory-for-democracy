from __future__ import annotations
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from pydantic import BaseModel


class CaseExists(FileExistsError):
    """A new proceeding was given an id that already has a record on disk."""


def make_case_id() -> str:
    """A sortable, collision-resistant identifier for one proceeding.

    The timestamp is what a human reads; the random suffix is what keeps two
    proceedings opened in the same second from sharing an audit trail. A whole second
    is a long time — two terminals, a script, and a scheduled run can easily collide
    — and the failure would be silent: the second case would write its rounds into the
    first case's directory and overwrite its report.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(4)}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def case_path(root: Path, case_id: str) -> Path:
    """Locate a case without creating it."""
    return root / ".avfd" / "cases" / case_id


class CaseStore:
    """The record of one proceeding on disk.

    `new=True` refuses to open a store over an existing case: a new proceeding must
    never inherit another's evidence, rounds, or report. Attaching to a case that
    already exists — to add an Implementation Note, say — is the other call.
    """

    def __init__(self, root: Path, case_id: str, *, new: bool = False):
        self.path = case_path(root, case_id)
        if new and self.path.exists():
            raise CaseExists(f"case {case_id} already has a record at {self.path}")
        self.path.mkdir(parents=True, exist_ok=True)

    def read_text(self, relative: str) -> str:
        return (self.path / relative).read_text(encoding="utf-8")

    def write_text(self, relative: str, text: str) -> None:
        p = self.path / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def write(self, relative: str, data) -> None:
        p = self.path / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, BaseModel):
            data = data.model_dump(mode="json")
        elif isinstance(data, dict):
            data = {k: (v.model_dump(mode="json") if isinstance(v, BaseModel) else v) for k, v in data.items()}
        p.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
