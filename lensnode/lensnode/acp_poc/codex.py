"""Codex adapter settings shared by the CLI and LensNode."""

import json


def codex_env(env, base_url, key, model, *, outer_sandbox=False, reasoning_effort="low"):
    """Configure the trusted Codex adapter to use the per-Run bridge."""
    return {
        **env,
        "NO_BROWSER": "1",
        # A nested macOS sandbox cannot start. The outer profile confines all descendants.
        "INITIAL_AGENT_MODE": "agent-full-access" if outer_sandbox else "read-only",
        "DEFAULT_AUTH_REQUEST": json.dumps({"methodId": "api-key"}),
        "CODEX_API_KEY": key,
        "MODEL_PROVIDER": "sourcelens_poc",
        "CODEX_CONFIG": json.dumps(
            {
                "model": model,
                "model_provider": "sourcelens_poc",
                "model_providers": {
                    "sourcelens_poc": {
                        "name": "SourceLens PoC",
                        "base_url": base_url,
                        "wire_api": "responses",
                        "env_key": "CODEX_API_KEY",
                        "request_max_retries": 0,
                        "stream_max_retries": 0,
                    }
                },
                "web_search": "disabled",
                "model_reasoning_effort": reasoning_effort,
            }
        ),
    }
