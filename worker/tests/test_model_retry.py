import asyncio

import litellm
import pytest

from evals.model import Model, ProviderUnavailable


def rate_limited():
    return litellm.RateLimitError("slow down", llm_provider="grok", model="groq/x")


def bad_key():
    return litellm.AuthenticationError("bad key", llm_provider="grok", model="groq/x")


def ok_response():
    return litellm.ModelResponse(
        model="ollama_chat/qwen3:8b",
        choices=[{"message": {"role": "assistant", "content": "Four"}}],
        usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    )


def fake_provider(monkeypatch, outcomes):
    calls = []

    async def acompletion(**kwargs):
        calls.append(kwargs)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(litellm, "acompletion", acompletion)
    return calls


def ask(model):
    return asyncio.run(model.complete([{"role": "user", "content": "2+2?"}]))


def test_rate_limits_are_retried_until_success(monkeypatch):
    calls = fake_provider(monkeypatch, [rate_limited(), rate_limited(), ok_response()])

    reply = ask(Model("ollama_chat/qwen3:8b", retry_delay=0))

    assert reply.text == "Four"
    assert len(calls) == 3


def test_gives_up_after_max_attempts(monkeypatch):
    calls = fake_provider(monkeypatch, [rate_limited() for _ in range(3)])

    with pytest.raises(ProviderUnavailable):
        ask(Model("ollama_chat/qwen3:8b", max_attempts=3, retry_delay=0))

    assert len(calls) == 3


def test_auth_errors_are_not_retried(monkeypatch):
    calls = fake_provider(monkeypatch, [bad_key(), ok_response()])

    with pytest.raises(litellm.AuthenticationError):
        ask(Model("ollama_chat/qwen3:8b", retry_delay=0))

    assert len(calls) == 1


@pytest.mark.parametrize(
    "error",
    [
        litellm.InternalServerError(
            "Connection reset by peer", llm_provider="anthropic", model="x"
        ),
        litellm.APIConnectionError(
            "connection dropped", llm_provider="anthropic", model="x"
        ),
    ],
)
def test_dropped_connections_are_retried(monkeypatch, error):
    calls = fake_provider(monkeypatch, [error, ok_response()])

    assert ask(Model("ollama_chat/qwen3:8b", retry_delay=0)).text == "Four"
    assert len(calls) == 2
