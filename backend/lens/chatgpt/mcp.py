"""The stateless Streamable HTTP surface of the SourceLens connector."""

import json

from django.db import transaction
from django.http import HttpResponse, HttpResponseNotAllowed
from django.views.decorators.csrf import csrf_exempt

from .oauth import META_PATH, SCOPE, authenticate_mcp, configured_client, json_response
from .tools import TOOLS, ToolError

VERSIONS = {"2025-03-26", "2025-06-18", "2025-11-25"}


@csrf_exempt
@transaction.atomic
def endpoint(request):
    """Serve single JSON-RPC MCP messages using the JSON response option."""
    client = configured_client()
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    origin = request.headers.get("Origin")
    if origin is not None and origin not in {client.origin, "https://chatgpt.com"}:
        return HttpResponse(status=403)
    grant = authenticate_mcp(request, client)
    if grant is None:
        response = json_response({"error": "invalid_token"}, 401)
        response["WWW-Authenticate"] = f'Bearer resource_metadata="{client.origin}{META_PATH}", scope="{SCOPE}"'
        return response
    if request.headers.get("MCP-Protocol-Version", "2025-03-26") not in VERSIONS:
        return _rpc_error(None, -32600, "Unsupported protocol version.", 400)
    if request.content_type != "application/json" or len(request.body) > 32768:
        return _rpc_error(None, -32600, "Invalid message.", 400)
    try:
        payload = json.loads(request.body)
    except (ValueError, RecursionError):
        return _rpc_error(None, -32700, "Invalid JSON.", 400)
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
        return _rpc_error(None, -32600, "Invalid message.", 400)
    method, identifier = payload["method"], payload.get("id")
    if identifier is None:
        return HttpResponse(status=202)
    if not isinstance(identifier, (str, int)) or isinstance(identifier, bool):
        return _rpc_error(None, -32600, "Invalid request identifier.", 400)
    params = payload.get("params", {})
    if not isinstance(params, dict):
        return _rpc_error(identifier, -32602, "Invalid parameters.")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if isinstance(version, str) and version in VERSIONS else "2025-11-25",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "SourceLens", "version": "1.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [value[0] for value in TOOLS.values()]}
    elif method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or name not in TOOLS or not isinstance(arguments, dict):
            return _rpc_error(identifier, -32602, "Invalid tool or arguments.")
        try:
            with transaction.atomic():
                data = TOOLS[name][1](grant, arguments)
            result = {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "structuredContent": data,
            }
        except (TypeError, ValueError):
            result = _tool_error("Invalid arguments.")
        except ToolError as error:
            result = _tool_error(str(error))
    else:
        return _rpc_error(identifier, -32601, "Method unavailable.")
    return json_response({"jsonrpc": "2.0", "id": identifier, "result": result})


def _rpc_error(identifier, code, message, status=200):
    return json_response({"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}, status)


def _tool_error(message):
    return {"content": [{"type": "text", "text": message}], "isError": True}
