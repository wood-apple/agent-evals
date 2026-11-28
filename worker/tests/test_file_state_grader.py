import pytest

from evals.graders import file_state
from evals.sandbox import Sandbox


def run_checks(files, *checks):
    with Sandbox.create(files) as box:
        return file_state({"checks": list(checks)}, None, box)


def test_missing_file_fails():
    grade = run_checks({}, {"path": "out.txt", "equals": "hi"})

    assert not grade.passed
    assert grade.detail == "out.txt: missing"


def test_equals_ignores_a_trailing_newline():
    assert run_checks({"out.txt": "hi\n"}, {"path": "out.txt", "equals": "hi"}).passed


def test_lines_equal_rejects_blank_lines():
    check = {"path": "names.txt", "lines_equal": ["alice", "bob"]}

    assert run_checks({"names.txt": "alice\nbob\n"}, check).passed
    assert not run_checks({"names.txt": "alice\n\nbob\n"}, check).passed


def test_json_is_compared_as_data():
    check = {"path": "config.json", "json_equals": {"a": 1, "b": [2]}}

    assert run_checks({"config.json": '{ "b": [2],\n  "a": 1 }'}, check).passed
    assert (
        run_checks({"config.json": "{not json"}, check).detail
        == "config.json: not valid JSON"
    )


def test_regex_matches_whole_lines():
    check = {"path": "NOTES.md", "regex": "^## Fixes$"}

    assert run_checks({"NOTES.md": "# v1\n## Fixes\n- one\n"}, check).passed
    assert not run_checks({"NOTES.md": "# v1\n## Fixes and more\n"}, check).passed


def test_every_problem_is_reported():
    grade = run_checks(
        {"a.txt": "wrong", "b.txt": "has #755"},
        {"path": "a.txt", "equals": "right"},
        {"path": "b.txt", "not_contains": ["#755"]},
    )

    assert grade.detail == "a.txt: contents differ; b.txt: contains '#755'"


def test_unknown_check_fails_loudly():
    with pytest.raises(ValueError, match="json_equal"):
        run_checks({"a.json": "{}"}, {"path": "a.json", "json_equal": {}})
