from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

from evals.sandbox import Sandbox
from evals.task import Task

NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
FILE_CHECKS = {"path", "equals", "lines_equal", "json_equals", "regex", "not_contains"}

NORMALIZERS: dict[str, Callable[[str], str]] = {
    "trim": str.strip,
    "lower": str.lower,
    "strip_quotes": lambda text: text.strip("\"'`"),
    "strip_punct": lambda text: re.sub(r"[^\w\s]", "", text),
    "collapse_ws": lambda text: " ".join(text.split()),
}


@dataclass(frozen=True)
class Grade:
    grader: str
    passed: bool
    detail: str = ""


def final_answer(text: str | None) -> str | None:
    for line in reversed((text or "").splitlines()):
        cleaned = line.strip().strip("*_` ")
        if cleaned.upper().startswith("ANSWER:"):
            return cleaned[len("ANSWER:") :].strip().strip("*_` ")
    return None


def normalize(text: str, steps: list[str]) -> str:
    for step in steps:
        if step not in NORMALIZERS:
            raise ValueError(f"unknown normalize step {step!r}")
        text = NORMALIZERS[step](text)
    return text


def exact_match(spec: dict, answer: str | None, workspace: Sandbox) -> Grade:
    found = final_answer(answer)
    if found is None:
        return Grade("exact_match", False, "no ANSWER: line")
    steps = spec.get("normalize", ["trim"])
    got = normalize(found, steps)
    expected = normalize(str(spec["expected"]), steps)
    return Grade("exact_match", got == expected, f"expected {expected!r}, got {got!r}")


def numeric(spec: dict, answer: str | None, workspace: Sandbox) -> Grade:
    found = final_answer(answer)
    if found is None:
        return Grade("numeric", False, "no ANSWER: line")
    match = NUMBER.search(found)
    if match is None:
        return Grade("numeric", False, f"no number in {found!r}")
    value = float(match.group().replace(",", ""))
    expected = spec["expected"]
    tolerance = spec.get("tolerance", 0)
    passed = abs(value - expected) <= tolerance
    return Grade("numeric", passed, f"expected {expected} ± {tolerance}, got {value}")


def file_state(spec: dict, answer: str | None, workspace: Sandbox) -> Grade:
    problems = []
    for check in spec["checks"]:
        problems += check_file(check, workspace)
    return Grade("file_state", not problems, "; ".join(problems) or "all checks passed")


def check_file(check: dict, workspace: Sandbox) -> list[str]:
    unknown = set(check) - FILE_CHECKS
    if unknown:
        raise ValueError(f"unknown file checks {sorted(unknown)}")
    path = check["path"]
    try:
        text = workspace.read(path)
    except FileNotFoundError:
        return [f"{path}: missing"]
    problems = []
    if "equals" in check and text.rstrip("\n") != check["equals"].rstrip("\n"):
        problems.append(f"{path}: contents differ")
    if "lines_equal" in check and text.splitlines() != check["lines_equal"]:
        problems.append(f"{path}: lines differ")
    if "json_equals" in check:
        try:
            if json.loads(text) != check["json_equals"]:
                problems.append(f"{path}: JSON differs")
        except json.JSONDecodeError:
            problems.append(f"{path}: not valid JSON")
    for pattern in as_list(check.get("regex", [])):
        if not re.search(pattern, text, re.MULTILINE):
            problems.append(f"{path}: no match for {pattern!r}")
    for snippet in as_list(check.get("not_contains", [])):
        if snippet in text:
            problems.append(f"{path}: contains {snippet!r}")
    return problems


def as_list(value: str | list[str]) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


GRADERS: dict[str, Callable[[dict, str | None, Sandbox], Grade]] = {
    "exact_match": exact_match,
    "numeric": numeric,
    "file_state": file_state,
}


def can_grade(task: Task) -> bool:
    return all(spec["type"] in GRADERS for spec in task.graders)


def grade_all(task: Task, answer: str | None, workspace: Sandbox) -> list[Grade]:
    grades = []
    for spec in task.graders:
        if spec["type"] not in GRADERS:
            raise ValueError(f"{task.id}: no grader for {spec['type']!r}")
        grades.append(GRADERS[spec["type"]](spec, answer, workspace))
    return grades
