from evals import tools
from evals.sandbox import Sandbox
from evals.tools import RUN_PYTHON


def run(box, code):
    return RUN_PYTHON.run(box, {"code": code})


def test_print_outputs_with_exit_code():
    with Sandbox.create({}) as box:
        assert run(box, "print(2 + 2)") == "exit code 0\n4\n"


def test_errors_come_back_as_text():
    with Sandbox.create({}) as box:
        result = run(box, "1 / 0")

    assert result.startswith("exit code 1")
    assert "ZeroDivisionError" in result


def test_runs_inside_the_workspace():
    with Sandbox.create({"search.py": "def find():\n    return 42\n"}) as box:
        assert run(box, "import search; print(search.find())") == "exit code 0\n42\n"


def test_cannot_see_our_api_keys(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")

    with Sandbox.create({}) as box:
        result = run(box, "import os; print(os.environ.get('ANTHROPIC_API_KEY'))")
        assert result == "exit code 0\nNone\n"


def test_infinite_loops_time_out(monkeypatch):
    monkeypatch.setattr(tools, "PYTHON_TIMEOUT_S", 1)

    with Sandbox.create({}) as box:
        assert run(box, "while True: pass") == "Timed out after 1 s"


def test_long_output_is_truncated():
    with Sandbox.create({}) as box:
        result = run(box, "print('x' * 50_000)")

    assert len(result) < 11_000
    assert result.endswith("(output truncated)")
