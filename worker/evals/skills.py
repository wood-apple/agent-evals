from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from evals.sandbox import Sandbox
from evals.tools import Tool, string_params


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


def skill_catalog(skills: dict[str, Skill]) -> str:
    lines = [f"- {skill.name}: {skill.description}" for skill in skills.values()]
    return (
        "Skills hold instructions you may need. Before working on a task a skill "
        "covers, call load_skill with its name and follow what it says.\n\n"
        + "\n".join(lines)
    )


def load_skill_tool(skills: dict[str, Skill]) -> Tool:
    def run(box: Sandbox, args: dict) -> str:
        skill = skills.get(args["name"])
        if skill is None:
            return f"Error: no skill named {args['name']!r}. Available: {', '.join(skills)}"
        return skill.body

    return Tool(
        name="load_skill",
        description="Read the full instructions of a skill from the catalog.",
        parameters=string_params(name="The skill's name, as listed in the catalog."),
        run=run,
    )
