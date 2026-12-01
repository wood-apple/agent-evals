# Agent Evals

A platform for answering one question with evidence: **when you change an agent's harness, model or settings, did it get better, worse, or stay the same, and how sure are we?**

It runs a task set under two or more configs (harness × model × settings), repeats every task N times, grades each trial with deterministic checks or a validated LLM judge, and compares configs with a paired bootstrap confidence interval and McNemar's test. Every trial keeps its full trajectory, so you can see why it passed or failed.

- Harnesses: [Hermes Agent](https://github.com/NousResearch/hermes-agent) and a plain tool-calling baseline.
- Models: anything LiteLLM can reach. Used here: Claude Haiku 5.5 and Sonnet 5.5 (Anthropic), qwen3:8b (open weights, local through Ollama), gpt-oss-120b (Groq).
- 25 sample tasks across coding, data, files, writing, memory and skills, graded by exact match, numeric, regex, file-state checks, unit tests and an LLM judge.

| Document | What's in it |
|---|---|
| [DESIGN.md](DESIGN.md) | Architecture, adapters, isolation, graders and judge validation, statistics, known limits, cost, assumptions |
| [DATA_MODEL.md](DATA_MODEL.md) | The Python worker: every class, how they connect, the SQLite schema |
| [EXPERIMENTS.md](EXPERIMENTS.md) | Every experiment we ran, what it showed, and which ones were flawed and rerun |

I'm familiar with React, so the UI is React + TypeScript rather than Vue. Happy to redo it in Vue if needed.

## Quick start (Docker)

```bash
cp .env.example .env      # add ANTHROPIC_API_KEY at least
docker compose up --build
```

Open http://localhost:3000. Results are written to `./results/main.db` on the host, and configs to `./configs`, so both survive container rebuilds.

Ollama models are reached at `host.docker.internal:11434`, so run `ollama serve` on the host if you want local models.

## Local development

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 22, and Hermes Agent on your `PATH` if you want to run the Hermes harness.

```bash
cp .env.example .env
npm run setup             # npm ci for api and ui, uv sync for the worker
npm run dev               # API on :3000, UI on :5173 (proxies /api)
npm test                  # API, UI and worker tests
```

The worker can be used on its own from the command line:

```bash
cd worker
uv run evals tasks                                   # list the task set
uv run evals run --name "skills off vs on" \
  --config ../configs/haiku-fresh-memory.json \
  --config ../configs/haiku-fresh-memory-skills.json \
  --trials 3 --budget 2 --judge anthropic/claude-sonnet-5-5
uv run evals compare <experiment-id>                 # CI, McNemar, verdict
uv run evals export <experiment-id> --format csv --out results.csv
uv run evals judge-validate --judge anthropic/claude-sonnet-5-5
```

Running the same `run` command again resumes the experiment: finished trials are kept, errored ones are retried. If a task changed since the experiment started, the worker refuses to resume and asks you to start a new experiment.

## Environment

| Variable | Used for |
|---|---|
| `ANTHROPIC_API_KEY` | Claude models (agents and the judge) |
| `GROQ_API_KEY` | Groq models (optional) |
| `GEMINI_API_KEY` | Gemini models (optional) |
| `OLLAMA_API_BASE` | Local Ollama server, default `http://localhost:11434` |
| `EVALS_DB` | API: database path, default `results/main.db` |
| `PORT` | API port, default 3000 |

## Adding a task

A task is a folder under `tasks/` named after its id:

```
tasks/my-task/
  task.json        # required
  fixtures/        # copied into the agent's workspace before the trial
  reference/       # gold answers, never shown to the agent
  tests/           # hidden unit tests, copied in only at grading time
```

```json
{
  "id": "my-task",
  "title": "Count weekdays in a range",
  "category": "reasoning",
  "sessions": [{ "prompt": "How many weekdays are there between ...? End your reply with a line of the form `ANSWER: <answer>`." }],
  "graders": [{ "type": "exact_match", "expected": "60" }],
  "timeout_s": 300
}
```

- More than one entry in `sessions` makes it a multi-session task. That's how memory is tested: session 1 gives a fact, session 2 needs it.
- `exact_match` and `numeric` read the last `ANSWER: …` line of the final reply, so ask for one in the prompt. That keeps grading strict without punishing an agent for explaining its work.
- Grader types: `exact_match`, `numeric`, `regex`, `file_state`, `unit_tests`, `llm_judge`. Look at an existing task of each kind in `tasks/` for the exact fields. A grader with `"required": false` is reported but doesn't decide pass/fail.
- An `llm_judge` grader takes a numbered `rubric`. The task passes only if every item passes. Judged tasks run only when an experiment is started with `--judge`.
- Check it: `uv run evals tasks` lists it, and `uv run pytest tests/test_task_references.py` runs every grader against the task's reference answer.

A task's version is a hash of its prompts, graders, fixtures and hidden files. Edit any of them and results from before the edit can't be mixed with results after it.

## Adding a model

Nothing to write if LiteLLM supports it: use the LiteLLM model name in a config.

```json
{
  "harness": "baseline",
  "model": "groq/openai/gpt-oss-120b",
  "label": "gpt-oss 120b",
  "settings": { "temperature": 0, "tools": ["read_file", "write_file", "list_files", "run_python"] }
}
```

Put the provider's key in `.env`. Cost comes from LiteLLM's price table. If a model isn't in it, cost is recorded as unknown rather than zero.

The Hermes harness talks to models through Hermes's own providers, so a new provider there means adding it to the mapping at the top of `worker/evals/harnesses/hermes.py` (Anthropic, Gemini and Ollama are mapped).

## Adding a harness

A harness is one class with one method:

```python
class Harness(Protocol):
    async def run(self, task: Task, workspace: Sandbox) -> HarnessResult: ...
```

1. Write `worker/evals/harnesses/my_harness.py`. Its constructor takes a `Config`; `run` executes every session of the task inside `workspace` and returns the final answer, how the run ended, token usage and cost, and a list of trace events.
2. Register it in `worker/evals/harnesses/__init__.py`: `"my-harness": MyHarness`.
3. Use `"harness": "my-harness"` in a config.

The runner, graders, statistics, storage, API and UI don't change. `harnesses/baseline.py` (about 150 lines) is the simplest example; `harnesses/hermes.py` shows how to wrap an existing agent as a subprocess. Emit `session`, `model` and `tool` events in the same shape as these two and the trajectory viewer will show them.

## Repository layout

```
worker/   Python: harnesses, model adapter, runner, graders, statistics, SQLite store, CLI
api/      NestJS: read-only queries over SQLite, starts runs through the worker CLI
ui/       React + Vite: experiments, comparisons, trial trajectories, configs, tasks, judge
tasks/    the 25 sample tasks
skills/   5 skills (SKILL.md) the agents can load
configs/  config files
judge-validation/   32 labelled responses used to validate the judge
```
