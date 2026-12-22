# Codex runtime for private assistants

Eligible new tenant assistants use Codex when the deployment allows new opt-ins,
an explicit conversation model is selected, and a compatible LensNode is
available. Other new assistants use Deep Agents. Existing assistants keep their
saved runtime.

Tenant administrators can select **Codex** or **Deep Agents** under
**Assistant management → Assistant details → Runtime configuration → Execution mode**.
Codex is available for eligible private, direct code-analysis and general-chat
assistants. General-chat assistants can use their bound Skills and supported
plugins. Changes take effect for new Runs; submitted Runs retain their selected
runtime.

## LensNode setup

Use the separately published `sourcelens-lensnode-acp` image for the same
release as the application. To build it locally:

```sh
docker build --target acp -f lensnode/Dockerfile -t sourcelens-lensnode:acp .
```

The ACP image includes Codex and its adapter. A node with the trusted adapter
executable at
`LENSNODE_ACP_AGENT_PATH` advertises `acp_code_qa_v1` and
`acp_general_chat_v1`. ACP Runs require a node with the capability matching the
assistant type. [Scheduled automations](automation-integration.md) also require
`acp_automation_v1` and a node that supports protected dispatch.

The ACP client starts a fresh stdio session per Run. The Codex adapter uses an
empty working directory and temporary home. Its loopback Responses bridge uses
the Run's existing model gateway authorization and metering. The assistant's
conversation model determines which upstream model the gateway calls;
`LENSNODE_ACP_CODEX_MODEL` is the model identifier used inside the adapter.
The bridge provides access to the assistant's authorized tools and selected
sources, subject to its retrieval exclusions. Subject documents are
materialized on the node and exposed as read-only sources, and image inputs
are added host-side to the model messages sent through the bridge. ACP Runs
persist their host loop state in the node checkpoint store and resume after a
disconnect when the node advertises `run_checkpoint_resume`; a Run with no
resumable checkpoint must be retried. ACP does not load MCP servers and
rejects requests with `ACP_MCP_UNSUPPORTED`.

## Diagnosing a failed Run

When a Run reports `ACP_RUNTIME_FAILED`, search the logs of its ACP LensNode
for JSON events named `acp.failure` with the same `run_uuid`. Read all matching
events: a bridge failure may be followed by an adapter RPC error for the same
Run. For example, `stage=tool_selection` and `reason=unexpected_tool` identify a
model reply rejected after the model call, while `stage=final_validation` and
`validation_codes=["artifact_delivery_failed"]` identify a failed artifact check.

The events can include bridge and upstream HTTP statuses, the adapter RPC method
and code, an allowlisted stop reason, and verification codes. They do not include
prompts, model replies, tool arguments, attachment paths, or adapter stderr.

## Assistant evaluation

New evaluation batches freeze the assistant's runtime when launched. ACP cases
run on an ACP-capable node within the configured evaluation pool and keep that
runtime on retry. If ACP is turned off on the assistant or no suitable node is
available, pending ACP cases wait for a compatible configuration. They never
switch to Deep Agents.

## Blue/green deployment and rollback

On the blue/green stack, new ACP opt-ins start disabled. Once the release is
active and the previous API color has been retired, allow opt-ins:

```sh
scripts/sourcelensctl.sh enable-acp
```

Before rolling back, run `docker exec sourcelens-api-COLOR python manage.py
configure_acp pause` on the active color to block new opt-ins. Turn off ACP
on every assistant, and let all submitted ACP Runs finish or cancel them.
Cancel any unfinished ACP evaluation batches.
If an archived assistant has ACP enabled, restore it, turn off ACP, then
archive it again. Run `scripts/sourcelensctl.sh rollback`. It
checks the shared database before switching traffic and refuses to proceed if
ACP assistants or unfinished ACP Runs remain, or if the check cannot complete.
The check keeps opt-ins paused through the switch. To allow them again after a
rollback has been abandoned or a compatible release is active, retire any
previous API color first, then run `scripts/sourcelensctl.sh enable-acp`.
