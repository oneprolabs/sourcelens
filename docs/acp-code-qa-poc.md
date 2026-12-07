# ACP read-only code Q&A PoC

This operator-only LensNode module exercises a real ACP coding agent on a
single, explicitly selected source snapshot. This standalone command is
separate from the [private assistant chat integration](acp-chat.md).

```text
ACP client ── stdio / ACP v1 ── codex-acp ── Codex App Server
                                      │
                            Responses over loopback
                                      │
                       PoC bridge ─── LensNode AI gateway
                                      (existing Run and model binding)
```

Install `@agentclientprotocol/codex-acp@2.13.0` in an isolated directory and
use a small synthetic source snapshot. Supply an operator-created development
Run with a RunExecution snapshot bound to the target node and model. Provide
the node credential via `SOURCELENS_ACP_NODE_TOKEN` in the parent process.
From `lensnode/` on macOS:

```sh
python -m lensnode.acp_poc \
  --workspace /path/to/source-snapshot \
  --agent /path/to/install/node_modules/.bin/codex-acp \
  --runtime-root /path/to/install/node_modules \
  --mac-sandbox \
  --gateway-url http://localhost:8000/api/lens/lensnode/ai-gateway/ \
  --run-uuid "$POC_RUN_UUID" --model-ref "$POC_MODEL_REF" \
  --model gpt-5.4 \
  --question 'Trace the calculation across both files and cite the lines.'
```

`--model` names the model from Codex's perspective; it does not select the
provider. The bridge uses the fixed `--model-ref` in the existing Run's
authorized model snapshot. Add the trusted Node executable's installation
directory via `--runtime-root` if needed. The macOS outer sandbox restricts
regular file reads to the snapshot and declared runtime paths, permits writes
only in disposable runtime storage, and allows outbound TCP only to the
bridge port. Codex uses that outer sandbox because macOS cannot start its
nested sandbox. Use only an operator-vetted agent and runtime installation.
The credential is retained by the bridge; the agent receives a temporary
loopback credential.

To try another coding agent, supply its ACP stdio executable and any
`--agent-arg` flags. The client negotiates ACP v1, starts a session, sends
one text prompt, and reads assistant text updates. It advertises no
client filesystem or terminal capabilities and rejects permission
requests. Authentication and model transport remain agent-specific; the
Codex bridge setup is optional. On other operating systems, supply a
trusted `--launcher-json` argv prefix that enforces workspace, write,
network, and process isolation before the agent starts. The caller owns
that boundary; no Linux launcher was validated by this PoC.

The bridge translates stateless text and function calls to the existing
gateway contract, then emits Responses events after each upstream response
is complete. The existing gateway still performs Run/model authorization,
metering, and its configured provider fallback. Native Responses
server-state, tool namespaces/deferred tools, images, and token-level
streaming are outside this subset. The pinned Codex version may attempt
a deferred-tool request before falling back to standard function tools;
unsupported requests get a 400 and make no upstream call. This PoC does not
publish answers to chat, produce verified SourceLens citations, or support
checkpoint recovery.

## Verified locally

- Codex ACP 2.13.0 with bundled Codex 0.172.0 read two synthetic source
  files, calculated a value absent from the prompt, and cited both files.
  The unmodified local SourceLens AI gateway served the model turns with a
  bound DeepSeek V4.1 Flash model. Usage rows were correlated to the same
  Run UUID.
- The macOS profile allowed reading the snapshot and connecting to the
  bridge. Writes to the source, reads outside it (including through a
  symlink), and connections to a second loopback port were rejected.
- A second stdio agent fixture completed a prompt through the generic
  client. OpenCode 2.4.2 negotiated ACP v1 and opened a session in a separate
  temporary home. OpenCode did not start under the Codex-tested macOS
  sandbox, so its model and sandbox behavior remain unvalidated.
