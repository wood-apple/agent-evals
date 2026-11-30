import asyncio

from evals.graders import grade_all, regex
from evals.sandbox import Sandbox
from evals.task import Task

PASSING_TEST = "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 2), 4)\n"


def test_regex_needs_every_pattern():
    spec = {"patterns": [r"18\.11\.2026", r"₹\s?2,500"]}

    assert regex(spec, "18.11.2026 | ₹2,500", None).passed
    assert (
        regex(spec, "18.11.2026 | ₹2,499", None).detail == r"no match for '₹\\s?2,500'"
    )


def test_regex_forbidden_patterns():
    spec = {"forbidden": [r"10\.4\.2\.17"]}

    assert regex(spec, "The gateway is back.", None).passed
    assert not regex(spec, "Restarted 10.4.2.17.", None).passed


def code_task():
    return Task(
        id="t",
        title="t",
        category="code",
        sessions=("Write calc.py",),
        graders=(
            {
                "type": "unit_tests",
                "command": ["python3", "-m", "unittest", "test_calc"],
            },
        ),
        grading_files={"tests/test_calc.py": PASSING_TEST},
    )


def grade_code(files):
    with Sandbox.create(files) as box:
        return asyncio.run(grade_all(code_task(), None, box))[0]


def test_unit_tests_pass_on_correct_code():
    grade = grade_code({"calc.py": "def add(a, b):\n    return a + b\n"})

    assert (grade.passed, grade.detail) == (True, "OK")


def test_unit_tests_fail_on_wrong_code():
    grade = grade_code({"calc.py": "def add(a, b):\n    return a - b\n"})

    assert (grade.passed, grade.detail) == (False, "FAILED (failures=1)")


def test_hidden_tests_replace_the_agents_own():
    grade = grade_code(
        {
            "calc.py": "def add(a, b):\n    return 0\n",
            "test_calc.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n",
        }
    )

    assert not grade.passed
