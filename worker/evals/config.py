from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from evals.hashing import content_hash


@dataclass(frozen=True)
class Settings:
    temperature: float = 0.0
    max_steps: int = 10
    max_tokens: int = 4000
    thinking: bool | None = None
    memory: bool = False
    skills: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    fresh_workspace: bool = False

    def __post_init__(self):
        for name in ("skills", "tools"):
            if isinstance(getattr(self, name), str):
                raise TypeError(f"{name} must be a list of names, not a string")
        object.__setattr__(self, "temperature", float(self.temperature))
        object.__setattr__(self, "skills", tuple(sorted(self.skills)))
        object.__setattr__(self, "tools", tuple(sorted(self.tools)))


# Settings added after configs were already in use. Left out of the id while
# they're at their default, so existing configs keep their ids.
ADDED_SETTINGS = {"fresh_workspace": False}


@dataclass(frozen=True)
class Config:
    harness: str
    model: str
    settings: Settings = field(default_factory=Settings)
    label: str = field(default="", compare=False)

    @property
    def id(self) -> str:
        payload = asdict(self)
        payload.pop("label")
        for name, default in ADDED_SETTINGS.items():
            if payload["settings"][name] == default:
                del payload["settings"][name]
        return content_hash(payload)


def load_config(path: Path) -> Config:
    data = json.loads(path.read_text())
    return Config(
        harness=data["harness"],
        model=data["model"],
        settings=Settings(**data.get("settings", {})),
        label=data.get("label", ""),
    )
