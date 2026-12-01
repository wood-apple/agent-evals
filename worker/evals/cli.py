from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

from evals.comparison import Comparison, compare
from evals.config import Config, Settings, load_config
from evals.experiment import Experiment, TrialResult
from evals.export import export_csv, export_json, write_csv, write_json
from evals.graders import can_grade
from evals.harnesses import HARNESSES
from evals.hashing import content_hash
from evals.judge_validation import Report, load_labels, report, validate
from evals.model import Model
from evals.runner import run_experiment
from evals.stats import paired_outcomes
from evals.store import Store
from evals.task import Task
from evals.task_loader import load_tasks

ROOT = Path(__file__).resolve().parents[2]
CONFIGS_DIR = ROOT / "configs"
DEFAULT_DB = ROOT / "results" / "main.db"
JUDGE_TEMPERATURE = 1.0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="evals")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="start or resume an experiment")
    run.add_argument("--name", required=True)
    run.add_argument(
        "--config",
        action="append",
        required=True,
        help="path to a config file, or the id of a known config",
    )
    run.add_argument("--trials", type=int, default=1)
    run.add_argument("--tasks", help="comma-separated task ids (default: all gradable)")
    run.add_argument("--concurrency", type=int, default=4)
    run.add_argument("--budget", type=float, help="stop starting trials past this USD")
    run.add_argument(
        "--judge", help="model for llm_judge tasks, e.g. groq/openai/gpt-oss-120b"
    )
    run.add_argument("--db", type=Path, default=DEFAULT_DB)
    run.add_argument(
        "--events", action="store_true", help="print progress as JSON lines"
    )

    compare_parser = commands.add_parser(
        "compare", help="compare an experiment's configs"
    )
    compare_parser.add_argument("experiment")
    compare_parser.add_argument("--a", help="baseline config id")
    compare_parser.add_argument("--b", help="candidate config id")
    compare_parser.add_argument("--json", action="store_true")
    compare_parser.add_argument("--db", type=Path, default=DEFAULT_DB)

    tasks_parser = commands.add_parser("tasks", help="list tasks")
    tasks_parser.add_argument("--json", action="store_true")

    configs_parser = commands.add_parser(
        "configs", help="list configs in configs/ and in the database"
    )
    configs_parser.add_argument("--json", action="store_true")
    configs_parser.add_argument("--db", type=Path, default=DEFAULT_DB)

    add_config = commands.add_parser("add-config", help="save a config to configs/")
    add_config.add_argument("config", help="config as JSON")
    add_config.add_argument("--name", help="file name (default: from the label)")

    export = commands.add_parser("export", help="export an experiment's trials")
    export.add_argument("experiment")
    export.add_argument("--format", choices=["csv", "json"], default="json")
    export.add_argument("--out", type=Path, help="file to write (default: stdout)")
    export.add_argument("--traces", action="store_true", help="include traces (json)")
    export.add_argument("--db", type=Path, default=DEFAULT_DB)

    judge_validate = commands.add_parser(
        "judge-validate", help="score a judge model against labelled responses"
    )
    judge_validate.add_argument("--judge", required=True)
    judge_validate.add_argument(
        "--labels", type=Path, default=ROOT / "judge-validation" / "labelled.jsonl"
    )
    judge_validate.add_argument("--concurrency", type=int, default=1)
    judge_validate.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "run":
        asyncio.run(run_command(args))
    elif args.command == "compare":
        compare_command(args)
    elif args.command == "tasks":
        tasks_command(args)
    elif args.command == "configs":
        configs_command(args)
    elif args.command == "add-config":
        add_config_command(args)
    elif args.command == "export":
        export_command(args)
    else:
        asyncio.run(judge_validate_command(args))


async def run_command(args: argparse.Namespace) -> None:
    configs = [resolve_config(value, args.db) for value in args.config]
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
    log = sys.stderr if args.events else sys.stdout

    args.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(args.db)
    for config in configs:
        store.save_config(config)
    try:
        store.get_experiment(experiment.id)
        resumed = True
    except KeyError:
        store.save_experiment(experiment)
        resumed = False
    print(f"{'resuming' if resumed else 'starting'} {experiment.id}", file=log)
    if args.events:
        emit(
            event="start",
            experiment_id=experiment.id,
            name=experiment.name,
            planned=len(tasks) * len(configs) * args.trials,
            resumed=resumed,
        )

    labels = {config.id: config.label or config.id for config in configs}

    def on_trial(result: TrialResult) -> None:
        outcome = "pass" if result.passed else result.failure_category
        if result.error:
            outcome += f": {result.error[:100]}"
        print(
            f"  {result.task_id:<28} {labels[result.config_id]:<28} {outcome}",
            file=log,
        )
        if args.events:
            emit(
                event="trial",
                trial_id=result.id,
                task_id=result.task_id,
                config_id=result.config_id,
                trial_index=result.trial_index,
                status=result.status,
                passed=result.passed,
                failure_category=result.failure_category,
                cost_usd=result.cost_usd,
            )

    summary = await run_experiment(
        store,
        experiment,
        tasks,
        configs,
        concurrency=args.concurrency,
        budget_usd=args.budget,
        judge=judge_model(args.judge) if args.judge else None,
        on_trial=on_trial,
    )
    store.close()
    print(
        f"ran {summary.ran} trials, {summary.errors} errors, "
        f"{summary.skipped_for_budget} skipped for budget, ${summary.spent_usd:.4f}",
        file=log,
    )
    if args.events:
        emit(event="done", **asdict(summary))


def emit(**event) -> None:
    print(json.dumps(event), flush=True)


def resolve_config(value: str, db: Path) -> Config:
    path = Path(value)
    if path.is_file():
        return load_config(path)
    for config, _ in file_configs(CONFIGS_DIR):
        if config.id == value:
            return config
    if db.exists():
        store = Store(db)
        try:
            return store.get_config(value)
        except KeyError:
            pass
        finally:
            store.close()
    raise SystemExit(f"no config file or config id {value!r}")


def compare_command(args: argparse.Namespace) -> None:
    store = open_store(args.db)
    try:
        experiment = store.get_experiment(args.experiment)
    except KeyError:
        raise SystemExit(f"no experiment {args.experiment} in {args.db}") from None
    config_ids = list(experiment.config_ids)
    if len(config_ids) < 2:
        raise SystemExit("need at least two configs to compare")
    unknown = [c for c in (args.a, args.b) if c and c not in config_ids]
    if unknown:
        raise SystemExit(f"configs not in this experiment: {', '.join(unknown)}")
    trials = store.get_trials(experiment.id)
    labels = {
        config_id: store.get_config(config_id).label or config_id
        for config_id in config_ids
    }
    store.close()

    if args.a or args.b:
        a = args.a or config_ids[0]
        b = args.b or next(c for c in config_ids if c != a)
        pairs = [(a, b)]
    else:
        baseline, *others = config_ids
        pairs = [(baseline, other) for other in others]

    if args.json:
        print(
            json.dumps(
                {
                    "experiment_id": experiment.id,
                    "comparisons": [
                        comparison_json(trials, a, b, labels) for a, b in pairs
                    ],
                },
                indent=2,
            )
        )
        return
    for a, b in pairs:
        try:
            print_comparison(compare(trials, a, b), labels)
        except ValueError as error:
            print(f"{labels[a]} vs {labels[b]}: {error}\n")


def comparison_json(
    trials: list[TrialResult], a: str, b: str, labels: dict[str, str]
) -> dict:
    names = {"a_id": a, "b_id": b, "a_label": labels[a], "b_label": labels[b]}
    try:
        result = compare(trials, a, b)
    except ValueError as error:
        return {**names, "error": str(error)}
    per_task = [
        {
            "task_id": task_id,
            "pairs": len(outcomes),
            "pass_rate_a": sum(x for x, _ in outcomes) / len(outcomes),
            "pass_rate_b": sum(y for _, y in outcomes) / len(outcomes),
        }
        for task_id, outcomes in paired_outcomes(trials, a, b).items()
    ]
    return {**names, **asdict(result), "verdict": result.verdict, "per_task": per_task}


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


def tasks_command(args: argparse.Namespace) -> None:
    tasks = load_tasks(ROOT / "tasks")
    if args.json:
        print(json.dumps([task_json(task) for task in tasks], indent=2))
        return
    for task in tasks:
        graders = ", ".join(spec["type"] for spec in task.graders)
        print(f"{task.id:<28} {task.category:<12} {graders}")


def task_json(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "category": task.category,
        "version": task.version,
        "sessions": list(task.sessions),
        "graders": list(task.graders),
        "timeout_s": task.timeout_s,
        "expected_tools": list(task.expected_tools),
        "fixtures": sorted(task.fixtures),
        "needs_judge": not can_grade(task) and can_grade(task, judge=True),
    }


def configs_command(args: argparse.Namespace) -> None:
    configs = known_configs(CONFIGS_DIR, args.db)
    if args.json:
        print(json.dumps(configs, indent=2))
        return
    for config in configs:
        where = config["file"] or "database"
        print(f"{config['id']}  {config['label'] or '-':<28} {where}")


def known_configs(configs_dir: Path, db: Path) -> list[dict]:
    found: dict[str, dict] = {}
    for config, path in file_configs(configs_dir):
        found.setdefault(
            config.id, {**config_json(config), "file": path.name, "saved_at": None}
        )
    if db.exists():
        store = Store(db)
        rows = store.conn.execute("select id, created_at from configs").fetchall()
        for row in rows:
            entry = found.setdefault(
                row["id"],
                {**config_json(store.get_config(row["id"])), "file": None},
            )
            entry["saved_at"] = row["created_at"]
        store.close()
    return sorted(found.values(), key=lambda c: (c["file"] is None, c["label"]))


def file_configs(configs_dir: Path) -> list[tuple[Config, Path]]:
    if not configs_dir.is_dir():
        return []
    return [(load_config(path), path) for path in sorted(configs_dir.glob("*.json"))]


def config_json(config: Config) -> dict:
    return {
        "id": config.id,
        "harness": config.harness,
        "model": config.model,
        "label": config.label,
        "settings": asdict(config.settings),
    }


def add_config_command(args: argparse.Namespace) -> None:
    try:
        data = json.loads(args.config)
        config = parse_config(data)
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise SystemExit(f"invalid config: {error}") from None
    path = save_config_file(config, CONFIGS_DIR, args.name)
    print(json.dumps({**config_json(config), "file": path.name}))


def parse_config(data: dict) -> Config:
    if not isinstance(data, dict):
        raise TypeError("expected a JSON object")
    unknown = set(data) - {"harness", "model", "label", "settings"}
    if unknown:
        raise ValueError(f"unknown keys {sorted(unknown)}")
    if data.get("harness") not in HARNESSES:
        raise ValueError(f"harness must be one of {sorted(HARNESSES)}")
    model = data.get("model")
    if not isinstance(model, str) or "/" not in model:
        raise ValueError("model must be a LiteLLM model string like provider/model")
    return Config(
        harness=data["harness"],
        model=model,
        label=str(data.get("label", "")),
        settings=Settings(**data.get("settings", {})),
    )


def save_config_file(config: Config, configs_dir: Path, name: str | None) -> Path:
    for existing, path in file_configs(configs_dir):
        if existing.id == config.id:
            return path
    stem = slug(name or config.label or f"{config.harness}-{config.model}")
    if not stem:
        raise SystemExit("can't derive a file name; pass --name")
    path = configs_dir / f"{stem}.json"
    if path.exists():
        raise SystemExit(f"{path.name} already exists with a different config")
    body = {
        "harness": config.harness,
        "model": config.model,
        "label": config.label,
        "settings": {
            key: list(value) if isinstance(value, tuple) else value
            for key, value in asdict(config.settings).items()
        },
    }
    configs_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=2) + "\n")
    return path


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def export_command(args: argparse.Namespace) -> None:
    store = open_store(args.db)
    try:
        store.get_experiment(args.experiment)
    except KeyError:
        raise SystemExit(f"no experiment {args.experiment} in {args.db}") from None
    if args.out and args.format == "csv":
        export_csv(store, args.experiment, args.out)
    elif args.out:
        export_json(store, args.experiment, args.out, include_traces=args.traces)
    elif args.format == "csv":
        write_csv(store, args.experiment, sys.stdout)
    else:
        write_json(store, args.experiment, sys.stdout, include_traces=args.traces)
    store.close()


def open_store(db: Path) -> Store:
    if not db.exists():
        raise SystemExit(f"no database at {db}")
    return Store(db)


async def judge_validate_command(args: argparse.Namespace) -> None:
    labels = load_labels(args.labels)
    tasks = {task.id: task for task in load_tasks(ROOT / "tasks")}
    unknown = sorted({label.task_id for label in labels} - tasks.keys())
    if unknown:
        raise SystemExit(f"labels refer to unknown tasks: {', '.join(unknown)}")
    judge = judge_model(args.judge)
    verdicts = await validate(labels, tasks, judge, args.concurrency)
    try:
        result = report(verdicts)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    if args.json:
        print(json.dumps(report_json(result, args.judge), indent=2))
    else:
        print_report(result)


def report_json(result: Report, judge: str) -> dict:
    return {
        "judge": judge,
        "labels": len(result.verdicts),
        "agreement": result.agreement,
        "kappa": result.kappa,
        "too_strict": result.too_strict,
        "too_lenient": result.too_lenient,
        "errors": result.errors,
        "cost_usd": result.cost,
        "verdicts": [
            {
                "id": v.label.id,
                "task_id": v.label.task_id,
                "expected": v.label.expected,
                "passed": v.passed,
                "detail": v.detail,
                "response": v.label.response,
            }
            for v in result.verdicts
        ],
    }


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
            print(
                f"skipping tasks we can't grade yet: {', '.join(skipped)}",
                file=sys.stderr,
            )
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
