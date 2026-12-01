from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from evals.config import Config
from evals.harnesses.base import HarnessResult, RunEnd, Usage
from evals.model import Model, ModelReply, StopReason
from evals.sandbox import Sandbox
from evals.skills import load_skill_tool, load_skills, skill_catalog
from evals.task import Task
from evals.tools import call_tool, select_tools

SYSTEM_PROMPT = (
    "You are an agent completing a task. Use the tools you are given when "
    "they help. When the task is done, reply with your final answer."
)

SKILLS_DIR = Path(__file__).resolve().parents[3] / "skills"


class BaselineHarness:
    def __init__(self, config: Config, skills_dir: Path = SKILLS_DIR):
        settings = config.settings
        self.model = Model(
            config.model,
            temperature=settings.temperature,
            max_tokens=settings.max_tokens,
            thinking=settings.thinking,
        )
        self.tools = select_tools(settings.tools)
        self.system_prompt = SYSTEM_PROMPT
        if settings.skills:
            skills = load_skills(skills_dir, settings.skills)
            self.tools["load_skill"] = load_skill_tool(skills)
            self.system_prompt += "\n\n" + skill_catalog(skills)
        self.tool_schemas = [tool.schema() for tool in self.tools.values()]
        self.max_steps = settings.max_steps
        self.memory = settings.memory
        self.fresh_workspace = settings.fresh_workspace

    async def run(self, task: Task, workspace: Sandbox) -> HarnessResult:
        events: list[dict] = []
        messages: list[dict] = []
        end, answer = RunEnd.ANSWERED, None

        for index, prompt in enumerate(task.sessions):
            if index and self.fresh_workspace:
                workspace.reset(task.fixtures)
                events.append({"type": "workspace_reset", "index": index})
            if index == 0 or not self.memory:
                messages = [{"role": "system", "content": self.system_prompt}]
            messages.append({"role": "user", "content": prompt})
            events.append({"type": "session", "index": index, "prompt": prompt})
            end, answer = await self._run_session(messages, events, workspace)
            if end != RunEnd.ANSWERED:
                break
        return HarnessResult(
            answer=answer, end=end, events=tuple(events), usage=total_usage(events)
        )

    async def _run_session(
        self, messages: list[dict], events: list[dict], workspace: Sandbox
    ) -> tuple[RunEnd, str | None]:
        for _ in range(self.max_steps):
            reply = await self.model.complete(messages, self.tool_schemas)
            messages.append(assistant_message(reply))
            events.append(model_event(reply))
            if reply.stop_reason == StopReason.LENGTH:
                return RunEnd.TRUNCATED, reply.text
            if not reply.tool_calls:
                return RunEnd.ANSWERED, reply.text
            for call in reply.tool_calls:
                result = await call_tool(self.tools, workspace, call)
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result}
                )
                events.append(
                    {
                        "type": "tool",
                        "name": call.name,
                        "arguments": call.arguments,
                        "result": result,
                    }
                )
        return RunEnd.MAX_STEPS, None


def assistant_message(reply: ModelReply) -> dict:
    message = {"role": "assistant", "content": reply.text or ""}
    if reply.tool_calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments),
                },
            }
            for call in reply.tool_calls
        ]
    return message


def model_event(reply: ModelReply) -> dict:
    return {
        "type": "model",
        "text": reply.text,
        "reasoning": reply.reasoning,
        "tool_calls": [asdict(call) for call in reply.tool_calls],
        "stop_reason": reply.stop_reason,
        "input_tokens": reply.input_tokens,
        "output_tokens": reply.output_tokens,
        "cost": reply.cost,
    }


def total_usage(events: list[dict]) -> Usage:
    usage = Usage()
    for event in events:
        if event["type"] == "model":
            usage += Usage(event["input_tokens"], event["output_tokens"], event["cost"])
    return usage
