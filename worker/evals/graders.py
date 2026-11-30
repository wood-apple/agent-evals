from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, replace

from evals.judge import JUDGE_SYSTEM, count_criteria, judge_prompt, parse_verdict
from evals.model import Model
from evals.sandbox import Sandbox, SandboxError
from evals.task import Task

NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
FILE_CHECKS = {"path", "equals", "lines_equal", "json_equals", "regex", "not_contains"}

TEST_TIMEOUT_S = 60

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
    cost: float = 0.0
    required: bool = True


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


def regex(spec: dict, answer: str | None, workspace: Sandbox) -> Grade:
    text = answer or ""
    problems = [
        f"no match for {pattern!r}"
        for pattern in spec.get("patterns", [])
        if not re.search(pattern, text)
    ]
    problems += [
        f"contains forbidden {pattern!r}"
        for pattern in spec.get("forbidden", [])
        if re.search(pattern, text)
    ]
    return Grade("regex", not problems, "; ".join(problems) or "all patterns ok")


def unit_tests(spec: dict, answer: str | None, workspace: Sandbox) -> Grade:
    try:
        result = subprocess.run(
            spec["command"],
            check=False,
            cwd=workspace.root,
            env=workspace.env(),
            capture_output=True,
            text=True,
            timeout=TEST_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return Grade("unit_tests", False, f"timed out after {TEST_TIMEOUT_S} s")
    output = (result.stdout + result.stderr).strip()
    last_line = output.splitlines()[-1] if output else "no output"
    return Grade("unit_tests", result.returncode == 0, last_line)


async def llm_judge(
    spec: dict, task: Task, answer: str | None, workspace: Sandbox, judge: Model
) -> Grade:
    target = spec.get("target", {"kind": "answer"})
    if target["kind"] == "file":
        try:
            output = workspace.read(target["path"])
        except (OSError, SandboxError):
            return Grade("llm_judge", False, f"{target['path']}: missing")
    else:
        output = answer or ""
    rubric = spec["rubric"]
    prompt = judge_prompt("\n\n".join(task.sessions), rubric, task.fixtures, output)
    reply = await judge.complete(
        [
            {"role": "system", "content": JUDGE_SYSTEM},
            {"role": "user", "content": prompt},
        ]
    )
    criteria = parse_verdict(reply.text or "", count_criteria(rubric))
    score = sum(criterion.passed for criterion in criteria)
    threshold = spec.get("pass_threshold", len(criteria))
    reasons = "; ".join(
        f"{index}. {'ok' if criterion.passed else 'FAIL'}: {criterion.reason}"
        for index, criterion in enumerate(criteria, 1)
    )
    return Grade(
        "llm_judge",
        score >= threshold,
        f"{score}/{len(criteria)}, need {threshold}. {reasons}",
        cost=reply.cost or 0.0,
    )


def as_list(value: str | list[str]) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


GRADERS: dict[str, Callable[[dict, str | None, Sandbox], Grade]] = {
    "exact_match": exact_match,
    "numeric": numeric,
    "file_state": file_state,
    "regex": regex,
    "unit_tests": unit_tests,
}


def can_grade(task: Task, judge: bool = False) -> bool:
    return all(
        spec["type"] in GRADERS or (judge and spec["type"] == "llm_judge")
        for spec in task.graders
    )


async def grade_all(
    task: Task, answer: str | None, workspace: Sandbox, judge: Model | None = None
) -> list[Grade]:
    for path, text in task.grading_files.items():
        if path.startswith("tests/"):
            workspace.write(path.removeprefix("tests/"), text)
    grades = []
    for spec in task.graders:
        if spec["type"] == "llm_judge" and judge is not None:
            grade = await llm_judge(spec, task, answer, workspace, judge)
        elif spec["type"] in GRADERS:
            grade = GRADERS[spec["type"]](spec, answer, workspace)
        else:
            raise ValueError(f"{task.id}: no grader for {spec['type']!r}")
        grades.append(replace(grade, required=spec.get("required", True)))
    return grades
