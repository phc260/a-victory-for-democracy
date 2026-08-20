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


class MembershipJournal:
    """Who is on the Committee, and every change in that, written as it happens.

    A proceeding that reaches its report can afford to file its membership history
    with the report. A proceeding that collapses cannot: `_finish` is never reached,
    and the one thing the record then has to explain — who left, in which round and
    phase, and what the adapter actually raised — would exist only in the memory of a
    process that is about to raise. So each event is flushed as it is appended.

    Flushed with it is the roster *as it now stands*. `case.json` records the
    Committee as it was convened, which is a historical fact and must not be edited;
    without a second, current record an interrupted case reads forever as though
    everyone were still in the room.
    """

    def __init__(self, store: "CaseStore", roster, *, case_id: str = "", relative: str = "membership.json"):
        self.store = store
        self.roster = roster
        self.case_id = case_id
        self.relative = relative
        self.events: list = []

    @property
    def path(self) -> Path:
        """The directory an operator should read after an interrupted sitting."""
        return self.store.path

    def append(self, event) -> None:
        self.events.append(event)
        self.flush()

    def extend(self, events) -> None:
        self.events.extend(events)
        self.flush()

    def flush(self) -> None:
        self.store.write(self.relative, {
            "case_id": self.case_id,
            "updated": utc_now_iso(),
            # The roster is held by reference and mutated by the engine as members
            # withdraw, so this is the membership as of the event just recorded.
            "roster": self.roster.model_dump(mode="json"),
            "events": [e.model_dump(mode="json") for e in self.events],
        })

    def __iter__(self):
        return iter(self.events)

    def __len__(self) -> int:
        return len(self.events)
