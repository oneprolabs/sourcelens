"""Run a local read-only code question through an ACP agent."""

import argparse
import asyncio
import contextlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from .bridge import serve_gateway
from .client import ask


def _mac_sandbox(workspace, home, agent, runtime_roots, port):
    """Confine macOS agent reads, writes and network independently of ACP."""

    def paths(kind, values):
        return " ".join(f"({kind} {json.dumps(str(value))})" for value in values)

    allowed_reads = [
        workspace,
        home,
        agent.parent,
        *runtime_roots,
        "/System",
        "/usr/lib",
        "/usr/share",
        "/usr/bin",
        "/bin",
        "/opt/homebrew",
    ]
    profile = f"""
(version 1)
(allow default)
(deny file-read-data (vnode-type REGULAR-FILE))
(allow file-read-data {paths("subpath", allowed_reads)}
    {paths("literal", ["/dev/null", "/dev/urandom", "/private/etc/passwd", "/private/etc/group"])})
(deny file-write*)
(allow file-write* {paths("subpath", [home])} (literal "/dev/null"))
(deny network*)
(allow network-outbound (remote tcp "localhost:{port}"))
"""
    return ["/usr/bin/sandbox-exec", "-p", profile]


def _codex_env(env, base_url, key, model, *, outer_sandbox):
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
                "model_reasoning_effort": "low",
            }
        ),
    }


def main():
    """Run an operator-selected ACP command in an explicitly isolated workspace."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--question", required=True)
    parser.add_argument("--agent", required=True, help="Absolute path to an installed ACP executable")
    parser.add_argument("--agent-arg", action="append", default=[])
    isolation = parser.add_mutually_exclusive_group(required=True)
    isolation.add_argument("--mac-sandbox", action="store_true")
    isolation.add_argument("--launcher-json", help="Externally enforced isolation as a JSON argv prefix")
    parser.add_argument(
        "--runtime-root",
        action="append",
        type=Path,
        default=[],
        help="Additional trusted installation files readable inside the macOS sandbox",
    )
    parser.add_argument("--gateway-url")
    parser.add_argument("--run-uuid")
    parser.add_argument("--model-ref")
    parser.add_argument("--model", help="Codex model name for its local catalog")
    options = parser.parse_args()

    workspace, agent = options.workspace.resolve(), Path(options.agent)
    if not workspace.is_dir() or not agent.is_absolute() or not agent.is_file():
        parser.error("Provide an existing workspace and an absolute ACP executable path")
    if options.mac_sandbox and sys.platform != "darwin":
        parser.error("--mac-sandbox requires macOS")
    try:
        launcher = json.loads(options.launcher_json) if options.launcher_json else []
    except ValueError:
        parser.error("--launcher-json must contain valid JSON")
    if options.launcher_json and (
        not isinstance(launcher, list) or not launcher or not all(isinstance(arg, str) for arg in launcher)
    ):
        parser.error("--launcher-json must be a nonempty JSON array of strings")
    status_codes = []

    def observe(status, messages, tools):
        status_codes.append(status)
        print(f"Responses bridge: HTTP {status}, messages={messages}, tools={tools}", file=sys.stderr)

    if options.gateway_url:
        endpoint = urlsplit(options.gateway_url)
        if endpoint.scheme != "https" and not (
            endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "::1", "localhost"}
        ):
            parser.error("The gateway URL must use HTTPS or loopback HTTP")
        node_token = os.environ.get("SOURCELENS_ACP_NODE_TOKEN")
        if not node_token or not all((options.run_uuid, options.model_ref, options.model)):
            parser.error("Gateway mode requires a Run UUID, model ref, model name, and SOURCELENS_ACP_NODE_TOKEN")
        bridge = serve_gateway(
            options.gateway_url,
            node_token,
            options.model_ref,
            options.run_uuid,
            options.model,
            observe=observe,
        )
    else:
        bridge = contextlib.nullcontext((None, None))

    with tempfile.TemporaryDirectory(prefix="sourcelens-acp-") as directory, bridge as (base_url, key):
        home = Path(directory).resolve()
        codex_home = home / "codex"
        codex_home.mkdir()
        env = {
            "PATH": os.defpath + os.pathsep + "/opt/homebrew/bin" + os.pathsep + "/usr/local/bin",
            "HOME": str(home),
            "CODEX_HOME": str(codex_home),
            "XDG_CONFIG_HOME": str(home),
            "XDG_CACHE_HOME": str(home),
            "TMPDIR": str(home),
        }
        if base_url:
            env = _codex_env(env, base_url, key, options.model, outer_sandbox=options.mac_sandbox)
        if options.mac_sandbox:
            launcher = _mac_sandbox(
                workspace,
                home,
                agent.resolve(),
                [root.resolve() for root in options.runtime_root],
                urlsplit(base_url).port if base_url else 1,
            )
        elif not shutil.which(launcher[0]):
            parser.error("Isolation launcher executable not found")
        try:
            asyncio.run(
                ask(
                    [*launcher, str(agent), *options.agent_arg],
                    workspace,
                    options.question,
                    env,
                    lambda part: print(part, end="", flush=True),
                )
            )
            if base_url and (not status_codes or status_codes[-1] != 200):
                raise RuntimeError("The Responses bridge did not complete successfully")
        except (RuntimeError, TimeoutError, OSError, ValueError) as error:
            parser.exit(1, f"\nACP PoC failed: {error}\n")
        print()


if __name__ == "__main__":
    main()
