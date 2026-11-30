from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from evals.config import Config
from evals.experiment import Experiment, TrialResult, TrialTrace, trial_id
from evals.graders import grade_all
from evals.harnesses import build_harness
from evals.harnesses.base import Harness, RunEnd
from evals.judge import JudgeError
from evals.model import Model, ProviderUnavailable
from evals.sandbox import Sandbox
from evals.store import Store
from evals.task import Task


async def run_trial(
    experiment_id: str,
    task: Task,
    config: Config,
    harness: Harness,
    trial_index: int,
    judge: Model | None = None,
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
        try:
            grades = await grade_all(task, run.answer, workspace, judge)
        except (JudgeError, ProviderUnavailable) as error:
            return result(
                status="error",
                error=f"judge: {error}",
                failure_category="judge",
                cost_usd=run.usage.cost or 0.0,
            ), TrialTrace(events=list(run.events), grades=[])

    passed = all(grade.passed for grade in grades if grade.required)
    return result(
        status="ok",
        passed=passed,
        score=sum(grade.passed for grade in grades) / len(grades),
        input_tokens=run.usage.input_tokens,
        output_tokens=run.usage.output_tokens,
        cost_usd=(run.usage.cost or 0.0) + sum(grade.cost for grade in grades),
        failure_category=None if passed else failure_category(run.end),
    ), TrialTrace(
        events=list(run.events),
        grades=[
            {
                "grader": g.grader,
                "passed": g.passed,
                "required": g.required,
                "detail": g.detail,
            }
            for g in grades
        ],
    )


def failure_category(end: RunEnd):
    if end == RunEnd.ANSWERED:
        return "wrong_answer"
    return str(end)


@dataclass(frozen=True)
class RunSummary:
    ran: int
    errors: int
    skipped_for_budget: int
    spent_usd: float


async def run_experiment(
    store: Store,
    experiment: Experiment,
    tasks: list[Task],
    configs: list[Config],
    concurrency: int = 4,
    budget_usd: float | None = None,
    build: Callable[[Config], Harness] = build_harness,
    judge: Model | None = None,
    on_trial: Callable[[TrialResult], None] = lambda result: None,
) -> RunSummary:
    check_resume_is_safe(store, experiment, tasks)
    store.clear_errored_trials(experiment_id=experiment.id)
    finished = store.finished_trial_ids(experiment_id=experiment.id)
    spent = sum(t.cost_usd for t in store.get_trials(experiment.id))
    harnesses = {config.id: build(config) for config in configs}
    plan = [
        (task, config, index)
        for index in range(experiment.n_trials)
        for task in tasks
        for config in configs
        if trial_id(experiment.id, task.id, config.id, index) not in finished
    ]
    store.set_experiment_status(experiment.id, "running")
    semaphore = asyncio.Semaphore(concurrency)
    ran = errors = skipped = 0

    async def run_one(task: Task, config: Config, index: int) -> None:
        nonlocal spent, ran, errors, skipped
        async with semaphore:
            if budget_usd is not None and spent >= budget_usd:
                skipped += 1
                return
            result, trace = await run_trial(
                experiment.id, task, config, harnesses[config.id], index, judge
            )
        store.save_trial(result, trace)
        spent += result.cost_usd
        ran += 1
        errors += result.status == "error"
        on_trial(result)

    await asyncio.gather(*(run_one(*trial) for trial in plan))
    status = "done" if errors == skipped == 0 else "partial"
    store.set_experiment_status(experiment.id, status)
    return RunSummary(
        ran=ran, errors=errors, spent_usd=spent, skipped_for_budget=skipped
    )


def check_resume_is_safe(
    store: Store, experiment: Experiment, tasks: list[Task]
) -> None:
    versions = {task.id: task.version for task in tasks}
    changed = {
        trial.task_id
        for trial in store.get_trials(experiment.id)
        if trial.task_version != versions.get(trial.task_id)
    }
    if changed:
        raise ValueError(
            f"tasks changed since this experiment started: {sorted(changed)}; "
            "start a new experiment instead of resuming"
        )
