from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum

import litellm


class StopReason(StrEnum):
    STOP = "stop"
    TOOL_CALLS = "tool_calls"
    LENGTH = "length"
    OTHER = "other"


_STOP_REASONS = {
    "stop": StopReason.STOP,
    "tool_calls": StopReason.TOOL_CALLS,
    "function_call": StopReason.TOOL_CALLS,
    "length": StopReason.LENGTH,
}


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class ModelReply:
    text: str | None
    tool_calls: tuple[ToolCall, ...] = ()
    reasoning: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None
    stop_reason: StopReason = StopReason.STOP


@dataclass(frozen=True)
class Model:
    name: str
    temperature: float = 0.0
    max_tokens: int = 4000
    thinking: bool | None = None

    async def complete(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> ModelReply:
        response = await litellm.acompletion(
            model=self.name,
            messages=messages,
            tools=tools or None,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            **self._provider_options(),
        )
        return to_reply(response)

    def _provider_options(self) -> dict:
        if self.thinking is None:
            return {}
        if self.name.startswith("ollama"):
            return {"think": self.thinking}
        raise ValueError(f"thinking can't be set for {self.name}")


def to_reply(response: litellm.ModelResponse) -> ModelReply:
    choice = response.choices[0]
    message = choice.message
    tool_calls = tuple(
        ToolCall(
            id=call.id,
            name=call.function.name,
            arguments=json.loads(call.function.arguments or "{}"),
        )
        for call in message.tool_calls or ()
    )
    return ModelReply(
        text=message.content or None,
        tool_calls=tool_calls,
        reasoning=getattr(message, "reasoning_content", None),
        input_tokens=response.usage.prompt_tokens,
        output_tokens=response.usage.completion_tokens,
        cost=_cost(response),
        stop_reason=_stop_reason(choice.finish_reason, tool_calls),
    )


def _stop_reason(
    finish_reason: str | None, tool_calls: tuple[ToolCall, ...]
) -> StopReason:
    if tool_calls:
        return StopReason.TOOL_CALLS
    return _STOP_REASONS.get(finish_reason, StopReason.OTHER)


def _cost(response: litellm.ModelResponse) -> float | None:
    try:
        return litellm.completion_cost(completion_response=response)
    except litellm.ModelNotMappedError:
        return None
