from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str


def parse_skill(text: str) -> Skill:
    _, front, body = text.split("---\n", 2)
    fields = dict(line.split(": ", 1) for line in front.strip().splitlines())
    return Skill(fields["name"], fields["description"], body.strip())


def load_skills(root: Path, names: tuple[str, ...]) -> dict[str, Skill]:
    missing = [name for name in names if not (root / name / "SKILL.md").is_file()]
    if missing:
        raise ValueError(f"unknown skills: {', '.join(missing)}")
    return {name: parse_skill((root / name / "SKILL.md").read_text()) for name in names}
