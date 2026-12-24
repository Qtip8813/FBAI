from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME = r"^[A-Za-z0-9_-]{1,24}$"


class Buddy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME)
    provider: Literal["claude", "openai", "demo"]
    model: str = ""
    persona: str = ""
    color: str = Field(default="#0000c0", pattern=r"^#[0-9a-fA-F]{6}$")
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"  # claude only
    max_tokens: int = 16000                                              # claude only
    base_url: str | None = None                                          # openai only
    api_key_env: str | None = None                                       # openai only


class ChatConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    you: str = Field(default="You", pattern=NAME)
    host: Literal["127.0.0.1", "localhost"] = "127.0.0.1"
    port: int = 8770
    history_dir: str = "state/chat"
    buddies: list[Buddy] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self):
        names = [self.you.lower(), "all", "group", *(b.name.lower() for b in self.buddies)]
        if len(set(names)) != len(names):
            raise ValueError("screen names must be unique (case-insensitive) and not 'all' or 'group'")
        return self


def load(path: str | Path) -> ChatConfig:
    return ChatConfig(**yaml.safe_load(Path(path).read_text()))


def mentions(text: str, names: list[str]) -> list[str]:
    """Buddies named with @name, in buddy-list order. @all means nobody in particular, i.e. everyone."""
    found = {m.lower() for m in re.findall(r"(?<![\w@])@([A-Za-z0-9_-]+)", text)}
    return [] if "all" in found else [n for n in names if n.lower() in found]
