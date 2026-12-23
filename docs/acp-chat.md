# Codex runtime

In **Connections → Runtime connections**, tenant administrators can create
named connections for the Codex ACP and Deep Agents runtime plugins. Let the
platform choose a compatible LensNode or pin an ordinary LensNode authorized
for the tenant. A pinned node must also satisfy the assistant's existing
node, data placement, and execution requirements.

Select a built-in or configured runtime connection when creating an assistant,
or change it under
**Assistant management → Assistant details → Runtime configuration → Execution mode**.
The creation form starts with Deep Agents. Existing assistants keep their
saved runtime. In a managed connection's **Advanced settings**, choose a default
gateway model from the tenant's active shared models. An assistant's model
override takes precedence, followed by the connection default and the tenant
default. Submitted Runs and evaluation batches keep their
connection version, fixed target (if any), and model source. Disabling a
connection blocks new Runs, new batches, and retries.

## LensNode setup

Use the separately published `sourcelens-lensnode-acp` image for the same
release as the application. To build it locally:

```sh
docker build --target acp -f lensnode/Dockerfile -t sourcelens-lensnode:acp .
```

The ACP image includes Codex and its adapter. A node with the trusted adapter
executable at `LENSNODE_ACP_AGENT_PATH` advertises one or more of
`acp_code_qa_v1`, `acp_general_chat_v1`, and `acp_automation_v1`. Any
advertised ACP capability runs ACP for every assistant task.

The ACP client starts a fresh stdio session per Run with the Run workspace as
its working directory and trusted additional directories exposed through the
session. Codex keeps its native shell and file tools, and the bridge also
offers the assistant's authorized Skills, plugins, MCP servers, automation
helpers, and deliverables. Its loopback Responses bridge uses the Run's
existing model gateway authorization and metering. The assistant's explicit
conversation model or the tenant default model determines which upstream model
the gateway calls; `LENSNODE_ACP_CODEX_MODEL` is the model identifier used
inside the adapter. The bridge provides access to the assistant's authorized
tools and selected sources, subject to its retrieval exclusions. Subject
documents are materialized on the node and exposed as read-only sources, and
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

## Personal Codex subscriptions

**Codex ACP** defaults to the platform gateway. When its runtime connection
allows personal subscriptions, the assistant's owner can select **Personal
subscription** under **Advanced settings → Model source** once their personal
LensNode reports a ChatGPT login. The connection's platform LensNode applies
only to gateway Runs. The **Codex subscription model** picker contains only
options reported by the authorized Codex adapter. Select a model or follow
Codex's default; the Run freezes the resolved model when Codex reports it.
Switching back restores the platform configuration and retains the separate
subscription selection. The
personal option is for private, unshared text chat owned by
the signed-in tenant member. Attachments, bound tools, evaluation, automation,
and answer sharing are unavailable in that mode. Codex manages reasoning and
model limits; the platform's thinking and execution budget settings remain
saved for use when the assistant switches back to the gateway.

To provision a pilot:

1. Complete the [runtime v2 cutover](#runtime-contract-upgrade-and-rollback).
   The personal node must advertise Codex with the instance-managed model
   mode and a release identifier in `LENSNODE_AGENT_VERSION`.
2. Register and approve a **new private LensNode** in the member's tenant.
   Use `POST /api/lens/admin/lensnodes/private/` with
   `{"name":"Personal Codex","protected_run_start":true}` to obtain its one-time
   protected node credential. Run the pinned ACP image on a dedicated host
   or VM for this member, as an unprivileged account with its own writable
   workspace and runtime directories. Do not mount shared workspaces,
   Docker sockets, other users' homes, or platform model credentials.
3. Under that account create a fresh absolute directory with mode `0700`
   on the dedicated node. Set `CODEX_HOME` to that directory when running
   `codex login --device-auth` and `codex login status`. The member completes the
   official ChatGPT sign-in flow. Keep that directory on the node, leave it
   free of custom Codex config or tools, and set
   `LENSNODE_ACP_SUBSCRIPTION_HOME` to the same path in the node service.
4. Bind the member's numeric Django user ID using the command below. Copy the
   printed non-secret `LENSNODE_ACP_SUBSCRIPTION_ID` into the node service
   configuration, restart the node, and refresh the assistant settings.

   ```sh
   python manage.py configure_acp_subscription <node-uuid> --user <user-id>
   ```

The status reflects the adapter's last login check when it connected. It
does not attest to subscription quota or billing. Each Run verifies ChatGPT
authentication again before sending the prompt. Before enabling a pilot for a
real member, verify a text request using that member's approved login and
check usage in their ChatGPT account; a successful handshake alone is not a
billing test. The platform does not meter personal Codex responses.

If the dedicated node needs an outbound HTTPS proxy to reach OpenAI, set
`HTTPS_PROXY` and `NO_PROXY` for both the login command and the LensNode service.
Keep the SourceLens control plane and loopback addresses in `NO_PROXY`.

To revoke, run `python manage.py configure_acp_subscription <node-uuid> --revoke`
to reject queued starts and retries, then stop the dedicated node to end any
active requests and run `codex logout` in its isolated home. Restart with a new
authorization UUID whenever the login is reprovisioned. Keep a revoked node
dedicated; use a separate node for platform gateway work.

## Runtime contract upgrade and rollback

The runtime v2 cutover requires migration `lens.0078_runtime_connections`. It
converts existing assistant selections to real connections, removes the old
selector, and adds the personal subscription and model selection fields. The
control plane and LensNodes require v2 contracts for all new Runs.

The consolidated migration replaces the six pre-release migrations numbered
0078 through 0083. On a database that applied the full sequence, `manage.py
migrate` records the replacement without rerunning those operations. If a
development database applied only part of the sequence, finish it with the
previous checkout before switching to this one.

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
