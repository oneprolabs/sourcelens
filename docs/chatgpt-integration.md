# SourceLens ChatGPT integration

The connector is disabled unless a public HTTPS origin and a registered OAuth
client are configured. SourceLens web sign-in authenticates the user; the
consent page never receives the password. Only active tenant members can
connect. OAuth grants are bound to the member, OAuth client and MCP resource,
and are separate from ordinary API credentials. New work uses the existing
assistant session and Run services.

The initial connector offers `list_assistants`, `ask_assistant`, and
`get_run_result`. It uses direct assistants and text only. Each call checks
the user's current assistant permissions within their tenant. Users can connect
with no available assistants and use them as soon as they gain access. Removing
access hides the assistant and blocks both new requests and historical results.
Session and Run references resolve only within the current grant.
A session reference must be passed explicitly to continue a conversation.
The integration does not expose output files or tool traces.

`list_assistants` returns up to 100 assistants per page. Pass its `next_cursor`
as `cursor` to fetch the next page until `next_cursor` is absent.

`get_run_result` returns up to 12,000 characters of answer text per call.
If `answer_truncated` is true, call it again with the same `run_reference`
and pass `next_offset` as `offset`. Append each answer segment until
`answer_truncated` is false. Offsets count Unicode characters in the answer
after inline source markers are removed. Citation metadata is returned only
when the assistant's current citation display setting is enabled.

## Enable in a deployment

Apply the Django migrations and deploy the matching API, Celery worker,
frontend, nginx and LensNode. Keep the connector disabled until all API and
worker replicas have the new code and the chosen LensNodes report
`chatgpt_read_only_v1`. For a rolling upgrade, don't enable the connector
while a previous worker can still consume its Runs.

Set these backend environment variables:

| Variable | Value |
| --- | --- |
| `CHATGPT_ORIGIN` | Canonical public HTTPS origin for both the site and MCP API |
| `CHATGPT_CLIENT_ID` | Registered OAuth client ID |
| `CHATGPT_CLIENT_SECRET` | Random client secret stored with deployment secrets |
| `CHATGPT_REDIRECT_URI` | Exact callback ChatGPT supplies; no wildcard |

The public MCP URL is `<origin>/api/mcp/assistants`. ChatGPT discovers OAuth at
`/.well-known/oauth-protected-resource/api/mcp/assistants` and
`/.well-known/oauth-authorization-server`. The issuer advertises the
`/api/oauth/authorize`, `/api/oauth/token`, and `/api/oauth/revoke` endpoints.
The SourceLens web consent page remains at `/chatgpt/connect`. Connections
created with the former preview MCP URL must be recreated because their
tokens are bound to the old resource. Create a private custom MCP
plugin in ChatGPT, select OAuth, and provide the registered client credentials
and `assistants:use` scope. ChatGPT sends the resource URL in the authorization
request and uses PKCE S256 and `client_secret_post`.

Eligible assistants are enabled, active, direct assistants in the member's
tenant. They must have an explicit LensNode that reports the read-only
capability; the connector does not choose a node automatically. SourceLens
assistant permissions decide which of these assistants each user can use. The runtime preserves the assistant's model, instructions
and scoped data sources. It ignores Skills, external MCP servers, plugins and
subagents and restricts agent tools to reading the workspace and planning.
An assistant that requires an external tool may give a more limited answer
through ChatGPT.

Existing OAuth grants continue to work without reauthorization and follow
current permissions. The API ignores the old `CHATGPT_ASSISTANTS` setting and
any saved assistant snapshots. Existing database fields are retained for
compatibility with older API replicas. Keep the old setting in deployment
configuration during the rollback window if rolling back to a release that
still reads it; that release will enforce the old snapshots again. Grants
created by the new release have no snapshot and need reauthorization after
such a rollback.

Keep the API behind a private reverse proxy that overwrites `X-Real-IP`;
authorization attempts are limited per client IP using the shared cache.

## Verify and roll back

Use a dedicated test tenant and synthetic data. Sign in from ChatGPT, grant
consent, and use all three tools from one ChatGPT conversation. Record the
completed Run UUID and check its execution snapshot and returned answer.
Verify that another grant cannot read it, and that a revoked grant is refused.
Add and remove access to a private test assistant and verify the same OAuth grant
sees both changes. Check that it cannot list or start a foreign tenant assistant.
Use the same test for staged upgrades of the worker and LensNode.
Include a separate approved assistant with a synthetic data source and check
that a known excerpt is returned with its citation. A plain chat reply cannot
verify the source-retrieval path or the scope of its reads.

Access tokens expire after 15 minutes. Refresh tokens rotate and cannot outlive
the 30-day grant. The OAuth revocation endpoint invalidates both tokens.
Disabling a member or removing assistant access also stops subsequent calls.
Turn off the connector by removing its configured client on all API replicas;
revoke existing grant rows before reusing the same client configuration if
those grants should stay disconnected. Keep the database migration applied
during rollback because its changes are additive. Disable the
`lens-chatgpt-expired-authorizations` periodic task before restoring workers
that predate the connector. Re-enable the task when compatible workers return.

The initial verification used an isolated stack on the preview host and a
deterministic test model. ChatGPT completed the normal SourceLens sign-in and
consent flow and invoked all three tools. Run
`edd0e5ae-3bda-4a9d-a56e-b0ef95afc461` returned `PREVIEW-7284` with the
read-only execution policy recorded. The shared preview release was unaffected.

## Email code login on an isolated preview

If the preview gateway filters API paths, allow the existing
`/api/v1/auth/login/send-code` and `/api/v1/auth/login/verify-code` endpoints
when email delivery is configured. Set `LOGIN_CODE_ALLOWED_EMAILS` to the
comma-separated test addresses. An explicit empty value denies email code
login for every address; omitting the variable preserves existing behavior.
Keep SMTP credentials in deployment secrets. Provision the approved user with
an active membership and access to the test assistant before authorizing the
connector.
