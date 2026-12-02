# Tenant storage layout

Storage keys and node-local paths are derived from the owning tenant UUID
recorded by the control plane. The logical layout below is relative to
each store's configured root.

| Store | Path under the configured root |
| --- | --- |
| Backend media: new item data | `tenants/<tenant_uuid>/datasources/<datasource_uuid>/items/<item_key>/` |
| Backend media: immutable datasource versions | `tenants/<tenant_uuid>/datasources/<datasource_uuid>/versions/<version_uuid>/` |
| LensNode workspace: node-managed sync and upload data | `tenants/<tenant_uuid>/datasources/<datasource_uuid>/` |
| LensNode workspace: durable checkpoints | `tenants/<tenant_uuid>/checkpoints/lensnode.sqlite` |
| LensNode runtime root: ordinary Session and Run files | `tenants/<tenant_uuid>/sessions/<session_uuid>/runs/<run_uuid>/` |

The development Compose stack places the scoped layout under `/workspace`
and keeps the legacy checkpoint database under `/runtime/checkpoints`.
A delegated Run follows its parent's namespace and is stored under the
parent Run when its Session and Run are known. Run datasource mounts
continue to use the sources selected by the control plane. Node-local
sync directories are live copies; the immutable media version layout
does not change how LensNode selects the contents of a live copy.

## Path factories

`DatasourceMediaPaths.for_datasource()` generates relative Django media
keys and opens existing keys in the same datasource scope. The catalog,
version publisher, download and deletion all use the same resolver.
Django's node target references remain compatible with older LensNodes;
they do not define where a tenant's managed copy lands.

LensNode creates an immutable `TenantPaths` from its configured roots and
the authenticated tenant identifier at admission. Runtime preparation,
datasource commands, checkpoints, and maintenance reuse this scope.
Plugin entrypoints continue to receive a local workspace string. No
backend host path is sent to LensNode for a node-managed resource.
Node-wide cancellation fences still use their original node-wide paths.

## Compatibility and rollout

Apply the Django migration and update API, worker and LensNode together.
LensNode advertises `tenant_storage_v1` on connection. An older node
continues to use the legacy layout; a scoped Run cannot resume on an
older node. A Run pins its layout when first dispatched. An in-flight
Run whose snapshot predates the rollout resumes from its legacy path.
The legacy checkpoint directory setting continues to apply to legacy
runs.

Existing media keys and existing node-managed datasource copies remain
readable in place. The node only falls back to an existing local copy
identified by the authorized datasource UUID. Explicitly configured
managed-workspace sources remain at their existing paths; the reserved
tenant namespace cannot be selected via ordinary directory browsing or
by typing a path. Existing Session directories may coexist with a new
scoped directory for the same Session: cleanup of that Session targets
its recorded tenant and its original legacy path.

There is no automatic bulk move. Before retiring legacy storage:

1. Inventory legacy media keys, datasource UUIDs on each LensNode and
   Session paths using the database as the source of ownership. Record
   the actual mounted paths, including configured checkpoint locations.
   Leave any unowned or ambiguous data in place for review.
2. Stop writes to the paths being moved and back them up. Check
   active and resumable Runs, and preserve the legacy checkpoint store
   until they have completed or expired.
3. Verify copies and their relative links before changing a reference
   or retiring a legacy path. Check version downloads, datasource
   listings, Session artifacts and a representative question per
   affected tenant. Keep a rollback copy until verification is complete.

Roll back readers before retiring any paths only if they can still read
the data they need. In particular, an older LensNode knows neither
scoped runtime paths nor scoped live datasource copies. Preserve a
compatible node until those Runs finish; do not remove or rename tenant
directories as part of rollback.

## Execution boundary

The directory layout gives resources a physical owner. Agent access
still depends on the approved datasource mounts and execution policy.
The shared trusted-container execution mode can access the volumes
available to its process; tenant paths alone do not isolate shell
commands. Use isolated execution or disable shell tools for tenants
that must not share a trust boundary.
