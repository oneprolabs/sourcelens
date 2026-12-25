# Codex runtime

In **Connections → Execution environments**, tenant administrators can create
named connections for the Codex ACP and Deep Agents runtime plugins. Let the
platform choose a compatible LensNode or pin an ordinary LensNode authorized
for the tenant. A pinned node must also satisfy the assistant's existing
node, data placement, and execution requirements.

Select a built-in or configured execution environment when creating an
assistant, or change it under
**Assistants → Assistant details → Runtime → Execution mode**.
The creation form starts with Deep Agents. Existing assistants keep their
saved runtime. For a platform-gateway connection, choose a default gateway model
from the tenant's active shared models in the connection form, or leave it on
the tenant default. The effective model resolves in this order: assistant
override, the model selected for the current conversation, the connection
default, then the tenant default. Submitted Runs and evaluation batches keep
their connection version, fixed target (if any), and model source. Disabling a
connection blocks new Runs, new batches, and retries.

## LensNode setup

Use the separately published `sourcelens-lensnode-acp` image for the same
release as the application. To build it locally:

```sh
docker build --target acp -f lensnode/Dockerfile -t sourcelens-lensnode:acp .
```

The ACP image includes Codex and its adapter. A node with the trusted adapter
executable at `LENSNODE_ACP_AGENT_PATH` advertises the `codex` runtime through
`agent_runtimes_v2` with its supported tasks and profiles. ACP Runs require a
node whose `codex` runtime matches the assistant task and Run profile. The
[ACP report profile](automation-integration.md#执行入口与报告配置) also requires
the `automation` profile and protected dispatch, regardless of how the Run is
triggered.

The ACP client starts a fresh stdio session per Run with the Run workspace as
its working directory and trusted additional directories exposed through the
session. Codex keeps its native shell and file tools, and the bridge also
offers the assistant's authorized Skills, plugins, MCP servers, automation
helpers, and deliverables. Its loopback Responses bridge uses the Run's
existing model gateway authorization and metering. The effective platform model
(assistant override, current conversation selection, connection default, or
tenant default) determines which upstream model the gateway calls;
`LENSNODE_ACP_CODEX_MODEL` is the model identifier used inside the adapter.
The bridge provides access to the assistant's authorized tools and selected
sources, subject to its retrieval exclusions. Subject documents are
materialized on the node and exposed as read-only sources, and
image inputs are added host-side to the model messages sent through the
bridge. ACP Runs persist their host loop state in the node checkpoint store and
resume after a disconnect when the node advertises `run_checkpoint_resume`; a
Run with no resumable checkpoint must be retried.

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

New evaluation batches freeze the assistant's runtime and connection when
launched. Cases use a node in the configured evaluation pool that matches the
frozen runtime and any fixed target. If none is available, pending cases wait.
They keep their runtime and target constraints on retry.

## Tenant-managed Codex subscriptions

**Codex ACP** defaults to the platform gateway. A tenant administrator can create a runtime connection whose model source is **Tenant subscription** and bind one approved, dedicated subscription LensNode to it. The subscription belongs to the tenant connection; end users do not log in, bind a node, or provide credentials. Any user who can use the assistant and the connection can run through that configured subscription.

The connection exposes only the models reported by its authorized subscription node. The assistant or conversation may choose one of those models, or follow the subscription default. The Run freezes the connection version, subscription authorization reference, target node, and resolved model. It does not store provider credentials. A node status change, revoked authorization, or unavailable model blocks new Runs and retries according to the current connection policy.

The tenant administrator provisions the subscription node on a dedicated host or VM, using an unprivileged account with its own isolated workspace and runtime directories. Do not mount shared workspaces, Docker sockets, other users' homes, or platform model credentials.

1. Register and approve a tenant-private LensNode with protected run credentials.
2. Create a fresh absolute directory with mode `0700` on the dedicated node. Set `CODEX_HOME` to that directory and complete the official ChatGPT device-auth flow with `codex login --device-auth`.
3. Run `python manage.py configure_acp_subscription <node-uuid>`. On the node, set `LENSNODE_ACP_SUBSCRIPTION_HOME` and the returned `LENSNODE_ACP_SUBSCRIPTION_ID`. The node probes ACP authentication and reports `acp_subscription_v1` with the authorization status, bounded model catalog, and default model.
4. In **Connections → Execution environments**, choose **Tenant subscription**, bind the verified subscription node, and save the connection. Assistants use that connection directly; they do not need a user authorization step.

The control plane stores the tenant-to-node binding, a rotatable authorization UUID, status, and model catalog. It never stores the ChatGPT credential. Each Run rechecks that the node is online, protected, reports the current authorization UUID, and still exposes the selected model.

The management command provisions or revokes the tenant-scoped node authorization. The runtime connection then owns the node binding and exposes the subscription to assistants through normal tenant access rules. To revoke a configured subscription, disable the connection, run `python manage.py configure_acp_subscription <node-uuid> --revoke`, and log out on the dedicated node before removing its binding.

## Runtime contract upgrade and rollback

The runtime v2 cutover requires migration `lens.0078_runtime_connections`. It
converts existing assistant selections to real connections, removes the old
selector, and adds tenant subscription and model selection fields. Existing
connections stay on the platform-managed gateway, and legacy user
authorizations are not copied. Administrators must authorize a dedicated node
and select **Tenant subscription** explicitly. The control plane and LensNodes
require v2 contracts for all new Runs.

The consolidated migration replaces the eight pre-release migrations: the
original 0078 through 0083 runtime chain plus
`0079_tenant_subscription_connections` and
`0080_tenant_subscription_authorization`. On a database that applied the full
sequence, `manage.py migrate` records the replacement without rerunning those
operations. If a development database applied only part of the sequence, finish
it with the previous checkout before switching to this one.

Drain or cancel active Runs and evaluation batches, pause external submissions
and automation, then stop nginx and the old API, worker, scheduler and
LensNodes. Back up the database and deploy the new API, frontend, worker,
scheduler and LensNodes together. Confirm required nodes report
`agent_runtimes_v2` before reopening submissions. The first cutover cannot use
a live blue/green switch.
When no API slot is running, the installer waits for API startup and migrations
before starting the workers and scheduler. It checks Celery health before
starting nginx and allows time for Beat to save its first dispatch to the
database.
Historical Runs remain readable; start a new Run or evaluation batch instead
of retrying or resuming work created before v2.

Rollback across the cutover requires restoring a matching database backup and
component versions. The normal blue/green rollback checks the target image
against the schema before starting it. See [ADR-002](decisions/002-unified-runtime-contract.md).
