"""Ephemeral loopback adapter for an existing Run-bound LensNode gateway."""

import contextlib
import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from .responses import gateway_payload, response_events

MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_MODEL_CALLS = 16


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
):
    """Expose only Responses on loopback; never pass the node token to the agent."""
    key = secrets.token_urlsafe(32)
    call_lock = threading.Lock()
    calls = 0
    with httpx.Client(
        timeout=timeout, trust_env=False, verify=verify
    ) as upstream:

        def call_model(payload):
            nonlocal calls
            with call_lock:
                if calls >= MAX_MODEL_CALLS:
                    raise ValueError("ACP model call limit reached")
                calls += 1
            headers = {
                "Authorization": f"Bearer {node_token}",
                "Accept-Encoding": "identity",
            }
            with upstream.stream(
                "POST", url, json=payload, headers=headers
            ) as result:
                result.raise_for_status()
                if (
                    result.headers.get("Content-Encoding", "identity").lower()
                    != "identity"
                ):
                    raise ValueError(
                        "Unsupported LensNode gateway response encoding"
                    )
                body = bytearray()
                for chunk in result.iter_raw(chunk_size=64 * 1024):
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise ValueError(
                            "LensNode gateway response is too large"
                        )
                    body.extend(chunk)
                return json.loads(body)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def error(self, status, message):
                observe(status, 0, 0)
                data = json.dumps({"error": {"message": message}}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                self.connection.settimeout(10)
                if self.path != "/v1/responses":
                    return self.error(404, "Unknown endpoint")
                if not hmac.compare_digest(
                    self.headers.get("Authorization", "").encode(),
                    f"Bearer {key}".encode(),
                ):
                    return self.error(401, "Invalid PoC credential")
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= MAX_REQUEST_BYTES:
                        return self.error(
                            413, "Invalid Responses request size"
                        )
                    params = json.loads(self.rfile.read(length))
                    payload = gateway_payload(params, model_ref, run_uuid)
                except (
                    ValueError,
                    AttributeError,
                    KeyError,
                    TypeError,
                    TimeoutError,
                ):
                    return self.error(400, "Unsupported Responses request")
                try:
                    reply = (
                        complete(payload, call_model)
                        if complete is not None
                        else call_model(payload)
                    )
                    events = list(response_events(reply, model))
                except httpx.HTTPStatusError as exc:
                    upstream_status = exc.response.status_code
                    status = (
                        upstream_status
                        if upstream_status in {401, 403, 404, 409, 429}
                        else 502
                    )
                    return self.error(
                        status,
                        f"LensNode gateway returned HTTP {upstream_status}",
                    )
                except httpx.HTTPError:
                    return self.error(502, "LensNode gateway unavailable")
                except (ValueError, KeyError, TypeError):
                    return self.error(
                        502, "Unsupported LensNode gateway response"
                    )
                body = "".join(
                    f"event: {event['type']}\ndata: {json.dumps({**event, 'sequence_number': index})}\n\n"
                    for index, event in enumerate(events)
                ).encode()
                observe(
                    200,
                    len(payload["messages"]),
                    len(payload.get("tools", [])),
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}/v1", key
            finally:
                server.shutdown()
                thread.join()
