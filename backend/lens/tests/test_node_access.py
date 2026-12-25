"""Shared-node policy compatibility and tenant isolation."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantDelegation, TenantMembership
from lens.datasource.routing import DatasourceRoutingError, prepare_run_datasources
from lens.datasource.services import (
    DataSourceDispatchError,
    delete_datasource_upload,
    dispatch_datasource_conversion_async,
    dispatch_datasource_sync_async,
    list_datasource_files,
    resolve_datasource_lensnode,
)
from lens.evaluation.engine.batch import create_evaluation_run, start_evaluation_run
from lens.evaluation.engine.runner import evaluation_candidate_nodes
from lens.models import (
    Assistant,
    DataSource,
    EvaluationCase,
    EvaluationDataset,
    GlobalSetting,
    LensNode,
    Run,
    RunExecution,
    Session,
    TenantNodePolicy,
    LensNodePolicy,
    TenantNodeSelection,
)
from lens.node_access import nodes_available_to_tenant
from lens.runtime_capabilities import runtime_requirement
from lens.tests.runtime_fixtures import runtime_node
from lens.services import (
    LensNodeDispatchError,
    assistant_supports_document_attachments,
    create_execution_run,
    dispatch_run_to_lensnode,
    resume_awaiting_run,
    resume_awaiting_runs_for_lensnode,
    select_execution_lensnode,
)
from lens.tasks import (
    describe_datasource_conversion_recovery,
    register_datasource_conversion_task,
    resume_datasource_conversion,
)


class TenantNodeAccessTests(TestCase):
    """Node policies are independent and distinguish absent from empty."""

    def setUp(self):
        self.legacy = Tenant.objects.create(name="Legacy", slug="legacy-node-policy")
        self.restricted = Tenant.objects.create(name="Restricted", slug="restricted-node-policy")
        self.other = Tenant.objects.create(name="Other", slug="other-node-policy")
        self.first = LensNode.objects.create(name="First")
        self.second = LensNode.objects.create(name="Second")
        self.policy = TenantNodePolicy.objects.create(tenant=self.restricted)
        self.policy.nodes.add(self.first)
        TenantNodePolicy.objects.create(tenant=self.other).nodes.add(self.second)

    def ids(self, tenant):
        return set(nodes_available_to_tenant(tenant.pk).values_list("pk", flat=True))

    def test_legacy_and_platform_access_are_unchanged(self):
        expected = {self.first.pk, self.second.pk}
        self.assertEqual(self.ids(self.legacy), expected)
        self.assertEqual(set(nodes_available_to_tenant(None).values_list("pk", flat=True)), expected)

    def test_grants_are_isolated_and_respect_existing_queryset_filters(self):
        self.assertEqual(self.ids(self.restricted), {self.first.pk})
        self.assertEqual(self.ids(self.other), {self.second.pk})
        filtered = nodes_available_to_tenant(self.restricted.pk, LensNode.objects.filter(pk=self.second.pk))
        self.assertFalse(filtered.exists())

    def test_empty_policy_denies_all_and_grant_changes_take_effect(self):
        self.policy.nodes.clear()
        self.assertEqual(self.ids(self.restricted), set())
        self.policy.nodes.add(self.second)
        self.assertEqual(self.ids(self.restricted), {self.second.pk})

    def test_deleting_a_node_removes_only_its_grant(self):
        self.first.delete()
        self.assertEqual(self.ids(self.restricted), set())
        self.assertEqual(self.ids(self.other), {self.second.pk})

    def test_selection_intersects_the_grant_and_distinguishes_empty_from_absent(self):
        selection = TenantNodeSelection.objects.create(tenant=self.restricted)
        self.assertEqual(self.ids(self.restricted), set())
        selection.nodes.add(self.first, self.second)
        self.assertEqual(self.ids(self.restricted), {self.first.pk})
        self.policy.nodes.set([self.second])
        self.assertEqual(self.ids(self.restricted), {self.second.pk})
        selection.nodes.remove(self.second)
        self.assertEqual(self.ids(self.restricted), set())
        self.assertEqual(self.ids(self.other), {self.second.pk})
        selection.delete()
        self.assertEqual(self.ids(self.restricted), {self.second.pk})

    def test_private_nodes_belong_only_to_the_owner_and_bypass_shared_selection(self):
        private = LensNode.objects.create(
            name="Private", owner_tenant=self.restricted, enrollment_status="private_approved"
        )
        TenantNodeSelection.objects.create(tenant=self.restricted)
        self.policy.nodes.add(private)
        self.assertEqual(self.ids(self.restricted), {private.pk})
        self.assertEqual(self.ids(self.other), {self.second.pk})
        self.assertNotIn(private.pk, self.ids(self.legacy))
        self.assertNotIn(private.pk, nodes_available_to_tenant(None).values_list("pk", flat=True))

    def test_node_policy_overrides_legacy_tenant_grants(self):
        """A node whitelist or blacklist is evaluated at the shared node boundary."""
        allow = Tenant.objects.create(name="Node allow", slug="node-allow")
        deny = Tenant.objects.create(name="Node deny", slug="node-deny")
        TenantNodePolicy.objects.create(tenant=allow)
        policy = LensNodePolicy.objects.create(node=self.first, mode=LensNodePolicy.Mode.WHITELIST)
        policy.tenants.add(allow)
        self.assertEqual(self.ids(allow), {self.first.pk})
        self.assertEqual(self.ids(deny), {self.second.pk})
        policy.mode = LensNodePolicy.Mode.BLACKLIST
        policy.save(update_fields=["mode"])
        policy.tenants.set([deny])
        self.assertNotIn(self.first.pk, self.ids(deny))
        self.assertIn(self.first.pk, self.ids(allow))


class TenantNodeExecutionTests(TestCase):
    """Selection and dispatch use the work's tenant, including shared assistants."""

    def setUp(self):
        self.tenant = Tenant.objects.create(name="Execution", slug="execution-node-policy")
        self.user = get_user_model().objects.create_user(username="node-policy-user")
        self.first = runtime_node(
            name="First",
            status="online",
            enrollment_status="approved",
            tasks=[{"name": "knowledge_qa"}],
        )
        self.second = runtime_node(
            name="Second",
            status="online",
            enrollment_status="approved",
            tasks=[{"name": "knowledge_qa"}],
        )
        self.assistant = Assistant.objects.create(
            name="Shared", slug="shared-node-policy", selected_task="knowledge_qa"
        )
        self.session = Session.objects.create(tenant=self.tenant, assistant=self.assistant, user=self.user)
        self.policy = TenantNodePolicy.objects.create(tenant=self.tenant)
        self.policy.nodes.add(self.second)

    def test_unbound_and_bound_selection_respect_the_work_tenant(self):
        requirement = runtime_requirement("knowledge_qa", runtime_id="deep-agents", profile="interactive")
        self.assertEqual(
            select_execution_lensnode(self.assistant, tenant_id=self.tenant.pk, agent_runtime=requirement),
            self.second,
        )
        self.assistant.lensnode = self.first
        self.assistant.save(update_fields=["lensnode"])
        with self.assertRaisesMessage(LensNodeDispatchError, "LENSNODE_UNAVAILABLE"):
            select_execution_lensnode(self.assistant, tenant_id=self.tenant.pk, agent_runtime=requirement)

    def test_document_capability_uses_the_work_tenant(self):
        self.first.labels["run_document_attachments"] = True
        self.first.save(update_fields=["labels"])
        self.assertFalse(assistant_supports_document_attachments(self.assistant, tenant_id=self.tenant.pk))
        self.policy.nodes.add(self.first)
        self.assertTrue(assistant_supports_document_attachments(self.assistant, tenant_id=self.tenant.pk))
        self.assistant.lensnode = self.first
        self.policy.nodes.remove(self.first)
        self.assertFalse(assistant_supports_document_attachments(self.assistant, tenant_id=self.tenant.pk))

    def test_evaluation_candidates_respect_grants_in_both_pools(self):
        self.assistant.lensnode = self.first
        self.assistant.save(update_fields=["lensnode"])
        self.assertEqual(evaluation_candidate_nodes(self.assistant, tenant_id=self.tenant.pk), [])
        self.second.pool = LensNode.Pool.EVALUATION
        self.second.save(update_fields=["pool"])
        GlobalSetting.objects.create(key="evaluation.execution_pool", value="evaluation")
        self.assertEqual(
            evaluation_candidate_nodes(self.assistant, tenant_id=self.tenant.pk),
            [self.second],
        )
        self.policy.nodes.clear()
        self.assertEqual(evaluation_candidate_nodes(self.assistant, tenant_id=self.tenant.pk), [])

    def test_evaluation_batch_waits_for_an_authorized_node(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        self.assistant.tenant = self.tenant
        self.assistant.lensnode = self.second
        self.assistant.save(update_fields=["tenant", "lensnode"])
        dataset = EvaluationDataset.objects.create(name="Policy evaluation", assistant=self.assistant)
        EvaluationCase.objects.create(dataset=dataset, input="Question")
        self.policy.nodes.clear()
        blocked = create_evaluation_run(dataset=dataset, requested_by=self.user)
        with patch("lens.evaluation.engine.batch._enqueue_run") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                start_evaluation_run(blocked.uuid)
            enqueue.assert_not_called()
        self.assertFalse(blocked.results.filter(source_run__isnull=False).exists())

        self.policy.nodes.add(self.second)
        allowed = create_evaluation_run(dataset=dataset, requested_by=self.user)
        with patch("lens.evaluation.engine.batch._enqueue_run") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                start_evaluation_run(allowed.uuid)
            enqueue.assert_called_once()
        run = allowed.results.get().source_run
        self.assertEqual((run.tenant_id, run.lensnode_id), (self.tenant.pk, self.second.pk))

    def test_explicit_node_and_revoked_dispatch_are_rejected(self):
        with self.assertRaisesMessage(LensNodeDispatchError, "LENSNODE_UNAVAILABLE"):
            create_execution_run(self.session, "Question", enqueue=False, evaluation_lensnode=self.first)
        run = create_execution_run(self.session, "Question", enqueue=False)
        self.assertEqual(run.lensnode, self.second)
        self.policy.nodes.clear()
        with patch("lens.datasource.routing._unavailable_datasource_uuids") as probe:
            with self.assertRaisesMessage(DatasourceRoutingError, "LENSNODE_UNAVAILABLE"):
                prepare_run_datasources(run)
            probe.assert_not_called()
        with patch("lens.services._publish_lensnode_message") as publish:
            with self.assertRaisesMessage(LensNodeDispatchError, "LENSNODE_UNAVAILABLE"):
                dispatch_run_to_lensnode(run, "Question")
            publish.assert_not_called()

    def test_mismatched_run_owner_cannot_be_treated_as_platform_work(self):
        run = create_execution_run(self.session, "Question", enqueue=False)
        run.tenant = None
        run.save(update_fields=["tenant"])
        with patch("lens.datasource.routing._unavailable_datasource_uuids") as probe:
            with self.assertRaisesMessage(DatasourceRoutingError, "LENSNODE_UNAVAILABLE"):
                prepare_run_datasources(run)
            probe.assert_not_called()
        with patch("lens.services._publish_lensnode_message") as publish:
            with self.assertRaisesMessage(LensNodeDispatchError, "LENSNODE_UNAVAILABLE"):
                dispatch_run_to_lensnode(run, "Question")
            publish.assert_not_called()

    def test_revoked_node_cannot_resume_or_requeue_parked_run(self):
        run = create_execution_run(self.session, "Question", enqueue=False)
        self.policy.nodes.clear()
        for status in (RunExecution.Status.DISPATCHED, RunExecution.Status.RUNNING):
            with self.subTest(execution_status=status):
                run.status = Run.Status.RUNNING
                run.resume_by = timezone.now() + timedelta(hours=1)
                run.save(update_fields=["status", "resume_by"])
                run.execution.status = status
                run.execution.save(update_fields=["status"])
                with patch("lens.services.dispatch_run_to_lensnode") as dispatch, patch(
                    "lens.services._enqueue_answer_run"
                ) as enqueue:
                    with self.captureOnCommitCallbacks(execute=True):
                        self.assertFalse(resume_awaiting_run(run.pk))
                        self.assertEqual(resume_awaiting_runs_for_lensnode(self.second.uuid), 0)
                    dispatch.assert_not_called()
                    enqueue.assert_not_called()
                run.refresh_from_db()
                run.execution.refresh_from_db()
                self.assertEqual(run.status, Run.Status.RUNNING)
                self.assertIsNotNone(run.resume_by)
                self.assertEqual(run.execution.status, status)

        self.policy.nodes.add(self.second)
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.save(update_fields=["status"])
        with patch("lens.services._enqueue_answer_run") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertTrue(resume_awaiting_run(run.pk))
            enqueue.assert_called_once()
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.QUEUED)

    def test_datasource_selection_and_dispatch_reject_revoked_nodes(self):
        source = DataSource.objects.create(name="Source", source_type="git", tenant=self.tenant)
        self.assertEqual(resolve_datasource_lensnode(source), self.second)
        with patch("lens.datasource.services._send_lensnode_command") as send:
            with self.assertRaisesMessage(DataSourceDispatchError, "LENSNODE_UNAVAILABLE"):
                dispatch_datasource_sync_async(source, "task", lensnode=self.first)
            source.lensnode = self.first
            source.save(update_fields=["lensnode"])
            with self.assertRaisesMessage(DataSourceDispatchError, "LENSNODE_UNAVAILABLE"):
                dispatch_datasource_conversion_async(source, "task", {})
            send.assert_not_called()

    def test_revoked_node_cannot_serve_or_delete_datasource_files(self):
        source = DataSource.objects.create(
            name="Files",
            source_type="managed_workspace",
            tenant=self.tenant,
            lensnode=self.first,
            target_path="/workspace/files",
        )
        with patch("lens.datasource.services._send_lensnode_command") as send:
            with self.assertRaisesMessage(DataSourceDispatchError, "LENSNODE_UNAVAILABLE"):
                list_datasource_files(source)
            with self.assertRaisesMessage(DataSourceDispatchError, "LENSNODE_UNAVAILABLE"):
                delete_datasource_upload(source, "file.txt")
            send.assert_not_called()
        self.policy.nodes.add(self.first)
        with patch("lens.datasource.services._send_lensnode_command") as send, patch(
            "lens.datasource.services._wait_cache_result", return_value={"ok": True}
        ):
            self.assertEqual(list_datasource_files(source), {"ok": True})
            self.assertEqual(delete_datasource_upload(source, "file.txt"), {"ok": True})
            self.assertEqual(send.call_count, 2)

    def test_revoked_node_cannot_refresh_datasource_availability(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        source = DataSource.objects.create(
            name="Files", source_type="managed_workspace", tenant=self.tenant, lensnode=self.first
        )
        client = APIClient()
        client.force_authenticate(self.user)
        with patch("lens.views.datasources.check_datasource_path") as send:
            response = client.post(f"/api/lens/admin/datasources/{source.uuid}/refresh-availability/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["availability_status"], "error")
        self.assertEqual(response.data["availability_message"], "LENSNODE_UNAVAILABLE")
        send.assert_not_called()
        self.policy.nodes.add(self.first)
        with patch("lens.views.datasources.check_datasource_path", return_value={"exists": True, "is_directory": True}):
            response = client.post(f"/api/lens/admin/datasources/{source.uuid}/refresh-availability/")
        self.assertEqual(response.data["availability_status"], "available")

    def test_revoked_node_cannot_start_conversion_from_a_checkpoint(self):
        source = DataSource.objects.create(
            name="Managed",
            source_type="managed_workspace",
            tenant=self.tenant,
            lensnode=self.second,
        )
        task = register_datasource_conversion_task(source, "node-policy-conversion", {"document": True})
        task.status = "FAILURE"
        task.metadata = {**task.metadata, "conversion_checkpoint": {"processed": 1}}
        task.save(update_fields=["status", "metadata"])
        self.policy.nodes.clear()
        with patch("lens.tasks.datasource_conversion_task.apply_async") as enqueue:
            recovery = describe_datasource_conversion_recovery(task)
            result = resume_datasource_conversion(source, task)
            self.assertFalse(recovery["resumable"])
            self.assertEqual(recovery["reason"], "LENSNODE_UNAVAILABLE")
            self.assertFalse(result["resumed"])
            self.assertEqual(result["reason"], "LENSNODE_UNAVAILABLE")
            enqueue.assert_not_called()
        self.policy.nodes.add(self.second)
        self.assertTrue(describe_datasource_conversion_recovery(task)["resumable"])
        with patch("lens.tasks.datasource_conversion_task.apply_async") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                result = resume_datasource_conversion(source, task)
            self.assertTrue(result["resumed"])
            enqueue.assert_called_once()

    def test_available_nodes_scope_tenant_and_delegated_platform(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        pending = LensNode.objects.create(name="Pending", status="online", enrollment_status="pending")
        self.policy.nodes.add(pending)
        client = APIClient()
        client.force_authenticate(self.user)
        url = "/api/lens/admin/lensnodes/available/"
        response = client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["uuid"] for row in response.data], [self.second.uuid])
        self.assertFalse(response.data[0]["token_revoked"])
        self.second.token_revoked = True
        self.second.save(update_fields=["token_revoked"])
        self.assertTrue(client.get(url).data[0]["token_revoked"])
        self.assertEqual(client.get(url, {"tenant_uuid": str(self.tenant.uuid)}).status_code, 403)

        platform = get_user_model().objects.create_superuser(username="node-policy-platform", password="test")
        client.force_authenticate(platform)
        self.assertEqual(len(client.get(url).data), 2)
        scoped = client.get(url, {"tenant_uuid": str(self.tenant.uuid)})
        self.assertEqual([row["uuid"] for row in scoped.data], [self.second.uuid])
        self.assertEqual(client.get(url, {"tenant_uuid": "invalid"}).status_code, 404)
        delegation = TenantDelegation.objects.create(
            platform_user=platform,
            tenant=self.tenant,
            mode="readonly",
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )
        response = client.get(url, HTTP_X_DELEGATION_ID=str(delegation.uuid))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["uuid"] for row in response.data], [self.second.uuid])
        self.assertEqual(
            client.get(
                url,
                {"tenant_uuid": str(self.tenant.uuid)},
                HTTP_X_DELEGATION_ID=str(delegation.uuid),
            ).status_code,
            403,
        )
        self.assertEqual(client.get(url, HTTP_X_DELEGATION_ID="invalid").status_code, 403)

    def test_selection_api_enforces_scope_versions_and_platform_grants(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        self.policy.nodes.add(self.first)
        client = APIClient()
        client.force_authenticate(self.user)
        url = "/api/lens/admin/lensnodes/selection/"
        initial = client.get(url)
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.data["version"], 0)
        self.assertTrue(all(node["selected"] for node in initial.data["nodes"]))
        response = client.put(url, {"version": 0, "node_ids": [str(self.first.uuid)]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], 1)
        requirement = runtime_requirement("knowledge_qa", runtime_id="deep-agents", profile="interactive")
        self.assertEqual(
            select_execution_lensnode(self.assistant, tenant_id=self.tenant.pk, agent_runtime=requirement),
            self.first,
        )
        self.assertEqual(
            client.put(url, {"version": 0, "node_ids": []}, format="json").status_code,
            409,
        )
        self.assertEqual(
            client.put(
                url,
                {"version": 1, "node_ids": [str(self.first.uuid)] * 2},
                format="json",
            ).status_code,
            400,
        )
        self.policy.nodes.remove(self.first)
        self.assertEqual(
            client.put(url, {"version": 1, "node_ids": [str(self.first.uuid)]}, format="json").status_code,
            400,
        )
        self.assertFalse(nodes_available_to_tenant(self.tenant.pk).exists())
        self.assertEqual(
            client.put(url, {"version": 1, "node_ids": []}, format="json").status_code,
            200,
        )
        self.assertFalse(nodes_available_to_tenant(self.tenant.pk).exists())

    def test_selection_api_rejects_members_and_readonly_delegation(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="member")
        client = APIClient()
        client.force_authenticate(self.user)
        url = "/api/lens/admin/lensnodes/selection/"
        self.assertEqual(client.get(url).status_code, 403)
        platform = get_user_model().objects.create_superuser(username="node-selection-platform", password="test")
        client.force_authenticate(platform)
        self.assertEqual(client.get(url).status_code, 403)
        delegation = TenantDelegation.objects.create(
            platform_user=platform,
            tenant=self.tenant,
            mode="readonly",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        header = {"HTTP_X_DELEGATION_ID": str(delegation.uuid)}
        self.assertEqual(client.get(url, **header).status_code, 200)
        self.assertEqual(
            client.put(url, {"version": 0, "node_ids": []}, format="json", **header).status_code,
            403,
        )
        delegation.mode = "operational"
        delegation.save(update_fields=["mode"])
        self.assertEqual(
            client.put(url, {"version": 0, "node_ids": []}, format="json", **header).status_code,
            200,
        )
        delegation.expires_at = timezone.now() - timedelta(seconds=1)
        delegation.save(update_fields=["expires_at"])
        self.assertEqual(client.get(url, **header).status_code, 403)

    def test_explicit_node_assignments_reject_unavailable_and_unknown_ids(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        client = APIClient()
        client.force_authenticate(self.user)
        assistant = Assistant.objects.create(name="Owned", slug="owned-node-policy", tenant=self.tenant)
        source = DataSource.objects.create(name="Owned source", source_type="git", tenant=self.tenant)
        for node_id in (
            str(self.first.uuid),
            "00000000-0000-0000-0000-000000000000",
            "invalid",
        ):
            response = client.patch(
                f"/api/lens/assistants/{assistant.uuid}/",
                {"lensnode_uuid": node_id},
                format="json",
            )
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("lensnode_uuid", response.data)
            response = client.patch(
                f"/api/lens/admin/datasources/{source.uuid}/",
                {"lensnode_uuid": node_id},
                format="json",
            )
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("lensnode_uuid", response.data)
            response = client.post(
                f"/api/lens/admin/datasources/{source.uuid}/deployments/",
                {"lensnode_uuid": node_id},
                format="json",
            )
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("lensnode_uuid", response.data)

    def test_connection_test_does_not_send_to_an_unavailable_node(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        client = APIClient()
        client.force_authenticate(self.user)
        with patch("lens.views.lensnodes.test_datasource_connection") as send:
            response = client.post(
                f"/api/lens/admin/lensnodes/{self.first.uuid}/test-datasource-connection/",
                {},
                format="json",
            )
        self.assertEqual(response.status_code, 404)
        send.assert_not_called()

    def test_alert_node_scope_respects_tenant_grants(self):
        TenantMembership.objects.create(tenant=self.tenant, user=self.user, role="tenant_admin")
        client = APIClient()
        client.force_authenticate(self.user)
        url = "/api/lens/admin/alert-rules/"
        response = client.get(url + "scopes/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([node["uuid"] for node in response.data["lensnodes"]], [self.second.uuid])
        response = client.post(
            url,
            {
                "name": "Node rule",
                "events": ["run_failed"],
                "lensnodes": [str(self.first.uuid)],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("lensnodes", response.data)
