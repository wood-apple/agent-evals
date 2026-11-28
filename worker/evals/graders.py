from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from evals.sandbox import Sandbox

NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")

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
