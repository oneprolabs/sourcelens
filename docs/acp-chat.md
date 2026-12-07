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
only bounded listing and text reads of the selected sources, and does not pass
native Codex tool calls through. Code paths in answers are plain references,
not SourceLens citation records. ACP chat does not use attachments, Skills,
MCP servers, plugins, or checkpoint recovery. The chat shows progress and then
the completed answer.

Other coding agents can reuse the ACP v1 text client. The normal chat integration
currently supports Codex; another adapter must separately connect to the Run
gateway and enforce the same source and tool boundaries before being enabled.
