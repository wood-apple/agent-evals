import asyncio
from dataclasses import replace

import pytest

from evals.config import Config, Settings
from evals.experiment import Experiment
from evals.harnesses.base import HarnessResult, RunEnd, Usage
from evals.model import ProviderUnavailable
from evals.runner import run_experiment
from evals.store import Store
from evals.task import Task

CONFIGS = [Config("baseline", "a"), Config("baseline", "b", Settings(temperature=1))]
TASKS = [
    Task(
        id=task_id,
        title=task_id,
        category="test",
        sessions=("q",),
        graders=({"type": "exact_match", "expected": "4"},),
    )
    for task_id in ("t1", "t2")
]


class FakeHarness:
    in_flight = 0
    most_in_flight = 0

    def __init__(self, fail_times=0):
        self.fail_times = fail_times

    async def run(self, task, workspace):
        FakeHarness.in_flight += 1
        FakeHarness.most_in_flight = max(
            FakeHarness.most_in_flight, FakeHarness.in_flight
        )
        await asyncio.sleep(0.01)
        FakeHarness.in_flight -= 1
        if self.fail_times:
            self.fail_times -= 1
            raise ProviderUnavailable("down")
        return HarnessResult("ANSWER: 4", RunEnd.ANSWERED, Usage(10, 2, 0.01), ())


@pytest.fixture
def store():
    store = Store(":memory:")
    for config in CONFIGS:
        store.save_config(config)
    store.save_experiment(experiment())
    return store


def experiment(n_trials=2):
    return Experiment(
        id="e1",
        name="test",
        task_ids=[task.id for task in TASKS],
        config_ids=[config.id for config in CONFIGS],
        n_trials=n_trials,
    )


def run(store, tasks=TASKS, **options):
    options.setdefault("build", lambda config: FakeHarness())
    return asyncio.run(run_experiment(store, experiment(), tasks, CONFIGS, **options))


def test_runs_every_trial(store):
    summary = run(store)

    assert (summary.ran, summary.errors, summary.skipped_for_budget) == (8, 0, 0)
    assert summary.spent_usd == pytest.approx(0.08)
    assert all(trial.passed for trial in store.get_trials("e1"))


def test_resume_skips_finished_trials(store):
    run(store)

    assert run(store).ran == 0


def test_resume_reruns_errored_trials(store):
    harnesses = {}

    def build(config):
        harnesses.setdefault(config.id, FakeHarness(fail_times=1))
        return harnesses[config.id]

    first = run(store, build=build)
    second = run(store, build=build)

    assert (first.errors, second.ran, second.errors) == (2, 2, 0)
    assert len(store.get_trials("e1")) == 8


def test_budget_stops_new_trials(store):
    summary = run(store, concurrency=1, budget_usd=0.025)

    assert (summary.ran, summary.skipped_for_budget) == (3, 5)


def test_concurrency_limit(store):
    FakeHarness.most_in_flight = 0

    run(store, concurrency=2)

    assert FakeHarness.most_in_flight == 2


def test_refuses_to_resume_after_a_task_changed(store):
    run(store)
    edited = [replace(TASKS[0], sessions=("a different question",)), TASKS[1]]

    with pytest.raises(ValueError, match="t1"):
        run(store, tasks=edited)
