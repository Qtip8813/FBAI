from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from .schemas import Decision


class Journal:
    """Append-only JSONL audit log of every decision (inputs, reason codes, sizing)."""

    def __init__(self, directory: str | Path):
        self.path = Path(directory)
        self.path.mkdir(parents=True, exist_ok=True)

    def write(self, d: Decision) -> None:
        f = self.path / f"{d.decided_at:%Y-%m-%d}.jsonl"
        with f.open("a") as fh:
            fh.write(d.model_dump_json() + "\n")

    def write_event(self, kind: str, model: BaseModel) -> None:
        with (self.path / f"{kind}.jsonl").open("a") as fh:
            fh.write(model.model_dump_json() + "\n")
