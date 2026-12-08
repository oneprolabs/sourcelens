"""Translate the text and function-call subset of Responses to the LensNode gateway."""

from uuid import uuid4


def _text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or any(
        item.get("type") not in {"input_text", "output_text"}
        for item in content
    ):
        raise ValueError("Unsupported Responses message content")
    return "\n".join(item["text"] for item in content)


def gateway_payload(params, model_ref, run_uuid):
    """Pin the gateway identity outside the agent request and translate stateless input."""
    if params.get("previous_response_id") or not isinstance(
        params.get("input"), (list, str)
    ):
        raise ValueError("Only stateless Responses input is supported")
    messages = []
    if params.get("instructions"):
        messages.append({"role": "system", "content": params["instructions"]})
    transcript = params["input"]
    if isinstance(transcript, str):
        transcript = [{"role": "user", "content": transcript}]
    for item in transcript:
        kind = item.get("type", "message")
        if kind == "message" and item.get("role") in {
            "system",
            "developer",
            "user",
            "assistant",
        }:
            role = "system" if item["role"] == "developer" else item["role"]
            messages.append({"role": role, "content": _text(item["content"])})
        elif kind == "function_call":
            if not messages or messages[-1]["role"] != "assistant":
                messages.append({"role": "assistant", "content": None})
            messages[-1].setdefault("tool_calls", []).append(
                {
                    "id": item["call_id"],
                    "type": "function",
                    "function": {
                        "name": item["name"],
                        "arguments": item["arguments"],
                    },
                }
            )
        elif kind == "function_call_output":
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": item["call_id"],
                    "content": _text(item["output"]),
                }
            )
        elif kind != "reasoning":
            raise ValueError(f"Unsupported Responses input item: {kind}")
    tools = [
        {
            "type": "function",
            "function": {
                key: tool[key]
                for key in ("name", "description", "parameters", "strict")
                if key in tool
            },
        }
        for tool in params.get("tools", [])
        if tool.get("type") == "function"
    ]
    payload = {
        "model_ref": model_ref,
        "run_uuid": run_uuid,
        "messages": messages,
        "return_message": True,
    }
    if tools:
        payload["tools"] = tools
    if params.get("max_output_tokens"):
        payload["max_tokens"] = params["max_output_tokens"]
    if effort := (params.get("reasoning") or {}).get("effort"):
        payload["reasoning_effort"] = effort
    return payload


def response_events(data, model):
    """Produce the Responses SSE lifecycle for one buffered gateway generation."""
    response_id = "resp_" + uuid4().hex
    usage = data.get("usage") or {}
    input_tokens = usage.get("prompt_tokens") or 0
    output_tokens = usage.get("completion_tokens") or 0
    response = {
        "id": response_id,
        "object": "response",
        "model": model,
        "status": "completed",
        "output": [],
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": usage.get("total_tokens")
            or input_tokens + output_tokens,
            "input_tokens_details": {
                "cached_tokens": usage.get("cached_tokens") or 0
            },
            "output_tokens_details": {
                "reasoning_tokens": usage.get("reasoning_tokens") or 0
            },
        },
    }
    yield {
        "type": "response.created",
        "response": {**response, "status": "in_progress", "usage": None},
    }
    message = data["message"]
    outputs = []
    if content := message.get("content"):
        outputs.append(
            {
                "id": "msg_" + uuid4().hex,
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": content, "annotations": []}
                ],
            }
        )
    for call in message.get("tool_calls") or []:
        outputs.append(
            {
                "id": "fc_" + uuid4().hex,
                "type": "function_call",
                "call_id": call["id"],
                "name": call["function"]["name"],
                "arguments": call["function"]["arguments"],
            }
        )
    if not outputs:
        raise ValueError("Gateway returned no text or function calls")
    for index, item in enumerate(outputs):
        is_text = item["type"] == "message"
        initial = {
            **item,
            "status": "in_progress",
            **({"content": []} if is_text else {"arguments": ""}),
        }
        yield {
            "type": "response.output_item.added",
            "output_index": index,
            "item": initial,
        }
        common = {"item_id": item["id"], "output_index": index}
        if is_text:
            part = item["content"][0]
            common["content_index"] = 0
            yield {
                "type": "response.content_part.added",
                **common,
                "part": {**part, "text": ""},
            }
            yield {
                "type": "response.output_text.delta",
                **common,
                "delta": part["text"],
            }
            yield {
                "type": "response.output_text.done",
                **common,
                "text": part["text"],
            }
            yield {
                "type": "response.content_part.done",
                **common,
                "part": part,
            }
        else:
            yield {
                "type": "response.function_call_arguments.delta",
                **common,
                "delta": item["arguments"],
            }
            yield {
                "type": "response.function_call_arguments.done",
                **common,
                "arguments": item["arguments"],
            }
        yield {
            "type": "response.output_item.done",
            "output_index": index,
            "item": {**item, "status": "completed"},
        }
    yield {
        "type": "response.completed",
        "response": {
            **response,
            "output": [{**item, "status": "completed"} for item in outputs],
        },
    }
