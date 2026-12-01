from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path

import litellm

from evals.config import Config
from evals.harnesses.base import HarnessResult, RunEnd, Usage
from evals.sandbox import Sandbox
from evals.task import Task

API_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}
TOOLSETS = ("file", "terminal")


class HermesError(Exception):
    pass


class HermesHarness:
    def __init__(self, config: Config, binary: str = "hermes"):
        self.provider, _, self.model = config.model.partition("/")
        if self.provider not in API_KEYS:
            raise HermesError(f"no Hermes provider for {config.model!r}")
        self.settings = config.settings
        self.binary = binary

    async def run(self, task: Task, workspace: Sandbox) -> HarnessResult:
        events: list[dict] = []
        usage = Usage()
        end, answer = RunEnd.ANSWERED, None
        for index, prompt in enumerate(task.sessions):
            events.append({"type": "session", "index": index, "prompt": prompt})
            with tempfile.TemporaryDirectory(prefix="hermes-") as home:
                answer, report = await self._run_session(prompt, workspace, Path(home))
            events.append({"type": "hermes_usage", "index": index, **report})
            usage += self._usage(report)
            if not report["completed"]:
                end = RunEnd.MAX_STEPS
                break
        return HarnessResult(answer=answer, end=end, usage=usage, events=tuple(events))

    async def _run_session(
        self, prompt: str, workspace: Sandbox, home: Path
    ) -> tuple[str, dict]:
        self._write_config(home)
        usage_file = home / "usage.json"
        process = await asyncio.create_subprocess_exec(
            self.binary,
            "-z",
            prompt,
            "-m",
            self.model,
            "--provider",
            self.provider,
            "-t",
            ",".join(TOOLSETS),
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
        return text, report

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

    def _write_config(self, home: Path) -> None:
        (home / "config.yaml").write_text(
            "agent:\n"
            f"  max_turns: {self.settings.max_steps}\n"
            "memory:\n"
            "  memory_enabled: false\n"
            "  user_profile_enabled: false\n"
            "gateway:\n"
            "  unmanaged_idle_exit_seconds: 5\n"
        )

    def _env(self, home: Path) -> dict[str, str]:
        key = API_KEYS[self.provider]
        if not os.environ.get(key):
            raise HermesError(f"{key} is not set")
        return {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(home),
            "HERMES_HOME": str(home),
            key: os.environ[key],
        }
