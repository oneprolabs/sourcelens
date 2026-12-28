"""Ephemeral loopback adapter for an existing Run-bound LensNode gateway."""

import contextlib
import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from ..acp.diagnostics import ACPFailure, log_failure
from .responses import gateway_payload, response_events

MAX_REQUEST_BYTES = 16 * 1024 * 1024
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_MODEL_CALLS = 16
OUT_OF_BAND_TITLE = "Conversation"


def _request_identity(params):
    """Return the stable conversation identity Codex attaches to Responses calls."""
    metadata = params.get("client_metadata")
    if not isinstance(metadata, dict):
        return None
    for key in ("thread_id", "session_id"):
        value = metadata.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _looks_out_of_band(params):
    """Detect Codex side-channel requests that carry their own tool transcript."""
    if params.get("tools"):
        return False
    transcript = params.get("input")
    return isinstance(transcript, list) and any(
        isinstance(item, dict) and item.get("type") == "additional_tools"
        for item in transcript
    )


def _with_tool_reasoning(message, reasoning_by_call):
    """Restore provider reasoning on an outbound copy of an assistant tool turn."""
    if message.get("role") == "assistant":
        for call in message.get("tool_calls") or []:
            call_id = call.get("id") if isinstance(call, dict) else None
            if isinstance(call_id, str) and call_id in reasoning_by_call:
                return {**message, "reasoning_content": reasoning_by_call[call_id]}
    return message


@contextlib.contextmanager
def serve_gateway(
    url,
    node_token,
    model_ref,
    run_uuid,
    model,
    *,
    observe=lambda *_: None,
    complete=None,
    verify=True,
    timeout=90,
    max_model_calls=MAX_MODEL_CALLS,
):
    """Expose only Responses on loopback; never pass the node token to the agent."""
    key = secrets.token_urlsafe(32)
    call_lock = threading.Lock()
    identity_lock = threading.Lock()
    reasoning_by_call = {}
    calls = 0
    primary_identity = None
    with httpx.Client(timeout=timeout, trust_env=False, verify=verify) as upstream:

        def call_model(payload):
            nonlocal calls
            external_payload = {
                key: value for key, value in payload.items() if not str(key).startswith("_acp_")
            }
            with call_lock:
                if calls >= max_model_calls:
                    raise ACPFailure("model_gateway", "call_limit", "ACP model call limit reached")
                calls += 1
                external_payload["messages"] = [
                    _with_tool_reasoning(message, reasoning_by_call) for message in payload["messages"]
                ]
            headers = {"Authorization": f"Bearer {node_token}", "Accept-Encoding": "identity"}
            with upstream.stream("POST", url, json=external_payload, headers=headers) as result:
                result.raise_for_status()
                if result.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise ACPFailure(
                        "model_gateway", "unsupported_encoding", "Unsupported LensNode gateway response encoding",
                        upstream_status=result.status_code,
                    )
                body = bytearray()
                for chunk in result.iter_raw():
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise ACPFailure(
                            "model_gateway", "response_too_large", "LensNode gateway response is too large",
                            upstream_status=result.status_code,
                        )
                    body.extend(chunk)
                try:
                    reply = json.loads(body)
                except ValueError as exc:
                    raise ACPFailure(
                        "model_gateway", "invalid_json", "Invalid LensNode gateway JSON",
                        upstream_status=result.status_code,
                    ) from exc
            message = reply.get("message") if isinstance(reply, dict) else None
            if isinstance(message, dict):
                reasoning = message.pop("reasoning_content", None)
                if isinstance(reasoning, str):
                    with call_lock:
                        for call in message.get("tool_calls") or []:
                            if isinstance(call, dict) and isinstance(call_id := call.get("id"), str):
                                reasoning_by_call[call_id] = reasoning
            return reply

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def error(self, status, message, *, stage=None, reason=None, auxiliary=False, **details):
                if stage is not None and not auxiliary:
                    log_failure(run_uuid, stage, reason, bridge_status=status, **details)
                if not auxiliary:
                    observe(status, 0, 0)
                data = json.dumps({"error": {"message": message}}).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

            def do_POST(self):
                nonlocal primary_identity
                self.connection.settimeout(10)
                if self.path != "/v1/responses":
                    return self.error(404, "Unknown endpoint")
                if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {key}".encode()):
                    return self.error(401, "Invalid bridge credential")
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= MAX_REQUEST_BYTES:
                        return self.error(
                            413, "Invalid Responses request size", stage="bridge_request", reason="invalid_size",
                        )
                    params = json.loads(self.rfile.read(length))
                    if not isinstance(params, dict):
                        raise ValueError("Responses request must be an object")
                except (ValueError, AttributeError, KeyError, TypeError, TimeoutError):
                    return self.error(
                        400, "Unsupported Responses request", stage="bridge_request", reason="invalid_request",
                    )
                identity = _request_identity(params)
                with identity_lock:
                    if primary_identity is None:
                        if identity is not None and _looks_out_of_band(params):
                            auxiliary = True
                        else:
                            if identity is not None:
                                primary_identity = identity
                            auxiliary = False
                    else:
                        auxiliary = identity is not None and identity != primary_identity
                try:
                    payload = gateway_payload(params, model_ref, run_uuid)
                    custom_tool_names = list(payload.get("_acp_custom_tools") or [])
                except (ValueError, AttributeError, KeyError, TypeError):
                    return self.error(
                        400, "Unsupported Responses request", stage="bridge_request", reason="invalid_request",
                        auxiliary=auxiliary,
                    )
                stage = "model_completion"
                try:
                    if auxiliary:
                        reply = {"message": {"content": OUT_OF_BAND_TITLE}}
                    else:
                        reply = complete(payload, call_model) if complete is not None else call_model(payload)
                    stage = "response_encoding"
                    if isinstance(reply, dict) and isinstance(reply.get("custom_tool_names"), list):
                        custom_tool_names = list(reply["custom_tool_names"])
                    body = "".join(
                        f"event: {event['type']}\ndata: {json.dumps({**event, 'sequence_number': index})}\n\n"
                        for index, event in enumerate(
                            response_events(reply, model, custom_tool_names=custom_tool_names)
                        )
                    ).encode()
                except httpx.HTTPStatusError as exc:
                    upstream_status = exc.response.status_code
                    status = upstream_status if upstream_status in {401, 403, 404, 409, 429} else 502
                    return self.error(
                        status, f"LensNode gateway returned HTTP {upstream_status}",
                        stage="model_gateway", reason="http_error", upstream_status=upstream_status,
                        auxiliary=auxiliary,
                    )
                except httpx.HTTPError:
                    return self.error(
                        502, "LensNode gateway unavailable", stage="model_gateway", reason="transport_error",
                        auxiliary=auxiliary,
                    )
                except ACPFailure as exc:
                    return self.error(
                        502, "Unsupported LensNode gateway response",
                        stage=exc.stage, reason=exc.reason, auxiliary=auxiliary, **exc.details,
                    )
                except (AttributeError, KeyError, TypeError, ValueError):
                    return self.error(
                        502, "Unsupported LensNode gateway response", stage=stage, reason="invalid_response",
                        auxiliary=auxiliary,
                    )
                if not auxiliary:
                    observe(200, len(payload["messages"]), len(payload.get("tools", [])))
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError as exc:
                    if not auxiliary:
                        log_failure(run_uuid, "response_delivery", "io_error", bridge_status=200, errno=exc.errno)

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}/v1", key
            finally:
                server.shutdown()
                thread.join()
