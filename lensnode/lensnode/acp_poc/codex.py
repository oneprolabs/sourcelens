"""Codex adapter settings shared by the CLI and LensNode."""

import json


def codex_env(env, base_url, key, model, *, outer_sandbox=False, reasoning_effort="low"):
    """Configure the trusted Codex adapter to use the per-Run bridge."""
    provider = "sourcelens"
    return {
        **env,
        "NO_BROWSER": "1",
        # The Run workspace is the agent's working directory; the optional outer
        # profile confines descendants on hosts that still isolate the process.
        "INITIAL_AGENT_MODE": "agent-full-access",
        "DEFAULT_AUTH_REQUEST": json.dumps({"methodId": "api-key"}),
        "CODEX_API_KEY": key,
        "MODEL_PROVIDER": provider,
        "CODEX_CONFIG": json.dumps(
            {
                "model": model,
                "model_provider": provider,
                "model_providers": {
                    provider: {
                        "name": "SourceLens",
                        "base_url": base_url,
                        "wire_api": "responses",
                        "env_key": "CODEX_API_KEY",
                        "request_max_retries": 0,
                        "stream_max_retries": 0,
                    }
                },
                "web_search": "live",
                "model_reasoning_effort": reasoning_effort,
            }
        ),
    }
