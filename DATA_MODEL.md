# Data model (Python worker)

The worker in `worker/evals/` does all the evaluation work: it loads tasks and configs, runs agents, grades them, stores results and compares configs. The API and UI only read what it stores (and start it as a subprocess). This document covers every class in the worker, how they connect, and the SQLite schema behind them.

## The core nouns

| Thing | Class | Identity | Where it lives |
|---|---|---|---|
| Task | `Task` (`task.py`) | `id` (folder name); `version` = hash of its content | `tasks/<id>/` |
| Config | `Config` + `Settings` (`config.py`) | `id` = hash of harness, model and settings | `configs/*.json`, `configs` table |
| Experiment | `Experiment` (`experiment.py`) | `id` = hash of task versions, config ids, N, judge | `experiments` table |
| Trial | `TrialResult` (`experiment.py`) | `id` = hash of experiment, task, config, trial index | `trials` table |
| Trace | `TrialTrace` (`experiment.py`) | same id as its trial | `traces` table |

Every id is a **content hash**: `content_hash()` in `hashing.py` serialises a dict as canonical JSON (sorted keys, no spaces) and keeps the first 12 hex characters of its SHA-256. The same content always gets the same id, and any change gets a new one. That gives reproducibility (a config id names exactly one set of settings) and safe resume (a trial id is known before the trial runs).

```mermaid
classDiagram
    direction LR
    class Task {
      id, title, category
      sessions: tuple~str~
      graders: tuple~dict~
      timeout_s, expected_tools
      fixtures: dict path→text
      grading_files: dict path→text
      version()
    }
    class Settings {
      temperature, max_steps, max_tokens
      thinking, memory, fresh_workspace
      skills: tuple, tools: tuple
    }
    class Config {
      harness, model
      settings: Settings
      label
      id()
    }
    class Experiment {
      id, name
      task_ids, config_ids
      n_trials, seed
    }
    class TrialResult {
      experiment_id, task_id, task_version
      config_id, trial_index
      status, passed, score
      input_tokens, output_tokens, cost_usd, latency_ms
      error, failure_category
      id()
    }
    class TrialTrace {
      events: list~dict~
      grades: list~dict~
    }
    Config *-- Settings
    Experiment "1" --> "*" Task : task_ids
    Experiment "1" --> "2..*" Config : config_ids
    Experiment "1" --> "*" TrialResult
    TrialResult --> Task : task_id + task_version
    TrialResult --> Config : config_id
    TrialResult "1" -- "1" TrialTrace
```

## Tasks

**`Task`** (frozen dataclass, `task.py`)

| Field | Meaning |
|---|---|
| `id`, `title`, `category` | Identity and grouping (coding, data, reasoning, files, writing, memory, skill) |
| `sessions` | One prompt per session. More than one makes a multi-session task, used to test memory |
| `graders` | Grader specs as plain dicts, e.g. `{"type": "exact_match", "expected": "60"}` |
| `timeout_s` | Wall-clock limit for the whole trial (default 300) |
| `expected_tools` | Tools the task is designed around (informational) |
| `fixtures` | Files copied into the workspace before the trial, `path → text` |
| `grading_files` | Hidden files (`tests/…`, `reference/…`), never visible to the agent |

`version` hashes everything except `id`, `title` and `category`. Editing a prompt, a grader, a fixture or a hidden test changes the version; renaming a task's title doesn't.

**Loading** (`task_loader.py`): `load_tasks(root)` reads every `tasks/<id>/task.json`, checks the required keys (`id`, `title`, `category`, `sessions`, `graders`) and that the id matches the folder, and reads `fixtures/`, `tests/` and `reference/` into memory. Errors name the file (`TaskLoadError`).

## Configs

**`Settings`** (frozen dataclass, `config.py`)

| Field | Default | Meaning |
|---|---|---|
| `temperature` | 0.0 | Sampling temperature (stored as float so `1` and `1.0` give the same id) |
| `max_steps` | 10 | Model calls per session before the run ends as `max_steps` |
| `max_tokens` | 4000 | Output tokens per model call |
| `thinking` | `None` | Reasoning on/off for models that support the switch (Ollama) |
| `memory` | False | Whether a later session can see earlier ones |
| `skills` | `()` | Skill names the agent may load (sorted) |
| `tools` | `()` | Tool names the agent gets (sorted) |
| `fresh_workspace` | False | Reset the workspace to the fixtures between sessions |

Lists are stored as sorted tuples so `["b", "a"]` and `["a", "b"]` give the same id. A bare string for `skills` or `tools` is rejected, because `tuple("read_file")` would silently become letters.

**`Config`**: `harness`, `model` (a LiteLLM model name such as `anthropic/claude-haiku-5-5`), `settings`, and `label`. `label` is for people and is left out of the id, so renaming a config doesn't create a new one.

`Config.id` hashes harness, model and settings. Settings added after configs were already in use are listed in `ADDED_SETTINGS` and are left out of the hash while they're at their default, so adding a setting doesn't change the id of every existing config.

`load_config(path)` reads a config file.

## Experiments, trials and traces

**`Experiment`** (`experiment.py`): `id`, `name`, `task_ids` (sorted), `config_ids` (in order; the first is the comparison baseline), `n_trials`, `seed`. Its id is computed in the CLI from the task versions, the config ids, `n_trials` and the judge model, so:
- running the same command twice resumes the same experiment;
- changing any task, config, N or judge starts a new experiment instead of mixing results.

**`TrialResult`**: one row per (task, config, trial index).

| Field | Meaning |
|---|---|
| `status` | `ok` (the agent ran and was graded) or `error` (infrastructure failed; excluded from statistics and retried on resume) |
| `passed`, `score` | Pass if every required grader passed; score = fraction of graders passed |
| `input_tokens`, `output_tokens`, `cost_usd`, `latency_ms` | Usage for the trial; `cost_usd` includes the judge's cost |
| `error` | The error message for `error` trials |
| `failure_category` | Why it didn't pass (below) |
| `task_version` | The task version the trial ran against |

`failure_category` values:

| Value | Status | Meaning |
|---|---|---|
| `wrong_answer` | ok | The agent answered; the graders said no |
| `max_steps` | ok | The agent ran out of steps |
| `truncated` | ok | The model hit its output token limit |
| `timeout` | ok | The trial hit the task's `timeout_s` |
| `malformed_tool_call` | ok | The model produced tool-call arguments that weren't valid JSON |
| `provider` | error | The model provider stayed unavailable after retries |
| `judge` | error | The judge failed or returned an unreadable verdict |
| `crash` | error | Anything else (a harness bug, a missing binary) |

The split matters for statistics: `ok` failures count against the config, `error` trials don't count at all.

**`TrialTrace`**: `events` (the trajectory) and `grades` (one entry per grader: `grader`, `passed`, `required`, `detail`). Kept in a separate table so listing trials never loads megabytes of trajectories.

Trace event shapes (both harnesses emit the same ones, so the UI shows them the same way):

| `type` | Fields | Emitted by |
|---|---|---|
| `session` | `index`, `prompt` | both |
| `workspace_reset` | `index` | both, when `fresh_workspace` is on |
| `model` | `text`, `reasoning`, `tool_calls` (`id`, `name`, `arguments`); baseline also `stop_reason`, tokens, `cost` | both |
| `tool` | `name`, `arguments`, `result` | both |
| `hermes_usage` | Hermes's usage report for the session (tokens, cache tokens, `completed`, `session_id`, …) | Hermes |

Skill loads show up as a `load_skill` (baseline) or `skill_view` (Hermes) tool call; memory reads and writes as Hermes's `memory` and `session_search` tool calls.

## Harnesses and the model adapter

```mermaid
classDiagram
    direction LR
    class Harness {
      <<Protocol>>
      run(task, workspace) HarnessResult
    }
    class BaselineHarness {
      model: Model
      tools: dict~str, Tool~
      system_prompt
    }
    class HermesHarness {
      binary, provider, model
      toolsets, skills
    }
    class HarnessResult {
      answer: str | None
      end: RunEnd
      usage: Usage
      events: tuple~dict~
    }
    class Usage {
      input_tokens, output_tokens
      cost: float | None
    }
    class Model {
      name, temperature, max_tokens
      thinking, max_attempts, retry_delay
      complete(messages, tools) ModelReply
    }
    class ModelReply {
      text, tool_calls, reasoning
      input_tokens, output_tokens
      cost, stop_reason
    }
    Harness <|.. BaselineHarness
    Harness <|.. HermesHarness
    Harness ..> HarnessResult
    HarnessResult *-- Usage
    BaselineHarness --> Model
    Model ..> ModelReply
    ModelReply *-- ToolCall
```

**`Harness`** (`harnesses/base.py`) is a `Protocol` with one method, `async run(task, workspace) -> HarnessResult`. The registry in `harnesses/__init__.py` maps a config's `harness` string to a class; `build_harness(config)` builds one per config per experiment.

**`HarnessResult`**: `answer` (the last session's final reply), `end` (`RunEnd`: `answered`, `max_steps`, `truncated`), `usage` (`Usage`), `events` (the trace).

**`Usage`**: tokens and cost. `cost=None` means unknown (the model isn't in the price table), and adding anything to an unknown cost keeps it unknown, so a missing price is never silently counted as $0.

**`BaselineHarness`** (`harnesses/baseline.py`): a plain tool-calling loop. For each session, call the model; if it asks for tools, run them in the sandbox and loop; if it answers, the session is done. Memory on keeps the message history across sessions; memory off starts each session with only the system prompt. Skills use progressive disclosure: the system prompt lists skill names and descriptions, and a `load_skill` tool returns a skill's full text.

**`HermesHarness`** (`harnesses/hermes.py`): runs `hermes -z <prompt>` (one-shot mode) as a subprocess per session, with:
- a private `HERMES_HOME` (a temp directory): per session when memory is off, per trial when memory is on;
- `HERMES_BUNDLED_SKILLS` pointing at an empty folder, and only the configured skills copied into the home;
- the config's tools mapped onto Hermes toolsets (`read_file`/`write_file`/`list_files` → `file`, `run_python` → `terminal`), plus `skills`, `memory` and `session_search` when those are on;
- only the one API key it needs in its environment.

After each session it reads Hermes's usage file (tokens, completion) and the session's messages from Hermes's `state.db` (the trajectory), prices the tokens with LiteLLM, and kills any Hermes process still using that home.

**`Model`** (`model.py`): the only place that talks to model providers, through LiteLLM. `complete(messages, tools)` returns a `ModelReply` (`text`, `tool_calls` as `ToolCall(id, name, arguments)`, `reasoning`, tokens, `cost`, `stop_reason` as `StopReason`). It retries rate limits, 503s, 500s and dropped connections with exponential backoff and jitter (5 attempts by default), then raises `ProviderUnavailable`. Unsupported parameters fail loudly instead of being dropped.

## Tools, skills and the sandbox

**`Sandbox`** (`sandbox.py`): a temporary directory per trial. `create(fixtures)` seeds it; `read`, `write`, `files` work on paths inside it, and `resolve` rejects any path (including through a symlink) that leaves it. `reset(fixtures)` wipes it back to the fixtures (used by `fresh_workspace`). `env()` gives subprocesses a minimal environment with `HOME` set to the sandbox.

**`Tool`** (`tools.py`): `name`, `description`, JSON-schema `parameters`, and a `run(sandbox, args) -> str` function. Built-in tools: `read_file`, `write_file`, `list_files`, `run_python` (runs a script in the sandbox with a timeout). `select_tools(names)` picks a config's tools; `call_tool` runs one and turns exceptions into an error string the model can read.

**`Skill`** (`skills.py`): `name`, `description` and `body`, parsed from a `SKILL.md` with a small front-matter header. `skill_catalog` renders the list for the system prompt; `load_skill_tool` builds the `load_skill` tool.

## Grading

**Grader functions** (`graders.py`) take a grader spec, the final answer and the workspace, and return a **`Grade`** (`grader`, `passed`, `detail`, `cost`, `required`).

| Type | Checks |
|---|---|
| `exact_match` | The last `ANSWER: …` line of the final reply equals the expected text after normalisation (trim by default) |
| `numeric` | The number on the `ANSWER: …` line is within a tolerance of the expected value |
| `regex` | Required patterns match and forbidden ones don't |
| `file_state` | Files in the workspace exist, contain or don't contain text, match regexes, or equal JSON |
| `unit_tests` | Hidden tests are copied in and run against the agent's code |
| `llm_judge` | A judge model checks each rubric item (see `judge.py`) |

`grade_all(task, answer, workspace, judge)` copies hidden tests into the workspace, runs every grader, and marks each grade `required` or not. A trial passes if every required grade passed. `can_grade(task, judge)` says whether a task can be graded with or without a judge.

**Judge** (`judge.py`): `judge_prompt` builds the prompt (task, fixtures, rubric, the output fenced in `<output>`); `parse_verdict` turns the reply into one `Criterion(passed, reason)` per rubric item and raises `JudgeError` if it can't.

**Judge validation** (`judge_validation.py`): `Label` (`id`, `task_id`, `response`, `expected`) from `judge-validation/labelled.jsonl`; `Verdict` (a label plus what the judge said); `Report` (agreement, Cohen's κ, too strict, too lenient, errors, cost). `validate` runs the real `llm_judge` grader on every label.

## Running

**`runner.py`**
- `run_trial` creates a sandbox, runs the harness under the task's timeout, grades the result, and turns every outcome into a `TrialResult` + `TrialTrace`. Exceptions become `error` trials with a category; they never crash the experiment.
- `run_experiment` refuses to resume if a task changed, deletes errored trials, skips finished ones, builds one harness per config, and runs the rest concurrently (an `asyncio.Semaphore`) under an optional budget. Each trial is saved as soon as it finishes. Returns a **`RunSummary`** (`ran`, `errors`, `skipped_for_budget`, `spent_usd`).

## Comparing

**`stats.py`**
- `paired_outcomes(trials, a, b)` pairs A's and B's `ok` trials by (task, trial index), grouped by task.
- `bootstrap_ci` resamples *tasks* (not trials) 10,000 times with a fixed seed and returns the 95% interval of the mean B − A difference.
- `mcnemar` counts pairs where only A passed and only B passed and returns an exact two-sided binomial p-value.

**`Comparison`** (`comparison.py`): pass rates, difference, CI, McNemar counts and p-value. Its `verdict` is "B is better" if the CI is entirely above 0, "A is better" if entirely below, otherwise "no clear difference".

## Storage

**`Store`** (`store.py`) wraps one SQLite file in WAL mode (so the API can read while a run writes) with foreign keys on. It saves and reads configs, experiments, trials and traces, and supports resume through `finished_trial_ids` and `clear_errored_trials`.

```sql
configs     (id PK, harness, model, settings JSON, label, created_at)
experiments (id PK, name, task_ids JSON, config_ids JSON, n_trials, seed, status, created_at)
trials      (id PK, experiment_id FK, task_id, task_version, config_id FK, trial_index,
             status, passed, score, input_tokens, output_tokens, cost_usd, latency_ms,
             error, failure_category, finished_at,
             UNIQUE(experiment_id, task_id, config_id, trial_index))
traces      (trial_id PK FK → trials.id, events JSON, grades JSON)
```

- A trial and its trace are written in one transaction with `insert or ignore`, so a crash mid-write leaves neither, and a duplicate write is a no-op.
- `experiments.status` is `running`, `done`, or `partial` (some trials errored or were skipped for budget).
- Tasks aren't stored; trials carry `task_version`, and the task files are the source of truth.

**Export** (`export.py`): `write_json` / `write_csv` produce one record per trial (with config label and settings flattened in for CSV), optionally with traces.

## CLI

`cli.py` is the entry point (`evals`) used by people and by the API: `run`, `compare`, `tasks`, `configs`, `add-config`, `export`, `judge-validate`. With `--json` / `--events` it prints machine-readable output for the API.

## How it fits together

```mermaid
flowchart LR
    T[tasks/*] -->|load_tasks| R
    C[configs/*.json] -->|load_config| R
    R[run_experiment] -->|build_harness| H[Harness]
    H -->|Model.complete| L[LiteLLM → providers]
    H -->|subprocess| HE[hermes -z]
    R -->|run_trial| S[Sandbox]
    R -->|grade_all| G[graders + judge]
    R -->|save_trial| DB[(SQLite)]
    DB -->|get_trials| CMP[compare → Comparison]
    DB --> API[NestJS API] --> UI[React UI]
```
