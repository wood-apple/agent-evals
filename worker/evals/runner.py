from __future__ import annotations

import asyncio
import json
import time

from evals.config import Config
from evals.experiment import TrialResult, TrialTrace
from evals.graders import grade_all
from evals.harnesses.base import Harness, RunEnd
from evals.model import ProviderUnavailable
from evals.sandbox import Sandbox
from evals.task import Task


async def run_trial(
    experiment_id: str, task: Task, config: Config, harness: Harness, trial_index: int
) -> tuple[TrialResult, TrialTrace]:
    started = time.monotonic()

    no_trace = TrialTrace(events=[], grades=[])

    def result(**fields) -> TrialResult:
        return TrialResult(
            experiment_id=experiment_id,
            task_id=task.id,
            task_version=task.version,
            config_id=config.id,
            trial_index=trial_index,
            latency_ms=round((time.monotonic() - started) * 1000),
            **fields,
        )

    with Sandbox.create(task.fixtures) as workspace:
        try:
            run = await asyncio.wait_for(
                harness.run(task, workspace), timeout=task.timeout_s
            )
        except TimeoutError:
            return result(
                status="ok", passed=False, score=0.0, failure_category="timeout"
            ), no_trace
        except json.JSONDecodeError as error:
            return result(
                status="ok",
                passed=False,
                score=0.0,
                error=f"malformed tool call: {error}",
                failure_category="malformed_tool_call",
            ), no_trace
        except ProviderUnavailable as error:
            return result(
                status="error", error=str(error), failure_category="provider"
            ), no_trace
        except Exception as error:  # noqa: BLE001
            return result(
                status="error", error=repr(error), failure_category="crash"
            ), no_trace
        grades = grade_all(task, run.answer, workspace)

    passed = all(grade.passed for grade in grades)
    return result(
        status="ok",
        passed=passed,
        score=sum(grade.passed for grade in grades) / len(grades),
        input_tokens=run.usage.input_tokens,
        output_tokens=run.usage.output_tokens,
        cost_usd=run.usage.cost or 0.0,
        failure_category=None if passed else failure_category(run.end),
    ), TrialTrace(
        events=list(run.events),
        grades=[
            {"grader": g.grader, "passed": g.passed, "detail": g.detail} for g in grades
        ],
    )


def failure_category(end: RunEnd):
    if end == RunEnd.ANSWERED:
        return "wrong_answer"
    return str(end)
