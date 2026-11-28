"""Crash-safe persistent state (atomic JSON writes). Breaker state survives restarts so a restart can never
reset a cooldown or a max-drawdown halt."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class BotState:
    breaker: dict | None = None
    scout: dict = field(default_factory=dict)
    had_position: bool = False
    entry_equity: float | None = None
    session_day: str = ""
    flattened_day: str = ""
    cycles: int = 0
    baseline_equity: float | None = None  # real equity at first run; anchors the virtual account


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


class StateStore:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self.state_path = self.dir / "echo_state.json"
        self.status_path = self.dir / "status.json"
        self.kill_path = self.dir / "KILL"

    def load(self) -> BotState:
        try:
            raw = json.loads(self.state_path.read_text())
            return BotState(**{k: v for k, v in raw.items() if k in BotState.__dataclass_fields__})
        except FileNotFoundError:
            return BotState()
        # A corrupt state file raises: refuse to start rather than silently reset the breakers.

    def save(self, s: BotState) -> None:
        _atomic_write(self.state_path, json.dumps(asdict(s), indent=2))

    def write_status(self, status: dict) -> None:
        _atomic_write(self.status_path, json.dumps(status, default=str))

    def killed(self) -> bool:
        return self.kill_path.exists()

    def set_kill(self) -> None:
        _atomic_write(self.kill_path, "kill\n")

    def clear_kill(self) -> None:
        self.kill_path.unlink(missing_ok=True)
