"""Tenant-scoped shared-node visibility rules."""

from django.db.models import Exists, OuterRef, Q

from lens.models import LensNode, LensNodePolicy, TenantNodePolicy, TenantNodeSelection


def shared_node_grant(tenant_id):
    """Resolve a node override first, then the existing tenant grant."""
    node_policy = LensNodePolicy.objects.filter(node_id=OuterRef("pk"))
    listed = LensNodePolicy.tenants.through.objects.filter(
        lensnodepolicy__node_id=OuterRef("pk"), tenant_id=tenant_id
    )
    whitelist = node_policy.filter(mode=LensNodePolicy.Mode.WHITELIST)
    blacklist = node_policy.filter(mode=LensNodePolicy.Mode.BLACKLIST)
    tenant_policy = TenantNodePolicy.objects.filter(tenant_id=tenant_id)
    legacy_grant = TenantNodePolicy.nodes.through.objects.filter(
        tenantnodepolicy__tenant_id=tenant_id, lensnode_id=OuterRef("pk")
    )
    return (
        (Exists(whitelist) & Exists(listed))
        | (Exists(blacklist) & ~Exists(listed))
        | (~Exists(node_policy) & (~Exists(tenant_policy) | Exists(legacy_grant)))
    )


def nodes_granted_to_tenant(tenant_id, queryset=None):
    """Limit nodes to the platform grant; absent policies retain legacy access.

    A None tenant denotes a platform-scoped operation, not a tenant grant.
    """

    if queryset is None:
        queryset = LensNode.objects.all()
    if tenant_id is None:
        return queryset
    queryset = queryset.filter(owner_tenant__isnull=True)
    return queryset.filter(shared_node_grant(tenant_id))


def nodes_available_to_tenant(tenant_id, queryset=None):
    """Return owned private nodes and selected shared nodes within the grant."""
    if queryset is None:
        queryset = LensNode.objects.all()
    if tenant_id is None:
        return queryset.filter(owner_tenant__isnull=True)
    selection = TenantNodeSelection.objects.filter(tenant_id=tenant_id)
    selected = TenantNodeSelection.nodes.through.objects.filter(
        tenantnodeselection__tenant_id=tenant_id,
        lensnode_id=OuterRef("pk"),
    )
    shared = Q(owner_tenant__isnull=True) & shared_node_grant(tenant_id) & (~Exists(selection) | Exists(selected))
    return queryset.filter(
        Q(owner_tenant_id=tenant_id, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED) | shared
    )
