from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from pydantic import BaseModel


def make_case_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class CaseStore:
    def __init__(self, root: Path, case_id: str):
        self.path = root / ".avfd" / "cases" / case_id
        self.path.mkdir(parents=True, exist_ok=True)

    def write(self, relative: str, data) -> None:
        p = self.path / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, BaseModel):
            data = data.model_dump(mode="json")
        elif isinstance(data, dict):
            data = {k: (v.model_dump(mode="json") if isinstance(v, BaseModel) else v) for k, v in data.items()}
        p.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
