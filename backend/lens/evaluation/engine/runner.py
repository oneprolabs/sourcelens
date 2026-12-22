"""Evaluation node selection and capacity helpers."""

from lens.models import GlobalSetting, LensNode, Run
from lens.node_access import nodes_available_to_tenant
from lens.runtime_capabilities import match_runtime
from lens.runtime_connections import SUBSCRIPTION_LABEL

_ACTIVE_RUN_STATUSES = (
    Run.Status.QUEUED,
    Run.Status.RUNNING,
    Run.Status.STREAMING,
)


def evaluation_execution_pool():
    """Return the explicitly configured execution pool, defaulting to shared nodes."""

    value = GlobalSetting.objects.filter(key="evaluation.execution_pool").values_list("value", flat=True).first()
    return LensNode.Pool.DEFAULT if value is None else value


def evaluation_node_capacity(node):
    """Return the remaining evaluation slots on one LensNode.

    The quota bounds evaluation runs only, regardless of the node pool, so a
    fallback on a shared default node still cannot flood production traffic.
    """

    if node is None:
        return 0
    active = Run.objects.filter(
        lensnode=node,
        source=Run.Source.EVALUATION,
        status__in=_ACTIVE_RUN_STATUSES,
    ).count()
    return max(int(node.evaluation_concurrency_limit or 0) - active, 0)


def evaluation_candidate_nodes(
    assistant=None, *, tenant_id=None, require_acp=None, agent_runtime=None, connection_node_uuid=None,
):
    """Return online candidates from the configured pool without cross-pool fallback."""

    if require_acp is None:
        require_acp = assistant is not None and bool(assistant.use_acp)

    pool = evaluation_execution_pool()
    online = LensNode.objects.filter(
        pool=pool,
        status=LensNode.Status.ONLINE,
        enrollment_status__in=LensNode.approved_statuses(),
        token_revoked=False,
        acp_subscription_only=False,
    ).exclude(labels__has_key=SUBSCRIPTION_LABEL)
    online = nodes_available_to_tenant(tenant_id, online)
    if connection_node_uuid:
        online = online.filter(uuid=connection_node_uuid)
    if require_acp and agent_runtime is None:
        from lens.services import acp_runtime_label_filter

        online = online.filter(acp_runtime_label_filter())
    if pool == LensNode.Pool.DEFAULT and assistant is not None and assistant.lensnode_id and agent_runtime is None:
        bound = online.filter(pk=assistant.lensnode_id).first()
        return [bound] if bound is not None else []
    if assistant is not None and pool == LensNode.Pool.DEFAULT:
        from lens.services import _compatible_execution_lensnodes, supports_acp_runtime

        return [
            node
            for node in _compatible_execution_lensnodes(
                assistant, run_source=Run.Source.USER, tenant_id=tenant_id, connection_node_uuid=connection_node_uuid,
            )
            if node.pool == pool
            and (not assistant.lensnode_id or node.pk == assistant.lensnode_id)
            and (
                bool(match_runtime(node, agent_runtime)) if agent_runtime is not None
                else not require_acp or supports_acp_runtime(node, assistant.capability)
            )
        ]
    if assistant is not None:
        from lens.services import _bound_datasource_lensnode_ids

        datasource_nodes = _bound_datasource_lensnode_ids(assistant)
        if datasource_nodes is not None:
            online = online.filter(pk__in=datasource_nodes)
    nodes = list(online)
    if agent_runtime is not None:
        nodes = [node for node in nodes if match_runtime(node, agent_runtime)]
    if assistant is not None and assistant.lensnode_id:
        nodes.sort(key=lambda node: node.pk != assistant.lensnode_id)
    return nodes


def evaluation_nodes_with_capacity():
    """Return online nodes that still have a free evaluation slot."""

    return [node for node in evaluation_candidate_nodes() if evaluation_node_capacity(node) > 0]


def select_evaluation_lensnode():
    """Select the least-loaded candidate node or return ``None`` for queueing."""

    nodes = evaluation_nodes_with_capacity()
    if not nodes:
        return None
    return sorted(
        nodes,
        key=lambda node: (-evaluation_node_capacity(node), node.created_at),
    )[0]


def destination_nodes_with_capacity(
    assistant, *, tenant_id=None, require_acp=None, agent_runtime=None, connection_node_uuid=None,
):
    """Return candidate nodes with capacity, drained and sorted for dispatch."""

    available = [
        node
        for node in evaluation_candidate_nodes(
            assistant, tenant_id=tenant_id, require_acp=require_acp, agent_runtime=agent_runtime,
            connection_node_uuid=connection_node_uuid,
        )
        if evaluation_node_capacity(node) > 0
    ]
    return sorted(
        available,
        key=lambda node: (
            0 if node.pool == LensNode.Pool.EVALUATION else 1,
            -evaluation_node_capacity(node),
            node.created_at,
        ),
    )
