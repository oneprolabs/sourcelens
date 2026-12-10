# ACP in private assistant chat

Deep Agents remains the default for every assistant. To opt in, open
**Assistant management → Runtime configuration** as a tenant administrator,
select an explicit conversation model, and turn on **ACP runtime**. Only private,
direct code-analysis assistants can opt in. Use the existing chat page to ask
text questions about the selected sources. Turning the switch off takes effect
for new Runs; submitted Runs retain their selected runtime.

Build the opt-in LensNode image:

```sh
docker build --target acp -f lensnode/Dockerfile -t sourcelens-lensnode:acp .
```

This target includes pinned Codex and its ACP adapter. The default image does
not install them. A node with the trusted adapter executable at
`LENSNODE_ACP_AGENT_PATH` advertises `acp_code_qa_v1`. ACP Runs require a node
with that capability and report an error if none is available.

The ACP client starts a fresh stdio session per Run. The Codex adapter uses an
empty working directory and temporary home. Its loopback Responses bridge uses
the Run's existing model gateway authorization and metering. The bridge handles
only bounded listing and text reads of the selected sources, applies the
assistant's retrieval exclusions, and does not pass
native Codex tool calls through. Code paths in answers are plain references,
not SourceLens citation records. ACP chat does not use attachments, Skills,
MCP servers, plugins, or checkpoint recovery. The chat shows progress and then
the completed answer. A brief LensNode reconnect preserves Runs still reported
by the node. If an admitted Run is confirmed lost, the chat asks the user to
retry. Source reads return up to 120 lines per page; the tool reports when its
32 MiB scan limit prevents reaching more lines.

Other coding agents can reuse the ACP v1 text client. The normal chat integration
currently supports Codex; another adapter must separately connect to the Run
gateway and enforce the same source and tool boundaries before being enabled.

## Assistant evaluation

New evaluation batches freeze the assistant's runtime when launched. ACP cases
run on an ACP-capable node within the configured evaluation pool and keep that
runtime on retry. If ACP is turned off on the assistant or no suitable node is
available, pending ACP cases wait for a compatible configuration. They never
switch to Deep Agents. Batches created before ACP evaluation keep Deep Agents.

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
