# Low-memory deployment and rollback drill

This is a release-candidate procedure, not authorization to deploy on a host whose
memory headroom has not been established. Use `scripts/install.sh --local <tag>`
for the reviewed local candidate and `scripts/sourcelensctl.sh rollback-full` to
restore the API, UI, worker and scheduler. Both commands share the deploy lock.

## Before the release

1. Verify the candidate and previous API/UI/worker/scheduler images are retained
   locally and have an independently recoverable copy; compare image IDs and
   version labels. The timeout candidate currently exists only on one host.
2. Verify schema compatibility in both directions, including tasks published by
   each API and scheduler to the other worker version. Check active runs and plan
   for graceful worker shutdown; rolling back does not reverse database writes,
   retract messages or undo already failed tasks.
3. Confirm the live color, image versions, baseline errors, queue lengths and
   process memory under representative traffic. Estimate the peak of starting a
   new slot, replacing workers and running the rollback management command,
   including headroom for other applications. Set a floor from those measurements;
   the sample values in automated tests are not production thresholds.
4. Run `docker compose --dry-run` with the exact `COMPOSE_FILE`, `APP_VERSION`,
   environment, profiles and services used in each installer and rollback step.
   Verify PostgreSQL, Redis, LensNode and nginx will not be recreated unexpectedly.
   A shared `.env` change can alter their Compose configuration hashes. Do not
   print or commit environment files or secret-bearing rendered configuration.
5. For this host, protect existing PostgreSQL and LensNode environment using
   service-specific temporary env files generated from the current `.env` and
   running container values for changed keys, with restrictive permissions and
   cleanup. Pin the live LensNode image and version in a Compose override and
   confirm the dry-run is clean. Also verify nginx and API/UI rollback dry-runs;
   changing environment entries alone may still trigger recreation.
6. Provision external monitoring and an operator for the entire operation. Ensure
   the deployment path's local scripts are the tested candidate and secure any
   temporary override and env files for the whole operation, including rollback.

## Gates and state transitions

Set both `DEPLOY_MIN_AVAILABLE_MIB` and `DEPLOY_MAX_PSI_FULL_AVG10` to reviewed
values. On Linux the scripts read `/proc/meminfo` and `/proc/pressure/memory`;
missing or invalid pressure data fails closed. These are instantaneous samples,
not memory reservations or a way to interrupt an operation already in progress.
Use separate continuous monitoring and halt if the chosen safety criteria fail.
Never lower the floor merely to force a release through.

| Stop point | State to inspect and recovery |
| --- | --- |
| Before infrastructure, image sync or new slot | Existing slot remains active. Confirm no earlier side effects before retrying. |
| Before runtime roll | Old slot serves traffic; new slot may be running. Inspect and retire the new slot if needed under the deployment lock. |
| Before traffic switch or nginx validation/reload failure | Old slot serves traffic; worker/scheduler may already be new. Restore their previous images explicitly with the tested Compose override and `APP_VERSION` using `sourcelensctl.sh recreate workers` and `recreate scheduler`, then verify health and task compatibility. Do not invoke color rollback: traffic has not switched. |
| After traffic switch | Read `.active_color`, nginx upstream and actual images; do not infer state from the command's exit code. Use `rollback-full` only after checking compatibility and available memory. |
| During `rollback-full` after API/UI switch | The old API/UI is active but worker/scheduler may be mixed or new. Do not repeat `rollback-full`, which would switch direction. Restore each runtime service explicitly to the old version, inspect image IDs and verify consumption. |

The installer preserves the old slot for its observation window before retiring
it. Rollback leaves the outgoing slot running for inspection. The resource gate
runs before the rollback check, starting its target slot, switching traffic and
restoring workers. A failed gate stops the command at that point; it does not
restore earlier stages. The full rollback checks all four target image references
locally before changing traffic and disables pulls, but a container failure can
still leave a partial rollback. It does not roll back LensNode, schema, data or
external effects. Verify image identities, HTTP and queue health, worker consumer
readiness, task execution and business results after each stage.

Locks are never taken over merely because five minutes elapsed. If a lock remains,
verify the owner and operation state before manually removing a stale lock.
