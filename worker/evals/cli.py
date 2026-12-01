from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from evals.comparison import Comparison, compare
from evals.config import Config, load_config
from evals.experiment import Experiment, TrialResult
from evals.graders import can_grade
from evals.hashing import content_hash
from evals.judge_validation import Report, load_labels, report, validate
from evals.model import Model
from evals.runner import run_experiment
from evals.store import Store
from evals.task import Task
from evals.task_loader import load_tasks

ROOT = Path(__file__).resolve().parents[2]
JUDGE_TEMPERATURE = 1.0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="evals")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="start or resume an experiment")
    run.add_argument("--name", required=True)
    run.add_argument("--config", action="append", required=True, type=Path)
    run.add_argument("--trials", type=int, default=1)
    run.add_argument("--tasks", help="comma-separated task ids (default: all gradable)")
    run.add_argument("--concurrency", type=int, default=4)
    run.add_argument("--budget", type=float, help="stop starting trials past this USD")
    run.add_argument(
        "--judge", help="model for llm_judge tasks, e.g. groq/openai/gpt-oss-120b"
    )
    run.add_argument("--db", type=Path, default=ROOT / "results" / "main.db")

    compare_parser = commands.add_parser(
        "compare", help="compare an experiment's configs"
    )
    compare_parser.add_argument("experiment")
    compare_parser.add_argument("--db", type=Path, default=ROOT / "results" / "main.db")

    judge_validate = commands.add_parser(
        "judge-validate", help="score a judge model against labelled responses"
    )
    judge_validate.add_argument("--judge", required=True)
    judge_validate.add_argument(
        "--labels", type=Path, default=ROOT / "judge-validation" / "labelled.jsonl"
    )
    judge_validate.add_argument("--concurrency", type=int, default=1)

    args = parser.parse_args(argv)
    if args.command == "run":
        asyncio.run(run_command(args))
    elif args.command == "compare":
        compare_command(args)
    else:
        asyncio.run(judge_validate_command(args))


async def run_command(args: argparse.Namespace) -> None:
    configs = [load_config(path) for path in args.config]
    if len({config.id for config in configs}) < len(configs):
        raise SystemExit("two of the configs are identical")
    tasks = select_tasks(args.tasks, judge=args.judge is not None)
    experiment = Experiment(
        id=experiment_id(tasks, configs, args.trials, args.judge),
        name=args.name,
        task_ids=[task.id for task in tasks],
        config_ids=[config.id for config in configs],
        n_trials=args.trials,
    )

    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(args.db)
    for config in configs:
        store.save_config(config)
    try:
        store.get_experiment(experiment.id)
        print(f"resuming {experiment.id}")
    except KeyError:
        store.save_experiment(experiment)
        print(f"starting {experiment.id}")

    labels = {config.id: config.label or config.id for config in configs}

    def print_trial(result: TrialResult) -> None:
        outcome = "pass" if result.passed else result.failure_category
        if result.error:
            outcome += f": {result.error[:100]}"
        print(f"  {result.task_id:<28} {labels[result.config_id]:<28} {outcome}")

    summary = await run_experiment(
        store,
        experiment,
        tasks,
        configs,
        concurrency=args.concurrency,
        budget_usd=args.budget,
        judge=judge_model(args.judge) if args.judge else None,
        on_trial=print_trial,
    )
    store.close()
    print(
        f"ran {summary.ran} trials, {summary.errors} errors, "
        f"{summary.skipped_for_budget} skipped for budget, ${summary.spent_usd:.4f}"
    )


def compare_command(args: argparse.Namespace) -> None:
    if not args.db.exists():
        raise SystemExit(f"no database at {args.db}")
    store = Store(args.db)
    try:
        experiment = store.get_experiment(args.experiment)
    except KeyError:
        raise SystemExit(f"no experiment {args.experiment} in {args.db}") from None
    if len(experiment.config_ids) < 2:
        raise SystemExit("need at least two configs to compare")
    trials = store.get_trials(experiment.id)
    labels = {
        config_id: store.get_config(config_id).label or config_id
        for config_id in experiment.config_ids
    }
    store.close()

    baseline, *others = experiment.config_ids
    for other in others:
        print_comparison(compare(trials, baseline, other), labels)


def print_comparison(result: Comparison, labels: dict[str, str]) -> None:
    print(f"A  {labels[result.a_id]:<28} {result.pass_rate_a:.1%}")
    print(f"B  {labels[result.b_id]:<28} {result.pass_rate_b:.1%}")
    print(
        f"diff {result.diff * 100:+.1f} pp  "
        f"95% CI [{result.ci_low * 100:+.1f}, {result.ci_high * 100:+.1f}]"
    )
    print(
        f"only A {result.only_a} · only B {result.only_b} · "
        f"McNemar p = {result.p_value:.3g}"
    )
    print(f"verdict: {result.verdict}  ({result.tasks} tasks, {result.pairs} pairs)")
    print()


async def judge_validate_command(args: argparse.Namespace) -> None:
    labels = load_labels(args.labels)
    tasks = {task.id: task for task in load_tasks(ROOT / "tasks")}
    unknown = sorted({label.task_id for label in labels} - tasks.keys())
    if unknown:
        raise SystemExit(f"labels refer to unknown tasks: {', '.join(unknown)}")
    judge = judge_model(args.judge)
    verdicts = await validate(labels, tasks, judge, args.concurrency)
    try:
        print_report(report(verdicts))
    except ValueError as error:
        raise SystemExit(str(error)) from None


def print_report(result: Report) -> None:
    for verdict in result.verdicts:
        if verdict.passed == verdict.label.expected:
            continue
        if verdict.passed is None:
            outcome = "judge error"
        else:
            outcome = "too lenient" if verdict.passed else "too strict"
        print(f"{verdict.label.id:<16} {outcome:<12} {verdict.detail[:300]}")
    scored = len(result.verdicts) - result.errors
    print(
        f"\nagreement {result.agreement:.1%} on {scored} labels  "
        f"kappa {result.kappa:.2f}"
    )
    print(
        f"too strict {result.too_strict} · too lenient {result.too_lenient} · "
        f"judge errors {result.errors} · ${result.cost:.4f}"
    )


def judge_model(name: str) -> Model:
    return Model(name, temperature=JUDGE_TEMPERATURE, max_tokens=8000)


def select_tasks(ids: str | None, judge: bool = False) -> list[Task]:
    tasks = load_tasks(ROOT / "tasks")
    if ids is None:
        skipped = [task.id for task in tasks if not can_grade(task, judge)]
        if skipped:
            print(f"skipping tasks we can't grade yet: {', '.join(skipped)}")
        return [task for task in tasks if can_grade(task, judge)]
    wanted = ids.split(",")
    by_id = {task.id: task for task in tasks}
    unknown = [task_id for task_id in wanted if task_id not in by_id]
    if unknown:
        raise SystemExit(f"unknown tasks: {', '.join(unknown)}")
    ungradable = [task_id for task_id in wanted if not can_grade(by_id[task_id], judge)]
    if ungradable:
        raise SystemExit(f"can't grade these tasks yet: {', '.join(ungradable)}")
    return [by_id[task_id] for task_id in wanted]


def experiment_id(
    tasks: list[Task], configs: list[Config], n_trials: int, judge: str | None = None
) -> str:
    payload = {
        "tasks": {task.id: task.version for task in tasks},
        "configs": [config.id for config in configs],
        "n_trials": n_trials,
    }
    if judge:
        payload["judge"] = judge
    return "exp-" + content_hash(payload)
