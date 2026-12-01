import csv
import io
import json

import pytest

from evals import cli
from evals.config import Config, Settings
from evals.experiment import Experiment, TrialResult, TrialTrace
from evals.runner import RunSummary
from evals.store import Store

A = Config(harness="baseline", model="p/a", label="model a")
B = Config(harness="baseline", model="p/b", label="model b")


@pytest.fixture
def configs_dir(tmp_path, monkeypatch):
    directory = tmp_path / "configs"
    directory.mkdir()
    monkeypatch.setattr(cli, "CONFIGS_DIR", directory)
    return directory


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "evals.db"
    store = Store(path)
    store.save_config(A)
    store.save_config(B)
    store.save_experiment(
        Experiment(
            id="exp1",
            name="demo",
            task_ids=("t1", "t2"),
            config_ids=(A.id, B.id),
            n_trials=2,
        )
    )
    outcomes = {("t1", 0): (False, True), ("t1", 1): (False, True)}
    outcomes |= {("t2", 0): (True, True), ("t2", 1): (False, False)}
    for (task_id, index), passes in outcomes.items():
        for config, passed in zip((A, B), passes, strict=True):
            store.save_trial(
                TrialResult("exp1", task_id, "v1", config.id, index, "ok", passed),
                TrialTrace(events=[], grades=[]),
            )
    store.close()
    return path


def run_cli(capsys, *argv):
    cli.main([str(arg) for arg in argv])
    return capsys.readouterr()


def test_tasks_json_lists_every_task_with_its_graders(capsys):
    tasks = json.loads(run_cli(capsys, "tasks", "--json").out)
    by_id = {task["id"]: task for task in tasks}
    sort = by_id["file-sort-names"]
    assert sort["graders"][0]["type"] == "file_state"
    assert sort["sessions"] and sort["version"]
    assert sort["needs_judge"] is False
    assert any(task["needs_judge"] for task in tasks)


def test_add_config_writes_a_file_once(capsys, configs_dir):
    body = {"harness": "baseline", "model": "p/a", "label": "Model A, fast"}
    saved = json.loads(run_cli(capsys, "add-config", json.dumps(body)).out)
    assert saved["id"] == A.id
    assert saved["file"] == "model-a-fast.json"
    written = json.loads((configs_dir / "model-a-fast.json").read_text())
    assert written["settings"]["tools"] == []

    again = json.loads(run_cli(capsys, "add-config", json.dumps(body)).out)
    assert again["file"] == "model-a-fast.json"
    assert len(list(configs_dir.iterdir())) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"harness": "magic", "model": "p/a"},
        {"harness": "baseline", "model": "nope"},
        {"harness": "baseline", "model": "p/a", "settings": {"colour": "red"}},
        {"harness": "baseline", "model": "p/a", "extra": 1},
    ],
)
def test_add_config_rejects_invalid_configs(configs_dir, body):
    with pytest.raises(SystemExit, match="invalid config"):
        cli.main(["add-config", json.dumps(body)])
    assert not list(configs_dir.iterdir())


def test_configs_merges_files_and_database(capsys, configs_dir, db):
    (configs_dir / "a.json").write_text(
        json.dumps({"harness": "baseline", "model": "p/a", "label": "model a"})
    )
    (configs_dir / "c.json").write_text(
        json.dumps({"harness": "hermes", "model": "anthropic/x", "label": "c"})
    )
    configs = json.loads(run_cli(capsys, "configs", "--json", "--db", db).out)
    by_label = {config["label"]: config for config in configs}
    assert set(by_label) == {"model a", "model b", "c"}
    assert by_label["model a"]["file"] == "a.json"
    assert by_label["model a"]["saved_at"] is not None
    assert by_label["model b"]["file"] is None
    assert by_label["c"]["saved_at"] is None
    assert by_label["c"]["settings"]["max_steps"] == Settings().max_steps


def test_compare_json(capsys, db):
    result = json.loads(run_cli(capsys, "compare", "exp1", "--json", "--db", db).out)
    [comparison] = result["comparisons"]
    assert (comparison["a_label"], comparison["b_label"]) == ("model a", "model b")
    assert (comparison["pass_rate_a"], comparison["pass_rate_b"]) == (0.25, 0.75)
    assert (comparison["only_a"], comparison["only_b"]) == (0, 2)
    assert comparison["verdict"] == "no clear difference"
    assert comparison["per_task"] == [
        {"task_id": "t1", "pairs": 2, "pass_rate_a": 0.0, "pass_rate_b": 1.0},
        {"task_id": "t2", "pairs": 2, "pass_rate_a": 0.5, "pass_rate_b": 0.5},
    ]


def test_compare_can_swap_configs(capsys, db):
    argv = ["compare", "exp1", "--json", "--db", db, "--a", B.id, "--b", A.id]
    [comparison] = json.loads(run_cli(capsys, *argv).out)["comparisons"]
    assert comparison["a_id"] == B.id
    assert comparison["diff"] == -0.5


def test_compare_rejects_configs_outside_the_experiment(db):
    with pytest.raises(SystemExit, match="not in this experiment"):
        cli.main(["compare", "exp1", "--db", str(db), "--a", "nope"])


def test_compare_reports_missing_pairs_instead_of_failing(capsys, tmp_path):
    path = tmp_path / "empty.db"
    store = Store(path)
    for config in (A, B):
        store.save_config(config)
    store.save_experiment(
        Experiment("exp2", "empty", ("t1",), (A.id, B.id), n_trials=1)
    )
    store.close()
    result = json.loads(run_cli(capsys, "compare", "exp2", "--json", "--db", path).out)
    assert "no paired ok trials" in result["comparisons"][0]["error"]


def test_export_csv_to_a_file(capsys, db, tmp_path):
    out = tmp_path / "out.csv"
    run_cli(capsys, "export", "exp1", "--format", "csv", "--out", out, "--db", db)
    rows = list(csv.DictReader(io.StringIO(out.read_text())))
    assert len(rows) == 8
    assert {row["config_label"] for row in rows} == {"model a", "model b"}


def test_export_json_to_stdout(capsys, db):
    output = run_cli(capsys, "export", "exp1", "--traces", "--db", db).out
    records = json.loads(output)
    assert len(records) == 8
    assert records[0]["trace"] == {"events": [], "grades": []}


def test_export_unknown_experiment(db):
    with pytest.raises(SystemExit, match="no experiment"):
        cli.main(["export", "nope", "--db", str(db)])


def test_run_resolves_config_ids_and_prints_events(
    capsys, configs_dir, db, monkeypatch
):
    (configs_dir / "a.json").write_text(
        json.dumps({"harness": "baseline", "model": "p/a", "label": "model a"})
    )

    async def fake_run(store, experiment, tasks, configs, on_trial, **kwargs):
        assert [c.label for c in configs] == ["model a", "model b"]
        on_trial(
            TrialResult(experiment.id, tasks[0].id, "v", configs[0].id, 0, "ok", True)
        )
        return RunSummary(ran=1, errors=0, skipped_for_budget=0, spent_usd=0.01)

    monkeypatch.setattr(cli, "run_experiment", fake_run)
    argv = ["run", "--name", "x", "--config", A.id, "--config", B.id]
    output = run_cli(
        capsys, *argv, "--tasks", "file-sort-names", "--db", db, "--events"
    )
    start, trial, done = [json.loads(line) for line in output.out.splitlines()]
    assert start["event"] == "start"
    assert start["experiment_id"].startswith("exp-")
    assert (start["planned"], start["resumed"]) == (2, False)
    assert (trial["event"], trial["passed"]) == ("trial", True)
    assert done == {
        "event": "done",
        "ran": 1,
        "errors": 0,
        "skipped_for_budget": 0,
        "spent_usd": 0.01,
    }
    assert "starting exp-" in output.err


def test_run_rejects_unknown_config(db):
    with pytest.raises(SystemExit, match="no config file or config id"):
        cli.main(["run", "--name", "x", "--config", "nope", "--db", str(db)])
