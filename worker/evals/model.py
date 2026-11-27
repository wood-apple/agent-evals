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


def to_reply(response) -> ModelReply:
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


def _stop_reason(finish_reason: str | None, tool_calls: tuple) -> StopReason:
    if tool_calls:
        return StopReason.TOOL_CALLS
    return _STOP_REASONS.get(finish_reason, StopReason.OTHER)


def _cost(response) -> float | None:
    try:
        return litellm.completion_cost(completion_response=response)
    except litellm.ModelNotMappedError:
        return None
