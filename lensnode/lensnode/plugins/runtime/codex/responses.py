"""Translate the text and tool-call subset of Responses to the LensNode gateway."""

import json
from uuid import uuid4


def _image_url(item):
    """Return one Responses image URL from a string or object field."""
    value = item.get("image_url")
    if isinstance(value, dict):
        value = value.get("url")
    if value is None:
        value = item.get("url")
    if not isinstance(value, str) or not value:
        raise ValueError("Unsupported Responses image content")
    return value


def _text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        raise ValueError("Unsupported Responses message content")
    blocks = []
    has_image = False
    text_parts = []

    def flush_text():
        if text_parts:
            blocks.append({"type": "text", "text": "\n".join(text_parts)})
            text_parts.clear()

    for item in content:
        if not isinstance(item, dict):
            raise ValueError("Unsupported Responses message content")
        kind = item.get("type")
        if kind in {"input_text", "output_text"}:
            text = item.get("text")
            if not isinstance(text, str):
                raise ValueError("Unsupported Responses message content")
            text_parts.append(text)
        elif kind in {"input_image", "image_url"}:
            has_image = True
            flush_text()
            blocks.append({"type": "image_url", "image_url": {"url": _image_url(item)}})
        else:
            raise ValueError("Unsupported Responses message content")
    if not has_image:
        return "\n".join(text_parts)
    flush_text()
    return blocks


def _tool_call_message(messages):
    """Append or reuse one assistant tool-call message."""
    if not messages or messages[-1]["role"] != "assistant":
        messages.append({"role": "assistant", "content": None})
    return messages[-1]


def _custom_tool_definition(tool):
    """Expose a custom tool as a string-input function for Chat Completions."""
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool.get("description") or "",
            "parameters": {
                "type": "object",
                "properties": {
                    "input": {"type": "string", "description": "Raw input for the custom tool."},
                },
                "required": ["input"],
            },
        },
    }


def _append_tool(tool, tools, custom_names):
    """Translate one Responses tool definition and flatten namespace groups."""
    if not isinstance(tool, dict):
        return
    kind = tool.get("type")
    if kind == "namespace":
        nested = tool.get("tools")
        if not isinstance(nested, list):
            raise ValueError("Unsupported Responses namespace tool")
        for item in nested:
            _append_tool(item, tools, custom_names)
        return
    if kind == "function":
        function = tool.get("function") if isinstance(tool.get("function"), dict) else tool
        tools.append(
            {
                "type": "function",
                "function": {
                    key: function[key]
                    for key in ("name", "description", "parameters", "strict")
                    if key in function
                },
            }
        )
    elif kind == "custom":
        if not isinstance(tool.get("name"), str) or not tool["name"]:
            raise ValueError("Unsupported Responses custom tool")
        tools.append(_custom_tool_definition(tool))
        custom_names.append(tool["name"])


def gateway_payload(params, model_ref, run_uuid):
    """Pin the gateway identity outside the agent request and translate stateless input."""
    if params.get("previous_response_id") or not isinstance(params.get("input"), (list, str)):
        raise ValueError("Only stateless Responses input is supported")
    messages = []
    if params.get("instructions"):
        messages.append({"role": "system", "content": params["instructions"]})
    transcript = params["input"]
    if isinstance(transcript, str):
        transcript = [{"role": "user", "content": transcript}]
    additional_tools = []
    for item in transcript:
        kind = item.get("type", "message")
        if kind == "message" and item.get("role") in {"system", "developer", "user", "assistant"}:
            role = "system" if item["role"] == "developer" else item["role"]
            messages.append({"role": role, "content": _text(item["content"])})
        elif kind == "additional_tools":
            nested = item.get("tools")
            if not isinstance(nested, list):
                raise ValueError("Unsupported Responses additional tools")
            additional_tools.extend(nested)
        elif kind == "function_call":
            message = _tool_call_message(messages)
            message.setdefault("tool_calls", []).append(
                {
                    "id": item["call_id"],
                    "type": "function",
                    "function": {"name": item["name"], "arguments": item["arguments"]},
                }
            )
        elif kind == "function_call_output":
            messages.append({"role": "tool", "tool_call_id": item["call_id"], "content": _text(item["output"])})
        elif kind == "custom_tool_call":
            value = item.get("input")
            if not isinstance(value, str):
                raise ValueError("Unsupported Responses custom tool input")
            message = _tool_call_message(messages)
            message.setdefault("tool_calls", []).append(
                {
                    "id": item["call_id"],
                    "type": "function",
                    "function": {
                        "name": item["name"],
                        "arguments": json.dumps({"input": value}, ensure_ascii=False),
                    },
                }
            )
        elif kind == "custom_tool_call_output":
            messages.append({"role": "tool", "tool_call_id": item["call_id"], "content": _text(item["output"])})
        elif kind != "reasoning":
            raise ValueError(f"Unsupported Responses input item: {kind}")
    tools = []
    custom_names = []
    for tool in (*params.get("tools", []), *additional_tools):
        _append_tool(tool, tools, custom_names)
    payload = {"model_ref": model_ref, "run_uuid": run_uuid, "messages": messages, "return_message": True}
    if tools:
        payload["tools"] = tools
    if custom_names:
        payload["_acp_custom_tools"] = sorted(set(custom_names))
    if params.get("max_output_tokens"):
        payload["max_tokens"] = params["max_output_tokens"]
    if effort := (params.get("reasoning") or {}).get("effort"):
        payload["reasoning_effort"] = effort
    return payload


def _custom_input(arguments):
    """Extract the raw custom tool input from translated function arguments."""
    try:
        parsed = json.loads(arguments)
    except (TypeError, ValueError):
        return arguments if isinstance(arguments, str) else ""
    if isinstance(parsed, dict) and isinstance(parsed.get("input"), str):
        return parsed["input"]
    return arguments if isinstance(arguments, str) else ""


def response_events(data, model, *, custom_tool_names=()):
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
            "total_tokens": usage.get("total_tokens") or input_tokens + output_tokens,
            "input_tokens_details": {"cached_tokens": usage.get("cached_tokens") or 0},
            "output_tokens_details": {"reasoning_tokens": usage.get("reasoning_tokens") or 0},
        },
    }
    yield {"type": "response.created", "response": {**response, "status": "in_progress", "usage": None}}
    message = data["message"]
    outputs = []
    if content := message.get("content"):
        outputs.append(
            {
                "id": "msg_" + uuid4().hex,
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": content, "annotations": []}],
            }
        )
    custom_names = {str(name) for name in custom_tool_names or () if isinstance(name, str)}
    for call in message.get("tool_calls") or []:
        name = call["function"]["name"]
        if name in custom_names:
            outputs.append(
                {
                    "id": "ctc_" + uuid4().hex,
                    "type": "custom_tool_call",
                    "call_id": call["id"],
                    "name": name,
                    "input": _custom_input(call["function"]["arguments"]),
                }
            )
        else:
            outputs.append(
                {
                    "id": "fc_" + uuid4().hex,
                    "type": "function_call",
                    "call_id": call["id"],
                    "name": name,
                    "arguments": call["function"]["arguments"],
                }
            )
    if not outputs:
        raise ValueError("Gateway returned no text or function calls")
    for index, item in enumerate(outputs):
        is_text = item["type"] == "message"
        is_custom = item["type"] == "custom_tool_call"
        if is_text:
            initial = {**item, "status": "in_progress", "content": []}
        elif is_custom:
            initial = {**item, "status": "in_progress", "input": ""}
        else:
            initial = {**item, "status": "in_progress", "arguments": ""}
        yield {"type": "response.output_item.added", "output_index": index, "item": initial}
        common = {"item_id": item["id"], "output_index": index}
        if is_text:
            part = item["content"][0]
            common["content_index"] = 0
            yield {"type": "response.content_part.added", **common, "part": {**part, "text": ""}}
            yield {"type": "response.output_text.delta", **common, "delta": part["text"]}
            yield {"type": "response.output_text.done", **common, "text": part["text"]}
            yield {"type": "response.content_part.done", **common, "part": part}
        elif is_custom:
            yield {"type": "response.custom_tool_call_input.delta", **common, "delta": item["input"]}
            yield {"type": "response.custom_tool_call_input.done", **common, "input": item["input"]}
        else:
            yield {"type": "response.function_call_arguments.delta", **common, "delta": item["arguments"]}
            yield {"type": "response.function_call_arguments.done", **common, "arguments": item["arguments"]}
        yield {"type": "response.output_item.done", "output_index": index, "item": {**item, "status": "completed"}}
    yield {
        "type": "response.completed",
        "response": {
            **response,
            "output": [{**item, "status": "completed"} for item in outputs],
        },
    }
