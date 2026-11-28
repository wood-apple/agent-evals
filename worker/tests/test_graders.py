import pytest

from evals.graders import exact_match, final_answer, numeric


@pytest.mark.parametrize(
    "reply",
    ["ANSWER: 60", "Done.\n**ANSWER:** 60", "ANSWER: 59\nWait, recount.\nANSWER: 60"],
)
def test_final_answer_reads_the_last_answer_line(reply):
    assert final_answer(reply) == "60"


def test_no_answer_line():
    assert final_answer("I think it's 60.") is None
    assert final_answer(None) is None


def test_exact_match_applies_normalize_to_both_sides():
    spec = {"expected": "db-stg-7:6432", "normalize": ["trim", "strip_quotes", "lower"]}

    assert exact_match(spec, 'ANSWER: "DB-STG-7:6432"', None).passed


def test_exact_match_explains_a_mismatch():
    grade = exact_match({"expected": "60"}, "ANSWER: 61", None)

    assert not grade.passed
    assert grade.detail == "expected '60', got '61'"


def test_unknown_normalize_step_fails_loudly():
    with pytest.raises(ValueError, match="lowercase"):
        exact_match({"expected": "x", "normalize": ["lowercase"]}, "ANSWER: x", None)


@pytest.mark.parametrize(
    ("reply", "passed"),
    [("ANSWER: 9340.07", True), ("ANSWER: $9,340.07", True), ("ANSWER: 9340.1", False)],
)
def test_numeric_tolerance(reply, passed):
    spec = {"expected": 9340.07, "tolerance": 0.011}

    assert numeric(spec, reply, None).passed is passed


def test_numeric_needs_a_number():
    grade = numeric({"expected": 3}, "ANSWER: three", None)

    assert not grade.passed
    assert grade.detail == "no number in 'three'"
