from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import litellm

from evals.config import Config, Settings
from evals.harnesses.base import HarnessResult, RunEnd, Usage
from evals.harnesses.baseline import SKILLS_DIR
from evals.sandbox import Sandbox
from evals.task import Task

API_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}
LOCAL_PROVIDERS = {"ollama": "OLLAMA_API_BASE"}
DEFAULT_TOOLSETS = ("file", "terminal")
TOOLSET_FOR_TOOL = {
    "read_file": "file",
    "write_file": "file",
    "list_files": "file",
    "run_python": "terminal",
}
MEMORY_TOOLSETS = ("memory", "session_search")


class HermesError(Exception):
    pass


class HermesHarness:
    def __init__(
        self, config: Config, binary: str = "hermes", skills_dir: Path = SKILLS_DIR
    ):
        self.provider, _, self.model = config.model.partition("/")
        if self.provider not in API_KEYS and self.provider not in LOCAL_PROVIDERS:
            raise HermesError(f"no Hermes provider for {config.model!r}")
        self.settings = config.settings
        self.binary = binary
        self.toolsets = toolsets(config.settings)
        self.skills = [skills_dir / name for name in config.settings.skills]
        missing = [skill.name for skill in self.skills if not skill.is_dir()]
        if missing:
            raise HermesError(f"unknown skills: {', '.join(missing)}")

    async def run(self, task: Task, workspace: Sandbox) -> HarnessResult:
        events: list[dict] = []
        usage = Usage()
        end, answer = RunEnd.ANSWERED, None
        with tempfile.TemporaryDirectory(prefix="hermes-") as trial_home:
            for index, prompt in enumerate(task.sessions):
                if index and self.settings.fresh_workspace:
                    workspace.reset(task.fixtures)
                    events.append({"type": "workspace_reset", "index": index})
                events.append({"type": "session", "index": index, "prompt": prompt})
                with self._session_home(Path(trial_home)) as home:
                    answer, report, steps = await self._run_session(
                        prompt, workspace, home
                    )
                events.extend(steps)
                events.append({"type": "hermes_usage", "index": index, **report})
                usage += self._usage(report)
                if not report["completed"]:
                    end = RunEnd.MAX_STEPS
                    break
        return HarnessResult(answer=answer, end=end, usage=usage, events=tuple(events))

    @contextmanager
    def _session_home(self, trial_home: Path) -> Iterator[Path]:
        if self.settings.memory:
            yield trial_home
            return
        with tempfile.TemporaryDirectory(prefix="hermes-") as home:
            yield Path(home)

    async def _run_session(
        self, prompt: str, workspace: Sandbox, home: Path
    ) -> tuple[str, dict, list[dict]]:
        self._prepare_home(home)
        usage_file = home / "usage.json"
        process = await asyncio.create_subprocess_exec(
            self.binary,
            "-z",
            prompt,
            "-m",
            self.model,
            "--provider",
            "openai-api" if self.provider in LOCAL_PROVIDERS else self.provider,
            "-t",
            ",".join(self.toolsets),
            "--usage-file",
            str(usage_file),
            cwd=workspace.root,
            env=self._env(home),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output, _ = await process.communicate()
        except asyncio.CancelledError:
            process.kill()
            raise
        finally:
            await stop_processes_using(home)
        text = output.decode(errors="replace").strip()
        try:
            report = json.loads(usage_file.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            raise HermesError(
                f"hermes exited {process.returncode} without a usage report: "
                f"{text[-500:]}"
            ) from None
        if report.get("failed"):
            raise HermesError(f"hermes run failed: {text[-500:]}")
        return text, report, transcript(home / "state.db", report["session_id"])

    def _usage(self, report: dict) -> Usage:
        try:
            prompt_cost, output_cost = litellm.cost_per_token(
                model=f"{self.provider}/{self.model}",
                prompt_tokens=report["input_tokens"],
                completion_tokens=report["output_tokens"],
                cache_read_input_tokens=report.get("cache_read_tokens") or 0,
                cache_creation_input_tokens=report.get("cache_write_tokens") or 0,
            )
            cost = prompt_cost + output_cost
        except litellm.ModelNotMappedError:
            cost = None
        return Usage(report["input_tokens"], report["output_tokens"], cost)

    def _prepare_home(self, home: Path) -> None:
        (home / "no-bundled-skills").mkdir(exist_ok=True)
        for skill in self.skills:
            shutil.copytree(skill, home / "skills" / skill.name, dirs_exist_ok=True)
        (home / "config.yaml").write_text(
            "agent:\n"
            f"  max_turns: {self.settings.max_steps}\n"
            "memory:\n"
            f"  memory_enabled: {str(self.settings.memory).lower()}\n"
            "  user_profile_enabled: false\n"
            "gateway:\n"
            "  unmanaged_idle_exit_seconds: 5\n"
        )

    def _env(self, home: Path) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(home),
            "HERMES_HOME": str(home),
            "HERMES_BUNDLED_SKILLS": str(home / "no-bundled-skills"),
        }
        if self.provider in LOCAL_PROVIDERS:
            base = os.environ.get(
                LOCAL_PROVIDERS[self.provider], "http://localhost:11434"
            )
            return env | {
                "OPENAI_BASE_URL": base.rstrip("/") + "/v1",
                "OPENAI_API_KEY": self.provider,
            }
        key = API_KEYS[self.provider]
        if not os.environ.get(key):
            raise HermesError(f"{key} is not set")
        return env | {key: os.environ[key]}


def toolsets(settings: Settings) -> tuple[str, ...]:
    unknown = [tool for tool in settings.tools if tool not in TOOLSET_FOR_TOOL]
    if unknown:
        raise HermesError(f"no Hermes toolset for {unknown}")
    names = dict.fromkeys(TOOLSET_FOR_TOOL[tool] for tool in settings.tools)
    names = tuple(names) or DEFAULT_TOOLSETS
    if settings.skills:
        names += ("skills",)
    if settings.memory:
        names += MEMORY_TOOLSETS
    return names


async def stop_processes_using(home: Path) -> None:
    markers = {f"HERMES_HOME={home}", f"HERMES_HOME={home.resolve()}"}
    for pid, environ in await process_environments():
        if pid != os.getpid() and set(environ) & markers:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


async def process_environments() -> list[tuple[int, list[str]]]:
    proc = Path("/proc")
    if proc.is_dir():
        found = []
        for entry in proc.iterdir():
            try:
                environ = (entry / "environ").read_bytes()
            except (OSError, ValueError):
                continue
            if entry.name.isdigit():
                found.append(
                    (int(entry.name), environ.decode(errors="replace").split("\0"))
                )
        return found
    ps = await asyncio.create_subprocess_exec(
        "ps",
        "-A",
        "-ww",
        "-E",
        "-o",
        "pid=,command=",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    output, error = await ps.communicate()
    if ps.returncode != 0:
        raise HermesError(f"can't list processes: {error.decode().strip()}")
    found = []
    for line in output.decode(errors="replace").splitlines():
        pid, _, command = line.strip().partition(" ")
        found.append((int(pid), command.split()))
    return found


def transcript(db_path: Path, session_id: str) -> list[dict]:
    if not db_path.exists():
        return []
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "select role, content, reasoning, tool_calls, tool_call_id, tool_name"
            " from messages where session_id = ? order by timestamp, id",
            (session_id,),
        ).fetchall()
    events = []
    arguments = {}
    for row in rows:
        if row["role"] == "assistant":
            calls = [tool_call(call) for call in json.loads(row["tool_calls"] or "[]")]
            arguments |= {call["id"]: call["arguments"] for call in calls}
            events.append(
                {
                    "type": "model",
                    "text": row["content"] or None,
                    "reasoning": row["reasoning"],
                    "tool_calls": calls,
                }
            )
        elif row["role"] == "tool":
            events.append(
                {
                    "type": "tool",
                    "name": row["tool_name"],
                    "arguments": arguments.get(row["tool_call_id"]),
                    "result": row["content"],
                }
            )
    return events


def tool_call(call: dict) -> dict:
    function = call["function"]
    try:
        arguments = json.loads(function["arguments"] or "{}")
    except json.JSONDecodeError:
        arguments = function["arguments"]
    return {"id": call["id"], "name": function["name"], "arguments": arguments}
