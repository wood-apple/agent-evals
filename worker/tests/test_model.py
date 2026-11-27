from litellm import ModelResponse

from evals.model import StopReason, to_reply


def fake_response(message, finish_reason="stop", model="ollama_chat/qwen3:8b"):
    return ModelResponse(
        model=model,
        choices=[{"message": message, "finish_reason": finish_reason}],
        usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    )


def tool_call(name, arguments, call_id="call_1"):
    return {
        "id": call_id,
        "name": name,
        "function": {"name": name, "arguments": arguments},
    }


def test_plain_text_reply():
    response = fake_response({"role": "assistant", "content": "Four"})
    reply = to_reply(response=response)

    assert reply.text == "Four"
    assert reply.tool_calls == ()
    assert reply.stop_reason == StopReason.STOP
    assert (reply.input_tokens, reply.output_tokens) == (10, 5)


def test_tool_call_arguments_are_parsed():
    message = {
        "role": "assistant",
        "content": "",
        "tool_calls": [tool_call("read_file", '{"path": "notes.txt"}')],
    }

    reply = to_reply(fake_response(message=message, finish_reason="tool_calls"))

    assert reply.text is None
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].name == "read_file"
    assert reply.tool_calls[0].arguments == {"path": "notes.txt"}


def test_tool_calls_win_over_a_stop_finish_reason():
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [tool_call("list_files", "")],
    }

    reply = to_reply(fake_response(message, finish_reason="stop"))

    assert reply.stop_reason == StopReason.TOOL_CALLS
    assert reply.tool_calls[0].arguments == {}


def test_unknown_finish_reason_maps_to_other():
    reply = to_reply(
        fake_response(
            {"role": "assistant", "content": "no"}, finish_reason="content_filter"
        )
    )
    assert reply.stop_reason == StopReason.OTHER


def test_local_models_are_free():
    reply = to_reply(fake_response({"role": "assistant", "content": "hi"}))

    assert reply.cost == 0.0


def test_unpriced_model_has_unknown_cost():
    reply = to_reply(
        fake_response(
            {"role": "assistant", "content": "hi"}, model="anthropic/claude-made-up"
        )
    )

    assert reply.cost is None
