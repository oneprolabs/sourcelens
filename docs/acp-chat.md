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
saved runtime. The model defaults to the tenant model; choose an override in
**Advanced settings**. Submitted Runs and evaluation batches keep their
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
only to gateway Runs. Switch back to restore the platform configuration. The
personal option is for private, unshared text chat owned by
the signed-in tenant member. Attachments, bound tools, evaluation, automation,
and answer sharing are unavailable in that mode. Codex manages reasoning and
model limits; the platform's thinking and execution budget settings remain
saved for use when the assistant switches back to the gateway.

To provision a pilot:

1. Upgrade the control plane (including workers) and LensNode to this release
   and apply migration `lens.0079_acp_subscription`. On the blue/green stack,
   retire the previous API color before provisioning a subscription. ACP
   opt-ins must be enabled. Personal nodes always require a versioned runtime
   report with a release identifier in `LENSNODE_AGENT_VERSION`, even when the
   separate rollout for versioned platform Runs is paused.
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

To revoke, run `python manage.py configure_acp_subscription <node-uuid> --revoke`
to reject queued starts and retries, then stop the dedicated node to end any
active requests and run `codex logout` in its isolated home. Restart with a new
authorization UUID whenever the login is reprovisioned. Keep a revoked node
dedicated; use a separate node for platform gateway work.

## Blue/green deployment and rollback

Apply migration `lens.0080_runtime_connections` before using managed runtime
connections. On the blue/green stack, retire the previous API color before
binding assistants to managed connections. To allow new ACP opt-ins, run:

```sh
scripts/sourcelensctl.sh enable-acp
```

Before rolling back, run `docker exec sourcelens-api-COLOR python manage.py
configure_acp pause` on the active color to block new opt-ins and personal
subscription Runs. If versioned platform Runs were enabled, run
`python manage.py configure_agent_runtimes pause` there as well. Turn off ACP
on every assistant, and let all submitted ACP Runs finish or cancel them.
Switch assistants using managed connections to the built-in Deep Agents
connection. Drain or cancel active managed connection Runs, and cancel any
unfinished ACP or managed connection evaluation batches.
If an archived assistant has ACP enabled, restore it, turn off ACP, then
archive it again. Run `scripts/sourcelensctl.sh rollback`. It
checks the shared database before switching traffic and refuses to proceed if
ACP or managed runtime bindings or unfinished Runs remain, or if the check cannot complete.
The check keeps opt-ins paused through the switch. To allow them again after a
rollback has been abandoned or a compatible release is active, retire any
previous API color first, then run `scripts/sourcelensctl.sh enable-acp`.
