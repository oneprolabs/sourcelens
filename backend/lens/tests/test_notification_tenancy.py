"""Cross-tenant notification API, delivery and immutable history boundaries."""

from datetime import datetime, timedelta
from unittest.mock import patch

from agentcore_notifier.adapters.django.models import NotificationChannel, NotificationRecord
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantDelegation, TenantMembership
from lens.alerts import _delivery_result, evaluate_run_alerts
from lens.messages import publish_message
from lens.models import (
    AlertDelivery,
    AlertEvent,
    AlertOutbox,
    AlertRule,
    AlertSubscription,
    Assistant,
    LensNode,
    NotificationChannelScope,
    Run,
    Session,
)
from lens.notification_scope import notification_record_scope
from lens.services import create_execution_run
from lens.tests.runtime_fixtures import runtime_node

ROOT = "/api/v1/admin/notifications/"
RULES = "/api/lens/admin/alert-rules/"
INBOX = "/api/lens/admin/alert-events/inbox/"


class NotificationTenancyTests(TestCase):
    """Keep queries, validation and actual sends in the same server-owned scope."""

    def setUp(self):
        self.node = runtime_node(name="Notification node", status="online", enrollment_status="approved")
        self.a = Tenant.objects.create(name="Notify A", slug="notify-a")
        self.b = Tenant.objects.create(name="Notify B", slug="notify-b")
        users = get_user_model()
        self.admin = users.objects.create_user(username="notify-a", email="a@example.com")
        self.other = users.objects.create_user(username="notify-b", email="b@example.com", is_staff=True)
        self.member = users.objects.create_user(username="notify-member")
        self.platform = users.objects.create_user(username="notify-platform")
        Profile.objects.update_or_create(user=self.platform, defaults={"platform_role": "super_admin"})
        for user, tenant, role in (
            (self.admin, self.a, "tenant_admin"),
            (self.other, self.b, "tenant_admin"),
            (self.member, self.a, "member"),
        ):
            TenantMembership.objects.create(user=user, tenant=tenant, role=role)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.ca = self.channel(self.a, "A")
        self.cb = self.channel(self.b, "B")
        self.cp = self.channel(None, "Platform")

    def channel(self, tenant, name):
        channel = NotificationChannel.objects.create(
            channel_type="email", name=name, config={"smtp_password": "credential"}
        )
        NotificationChannelScope.objects.create(channel=channel, tenant=tenant)
        return channel

    def rule(self, tenant, channel):
        rule = AlertRule.objects.create(tenant=tenant, name="Failure", events=["run_failed"])
        AlertSubscription.objects.create(rule=rule, channel_uuid=channel.uuid, email_recipients=["ops@example.com"])
        return rule

    def occurrence(self, tenant):
        assistant = Assistant.objects.create(
            tenant=tenant, lensnode=self.node, name="Private", slug="private-" + tenant.slug
        )
        session = Session.objects.create(tenant=tenant, assistant=assistant, user=self.admin)
        run = create_execution_run(session=session, question="Secret question", enqueue=False)
        run.status, run.finished_at = Run.Status.FAILED, timezone.now()
        run.save()
        evaluate_run_alerts(run.uuid)
        return run

    def test_nonstaff_admin_sees_only_own_channels_and_masks_credentials(self):
        response = self.client.get(ROOT + "channels/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["uuid"] for row in response.data["results"]], [str(self.ca.uuid)])
        self.assertNotIn("credential", str(response.data))

    def test_inbox_marks_only_snapshot_items_for_the_current_admin(self):
        own = [
            AlertEvent.objects.create(
                tenant=self.a,
                subject="sync",
                event_type="sync_failed",
                detail={"datasource_name": "Knowledge base", "error": "internal details"},
            )
            for _ in range(6)
        ]
        foreign = AlertEvent.objects.create(tenant=self.b, event_type="run_failed")
        platform = AlertEvent.objects.create(event_type="run_failed")
        result = self.client.get(INBOX)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result["Cache-Control"], "no-store")
        self.assertEqual(result.data["unread_count"], 5)
        self.assertEqual([row["uuid"] for row in result.data["items"]], [str(event.uuid) for event in own[:0:-1]])
        self.assertEqual(result.data["items"][0]["source"], "Knowledge base")
        self.assertNotIn("internal details", str(result.data))
        another_admin = get_user_model().objects.create_user(username="another-notify-admin")
        TenantMembership.objects.create(user=another_admin, tenant=self.a, role="tenant_admin")
        recent = AlertEvent.objects.create(tenant=self.a, event_type="run_timeout")
        payload = {"items": [str(event.uuid) for event in own[:0:-1]]}
        for _ in range(2):
            updated = self.client.post(INBOX, payload, format="json")
            self.assertEqual(updated.status_code, 200)
            self.assertEqual(updated.data["unread_count"], 1)
            self.assertEqual(
                [row["uuid"] for row in updated.data["items"] if row["unread"]], [str(recent.uuid)]
            )
        self.assertEqual(
            self.client.post(INBOX, {"items": [foreign.uuid, platform.uuid]}, format="json").status_code,
            400,
        )
        self.assertEqual(self.client.get(INBOX, HTTP_X_NOTIFICATION_SCOPE="platform").status_code, 403)
        self.client.force_authenticate(another_admin)
        self.assertEqual(self.client.get(INBOX).data["unread_count"], 5)
        self.client.force_authenticate(self.other)
        self.assertEqual([row["uuid"] for row in self.client.get(INBOX).data["items"]], [str(foreign.uuid)])
        self.client.force_authenticate(self.platform)
        self.assertEqual([row["uuid"] for row in self.client.get(INBOX).data["items"]], [str(platform.uuid)])
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(INBOX).status_code, 403)
        self.assertEqual(self.client.post(INBOX, payload, format="json").status_code, 403)

    def test_rule_search_filters_before_pagination_and_keeps_tenant_scope(self):
        AlertRule.objects.create(tenant=self.a, name="Needle Alpha", events=["run_failed"])
        AlertRule.objects.create(tenant=self.a, name="Needle Beta", events=["run_failed"])
        AlertRule.objects.create(tenant=self.a, name="Other", events=["run_failed"])
        AlertRule.objects.create(tenant=self.b, name="Needle Foreign", events=["run_failed"])
        response = self.client.get(RULES, {"search": " needle ", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["rule_count"], 3)
        self.assertTrue(response.data["results"][0]["name"].startswith("Needle"))
        second = self.client.get(RULES, {"search": "needle", "page_size": 1, "page": 2})
        self.assertEqual(second.data["count"], 2)
        self.assertNotEqual(second.data["results"][0]["uuid"], response.data["results"][0]["uuid"])

    def test_unavailable_rule_count_is_scoped_and_independent_of_search_and_pagination(self):
        disabled = self.channel(self.a, "Disabled")
        disabled.is_active = False
        disabled.save()
        missing = self.channel(self.a, "Deleted")
        missing_uuid = missing.uuid
        missing.delete()
        unowned = NotificationChannel.objects.create(channel_type="email", name="Unowned", config={})

        affected = self.rule(self.a, disabled)
        AlertSubscription.objects.create(rule=affected, channel_uuid=missing_uuid)
        foreign = self.rule(self.a, self.cb)
        AlertSubscription.objects.create(rule=foreign, channel_uuid=unowned.uuid)
        AlertSubscription.objects.create(rule=foreign, channel_uuid=None)
        self.rule(self.a, self.ca)
        off = self.rule(self.a, disabled)
        off.enabled = False
        off.save()
        inactive_destination = self.rule(self.a, disabled)
        inactive_destination.subscriptions.update(enabled=False)
        personal_only = AlertRule.objects.create(tenant=self.a, name="Personal", events=["run_failed"])
        AlertSubscription.objects.create(rule=personal_only, personal=True, user=self.member, channel_uuid=missing_uuid)
        self.rule(self.b, disabled)
        self.rule(None, disabled)
        self.rule(None, unowned)

        for params in ({}, {"search": "Personal", "page_size": 1}, {"page_size": 1, "page": 2}):
            response = self.client.get(RULES, params)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["unavailable_rule_count"], 2)

        self.client.force_authenticate(self.platform)
        response = self.client.get(RULES, HTTP_X_NOTIFICATION_SCOPE="platform")
        self.assertEqual(response.data["unavailable_rule_count"], 2)

    def test_event_search_and_status_counts_are_scoped_before_pagination(self):
        root = "/api/lens/admin/alert-events/"
        common = {"event_type": "run_failed", "subject": "run"}
        AlertEvent.objects.create(tenant=self.a, status="sent", detail={"question": "Needle one"}, **common)
        AlertEvent.objects.create(tenant=self.a, status="failed", detail={"username": "needle user"}, **common)
        pending = AlertEvent.objects.create(
            tenant=self.a, status="pending", detail={"assistant_name": "Needle assistant"}, **common
        )
        AlertDelivery.objects.create(event=pending, status="diagnosing")
        AlertEvent.objects.create(tenant=self.a, status="sent", detail={"question": "Unrelated"}, **common)
        AlertEvent.objects.create(tenant=self.b, status="sent", detail={"question": "Needle foreign"}, **common)
        response = self.client.get(root, {"search": "needle", "status": "diagnosing", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["uuid"], str(pending.uuid))
        self.assertTrue(response.data["results"][0]["has_diagnosing"])
        self.assertEqual(
            response.data["status_counts"], {"total": 3, "sent": 1, "failed": 1, "partial": 0, "diagnosing": 1}
        )
        all_rows = self.client.get(root, {"search": "needle", "page_size": 1, "page": 2})
        self.assertEqual(all_rows.data["count"], 3)
        self.assertEqual(all_rows.data["status_counts"]["total"], 3)
        message = AlertEvent.objects.create(
            tenant=self.a, subject="message", event_type="message_published", detail={"publisher_name": "Publisher"}
        )
        publisher = self.client.get(root, {"search": "publisher"})
        self.assertEqual([row["uuid"] for row in publisher.data["results"]], [str(message.uuid)])

    def test_event_assistant_filter_keeps_tenant_boundary_and_status_counts(self):
        assistant = Assistant.objects.create(name="A one", slug="notify-filter-a", tenant=self.a)
        other = Assistant.objects.create(name="A two", slug="notify-filter-a2", tenant=self.a)
        first = AlertEvent.objects.create(
            tenant=self.a,
            subject="run",
            event_type="run_failed",
            status="sent",
            detail={"assistant_uuid": str(assistant.uuid)},
        )
        AlertEvent.objects.create(
            tenant=self.a,
            subject="run",
            event_type="run_failed",
            status="failed",
            detail={"assistant_uuid": str(assistant.uuid)},
        )
        AlertEvent.objects.create(
            tenant=self.a,
            subject="run",
            event_type="run_failed",
            status="sent",
            detail={"assistant_uuid": str(other.uuid)},
        )
        AlertEvent.objects.create(
            tenant=self.b,
            subject="run",
            event_type="run_failed",
            status="sent",
            detail={"assistant_uuid": str(assistant.uuid)},
        )
        response = self.client.get(
            "/api/lens/admin/alert-events/", {"assistant_uuid": str(assistant.uuid), "status": "sent"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["uuid"] for row in response.data["results"]], [str(first.uuid)])
        self.assertEqual(response.data["status_counts"]["total"], 2)
        self.assertEqual(response.data["status_counts"]["sent"], 1)
        self.assertEqual(response.data["status_counts"]["failed"], 1)
        scopes = self.client.get(RULES + "scopes/")
        self.assertEqual({row["uuid"] for row in scopes.data["assistants"]}, {assistant.uuid, other.uuid})

    def test_message_search_is_scoped_and_applied_before_pagination(self):
        for tenant, index in ((self.a, 1), (self.a, 2), (self.b, 3)):
            AlertOutbox.objects.create(
                tenant=tenant,
                source_key=f"message-search-{index}",
                source_uuid=str(index),
                subject="message",
                payload={
                    "title": f"Needle {index}",
                    "topic": "release",
                    "publisher_name": "author",
                    "idempotency_key": str(index),
                    "body": "Body",
                },
            )
        response = self.client.get("/api/lens/admin/alert-messages/", {"search": "needle", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["message_count"], 2)
        self.assertEqual(len(response.data["results"]), 1)
        response = self.client.get("/api/lens/admin/alert-messages/", {"search": "author", "topic": "release"})
        self.assertEqual(response.data["count"], 2)
        response = self.client.get("/api/lens/admin/alert-messages/", {"search": "missing"})
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["message_count"], 2)
        AlertOutbox.objects.create(
            tenant=None,
            source_key="platform-message",
            source_uuid="platform-message",
            subject="message",
            payload={"title": "Platform message", "topic": "release"},
        )
        self.client.force_authenticate(self.platform)
        response = self.client.get("/api/lens/admin/alert-messages/", {"search": "missing"})
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["message_count"], 1)

    def test_member_and_unscoped_staff_do_not_gain_admin_access(self):
        staff = get_user_model().objects.create_user(username="unscoped-staff", is_staff=True)
        for user in (self.member, staff):
            self.client.force_authenticate(user)
            for url in (ROOT + "channels/", ROOT + "notification-stats/", RULES):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_tenant_cannot_select_platform_scope_or_global_configuration(self):
        self.assertEqual(self.client.get(ROOT + "channels/", HTTP_X_NOTIFICATION_SCOPE="platform").status_code, 403)
        for suffix in ("global/", "silence-rules/"):
            self.assertEqual(self.client.get(ROOT + suffix).status_code, 403)
            self.assertEqual(self.client.put(ROOT + suffix, {"value": {}}, format="json").status_code, 403)

    def test_invalid_calendar_filters_return_validation_errors(self):
        for suffix in ("notification-records/", "notification-stats/"):
            for field in ("start_date", "end_date"):
                for value in ("2026-99-30", "2026-02-30", "invalid"):
                    with self.subTest(suffix=suffix, field=field, value=value):
                        response = self.client.get(ROOT + suffix, {field: value})
                        self.assertEqual(response.status_code, 400, response.data)
                        self.assertIn(field, response.data)

    def test_cross_scope_crud_validate_and_test_never_call_transport(self):
        with patch("core.views.notification_targets._validate_email_config") as validate, patch(
            "core.views.notification_targets.notification_test.send_test_message"
        ) as send:
            for channel in (self.cb, self.cp):
                url = ROOT + f"channels/{channel.uuid}/"
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.put(url, {"name": "Stolen"}, format="json").status_code, 404)
                self.assertEqual(self.client.post(url + "test/").status_code, 404)
                self.assertEqual(
                    self.client.post(
                        ROOT + "channels/validate/",
                        {"channel_type": "email", "channel_uuid": str(channel.uuid), "config": {}},
                        format="json",
                    ).status_code,
                    404,
                )
                self.assertEqual(self.client.delete(url).status_code, 404)
            validate.assert_not_called()
            send.assert_not_called()

    def test_bulk_delete_is_atomic_for_unavailable_selection(self):
        for unavailable in (self.cb.uuid, "00000000-0000-0000-0000-000000000000"):
            with self.subTest(unavailable=unavailable):
                response = self.client.post(
                    ROOT + "channels/bulk-delete/",
                    {"channel_ids": [str(self.ca.uuid), str(unavailable)]},
                    format="json",
                )
                self.assertEqual(response.status_code, 404)
                self.assertTrue(NotificationChannel.objects.filter(pk=self.ca.pk).exists())

    def test_bulk_delete_removes_every_selected_owned_channel(self):
        other = self.channel(self.a, "Other")
        response = self.client.post(
            ROOT + "channels/bulk-delete/",
            {"channel_ids": [str(self.ca.uuid), str(other.uuid)]},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        self.assertFalse(NotificationChannel.objects.filter(pk__in=[self.ca.pk, other.pk]).exists())
        self.assertTrue(NotificationChannel.objects.filter(pk=self.cb.pk).exists())

    def test_default_changes_and_ownership_injection_stay_local(self):
        self.cb.is_default = True
        self.cb.save()
        response = self.client.post(
            ROOT + "channels/",
            {"name": "New", "channel_type": "email", "is_default": True, "tenant_id": self.b.pk, "config": {}},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        channel = NotificationChannel.objects.get(uuid=response.data["uuid"])
        self.assertEqual(channel.ownership.tenant_id, self.a.pk)
        self.cb.refresh_from_db()
        self.assertTrue(self.cb.is_default)

    def test_foreign_channel_and_resources_cannot_be_bound_to_rule(self):
        foreign = Assistant.objects.create(tenant=self.b, name="Foreign", slug="foreign")
        for extra in (
            {"channel_uuid": str(self.cb.uuid)},
            {"assistants": [str(foreign.uuid)]},
            {"subscriptions": [{"channel_uuid": str(self.cb.uuid)}]},
        ):
            response = self.client.post(RULES, {"name": "No", "events": ["run_failed"], **extra}, format="json")
            self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(AlertRule.objects.exists())

    def test_rule_event_and_message_queries_do_not_cross_scope(self):
        rule = self.rule(self.b, self.cb)
        event = AlertEvent.objects.create(
            tenant=self.b, rule=rule, event_type="run_failed", detail={"question": "private"}
        )
        self.assertEqual(self.client.get(RULES + f"{rule.uuid}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/lens/admin/alert-events/{event.uuid}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/lens/admin/alert-events/{event.uuid}/retry/").status_code, 404)
        publication, _ = publish_message(
            topic="release.ready",
            idempotency_key="same",
            title="Secret",
            body="B only",
            publisher=self.other,
            tenant=self.b,
        )
        self.assertEqual(self.client.get(f"/api/lens/admin/alert-messages/{publication.uuid}/").status_code, 404)

    def test_matching_and_actual_delivery_are_tenant_local(self):
        own = self.rule(self.a, self.ca)
        self.rule(self.b, self.cb)
        self.rule(None, self.cp)
        run = self.occurrence(self.a)
        self.assertEqual(list(AlertEvent.objects.values_list("rule_id", flat=True)), [own.pk])
        delivery = AlertDelivery.objects.get()
        with patch("lens.alerts._send_notification", return_value={"success": True}) as send:
            self.assertTrue(_delivery_result(delivery)["success"])
        self.assertEqual(send.call_args.kwargs["channel_uuid"], str(self.ca.uuid))
        self.assertEqual(delivery.event.tenant_id, run.tenant_id)

    def test_tampered_destination_cannot_send_and_has_no_default_fallback(self):
        rule = self.rule(self.a, self.cb)
        self.occurrence(self.a)
        delivery = AlertDelivery.objects.get()
        with patch("lens.alerts._send_notification") as send:
            self.assertTrue(_delivery_result(delivery)["skipped"])
            send.assert_not_called()
        rule.subscriptions.update(channel_uuid=self.ca.uuid)
        delivery.destination["channel_uuid"] = str(self.ca.uuid)
        delivery.save()
        NotificationChannelScope.objects.filter(channel=self.ca).update(tenant=self.b)
        with patch("lens.alerts._send_notification") as send:
            self.assertTrue(_delivery_result(delivery)["skipped"])
            send.assert_not_called()

    def test_tenant_suspension_stops_queued_send(self):
        self.rule(self.a, self.ca)
        self.occurrence(self.a)
        self.a.status = "suspended"
        self.a.save()
        with patch("lens.alerts._send_notification") as send:
            self.assertTrue(_delivery_result(AlertDelivery.objects.get())["skipped"])
            send.assert_not_called()

    def test_channel_latest_delivery_is_scoped_and_uses_latest_completed_attempt(self):
        """Show only completed attempts belonging to this channel and its current scope."""

        older = NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={}, status="success"
        )
        latest = NotificationRecord.objects.create(
            channel_link=self.ca,
            source_app="lens",
            provider_type="email",
            payload={},
            status="failed",
            error_message="private transport error",
        )
        pending = NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={}, status="pending"
        )
        foreign = NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={}, status="success"
        )
        foreign.ownership.tenant = self.b
        foreign.ownership.save(update_fields=["tenant"])
        base = timezone.now() - timedelta(hours=1)
        for record, offset in ((older, 0), (latest, 1), (pending, 2), (foreign, 3)):
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=base + timedelta(minutes=offset))
        response = self.client.get(ROOT + "channels/")
        self.assertEqual(response.status_code, 200)
        channel = response.data["results"][0]
        self.assertEqual(channel["last_delivery"]["status"], "failed")
        self.assertEqual(channel["last_delivery"]["attempted_at"], base + timedelta(minutes=1))
        self.assertNotIn("private transport error", str(response.data))
        newer = NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={}, status="success"
        )
        NotificationRecord.objects.filter(pk=newer.pk).update(created_at=base + timedelta(minutes=1))
        self.assertEqual(self.client.get(ROOT + "channels/").data["results"][0]["last_delivery"]["status"], "success")
        self.assertEqual(self.client.get(ROOT + f"channels/{self.ca.uuid}/").status_code, 200)
        self.assertNotIn("last_delivery", self.client.get(ROOT + f"channels/{self.ca.uuid}/").data)

    def test_channel_without_owned_completed_attempt_has_no_last_delivery(self):
        """Pending and unowned history must not be presented as a delivery result."""

        record = NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={}, status="failed"
        )
        record.ownership.delete()
        NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={}, status="pending"
        )
        self.assertIsNone(self.client.get(ROOT + "channels/").data["results"][0]["last_delivery"])

    def test_record_ownership_survives_channel_delete(self):
        record = NotificationRecord.objects.create(
            channel_link=self.ca, source_app="lens", provider_type="email", payload={"subject": "Own"}, status="success"
        )
        other = NotificationRecord.objects.create(
            channel_link=self.cb,
            source_app="lens",
            provider_type="email",
            payload={"subject": "Foreign"},
            status="failed",
        )
        self.ca.delete()
        response = self.client.get(ROOT + "notification-records/")
        self.assertEqual(response.data["total"], 1)
        self.assertEqual(response.data["results"][0]["uuid"], str(record.uuid))
        self.assertEqual(self.client.get(ROOT + f"notification-records/{other.uuid}/").status_code, 404)
        self.assertEqual(self.client.get(ROOT + "notification-stats/").data["summary"]["total"], 1)

    def test_alert_history_uses_viewer_language_without_returning_old_transport_fields(self):
        diagnostic = "PRIVATE_CONNECTOR_TOKEN=fixture-value at /private/config"
        event = AlertEvent.objects.create(
            tenant=self.a,
            subject="sync",
            event_type="sync_failed",
            detail={
                "datasource_name": "Visible knowledge base",
                "error": f"DATASOURCE_DISABLED: {diagnostic}",
                "title": diagnostic,
                "matched_events": ["sync_failed", diagnostic],
            },
        )
        delivery = AlertDelivery.objects.create(event=event)
        record = NotificationRecord.objects.create(
            channel_link=self.ca,
            source_app="lens",
            source_type="alert",
            source_id=str(delivery.uuid),
            provider_type="email",
            locale="en",
            status="success",
            payload={"subject": diagnostic, "body": diagnostic},
        )
        url = ROOT + f"notification-records/{record.uuid}/"
        for language, title, expected in (
            ("zh-CN", "同步失败", "数据源已停用，请先恢复数据源。"),
            ("en", "Sync failed", "The datasource is disabled. Resume it before retrying."),
            ("es", "Error de sincronización", "La fuente de datos está desactivada. Reactívela antes de reintentar."),
        ):
            with self.subTest(language=language):
                history = self.client.get(ROOT + "notification-records/", HTTP_ACCEPT_LANGUAGE=language)
                self.assertEqual(history.status_code, 200)
                self.assertEqual(history.data["results"][0]["title"], f"[SourceLens] {title}")
                self.assertNotIn("PRIVATE_CONNECTOR_TOKEN", str(history.data))
                response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=language)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["title"], f"[SourceLens] {title}")
                self.assertIn(expected, response.data["payload"]["body"])
                self.assertIn("Visible knowledge base", response.data["payload"]["body"])
                self.assertNotIn("PRIVATE_CONNECTOR_TOKEN", str(response.data))
                self.assertNotIn("DATASOURCE_DISABLED", str(response.data))

        AlertEvent.objects.filter(pk=event.pk).update(tenant=self.b)
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="es")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["payload"], {})
        self.assertEqual(response.data["title"], "[SourceLens] Notificación de alerta")
        self.assertNotIn("Visible knowledge base", str(response.data))
        self.assertNotIn("PRIVATE_CONNECTOR_TOKEN", str(response.data))
        history = self.client.get(ROOT + "notification-records/", HTTP_ACCEPT_LANGUAGE="es")
        self.assertEqual(history.data["results"][0]["title"], response.data["title"])

        NotificationRecord.objects.filter(pk=record.pk).update(source_id=diagnostic)
        for path in (url, ROOT + "notification-records/"):
            self.assertNotIn("PRIVATE_CONNECTOR_TOKEN", str(self.client.get(path).data))

    def test_alert_history_preserves_the_localized_title_of_a_published_message(self):
        event = AlertEvent.objects.create(
            tenant=self.a,
            subject="message",
            event_type="message_published",
            detail={
                "title": "Release notes",
                "body": "Update available",
                "translations": {"es": {"title": "Novedades"}},
            },
        )
        delivery = AlertDelivery.objects.create(event=event)
        record = NotificationRecord.objects.create(
            channel_link=self.ca,
            source_app="lens",
            source_type="alert",
            source_id=str(delivery.uuid),
            provider_type="email",
            payload={"subject": "Old delivery title"},
        )
        listing = self.client.get(ROOT + "notification-records/", HTTP_ACCEPT_LANGUAGE="es")
        detail = self.client.get(ROOT + f"notification-records/{record.uuid}/", HTTP_ACCEPT_LANGUAGE="es")
        self.assertEqual(listing.data["results"][0]["title"], "[SourceLens] Novedades")
        self.assertEqual(detail.data["title"], "[SourceLens] Novedades")

    def test_record_title_search_and_status_totals_remain_tenant_scoped(self):
        for tenant_channel, status, payload in (
            (self.ca, "success", {"subject": "Needle email"}),
            (self.ca, "failed", {"title": "Needle alert"}),
            (self.ca, "failed", {"title": "Other"}),
            (self.cb, "failed", {"title": "Needle foreign"}),
        ):
            NotificationRecord.objects.create(
                channel_link=tenant_channel, source_app="lens", provider_type="email", payload=payload, status=status
            )
        response = self.client.get(ROOT + "notification-records/", {"search": "needle", "status": "failed"})
        self.assertEqual(response.data["total"], 1)
        self.assertEqual(response.data["results"][0]["title"], "Needle alert")
        self.assertEqual(response.data["status_counts"]["total"], 2)
        self.assertEqual(response.data["status_counts"]["total_sent"], 1)
        self.assertEqual(response.data["status_counts"]["total_failed"], 1)
        response = self.client.get(ROOT + "notification-records/", {"search": "email"})
        self.assertEqual(response.data["results"][0]["title"], "Needle email")

    def test_record_source_options_remain_scoped_and_independent_of_filters_and_pagination(self):
        for channel, source, status in (
            (self.ca, "alpha", "success"),
            (self.ca, "beta", "failed"),
            (self.ca, "beta", "success"),
            (self.ca, "", "success"),
            (self.cb, "foreign", "failed"),
            (self.cp, "platform", "success"),
        ):
            NotificationRecord.objects.create(
                channel_link=channel, source_app=source, provider_type="email", payload={}, status=status
            )
        response = self.client.get(ROOT + "notification-records/", {"source_app": "alpha", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["source_apps"], ["alpha", "beta"])
        self.assertEqual(response.data["total"], 1)
        self.client.force_authenticate(self.platform)
        self.assertEqual(self.client.get(ROOT + "notification-records/").data["source_apps"], ["platform"])
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(ROOT + "notification-records/").status_code, 403)

    def test_record_wecom_filter_includes_legacy_wechat_within_tenant(self):
        for channel, provider in ((self.ca, "wecom"), (self.ca, "wechat"), (self.ca, "email"), (self.cb, "wechat")):
            NotificationRecord.objects.create(
                channel_link=channel, source_app="lens", provider_type=provider, payload={}, status="success"
            )
        response = self.client.get(ROOT + "notification-records/", {"provider_type": "wecom"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total"], 2)
        self.assertEqual({row["provider_type"] for row in response.data["results"]}, {"wecom", "wechat"})
        self.assertEqual(response.data["status_counts"]["total"], 2)

    def test_record_provider_options_and_failure_summary_use_safe_scoped_history(self):
        failed = NotificationRecord.objects.create(
            channel_link=self.ca,
            source_app="lens",
            provider_type="custom",
            payload={"subject": "Delivery record", "body": "Business content"},
            status="failed",
            error_message="Sensitive provider diagnostics",
            target={"destination": "Sensitive transport target"},
            response={"data": "Sensitive provider response"},
        )
        for channel, provider in ((self.ca, "wechat"), (self.ca, "wecom"), (self.cb, "other")):
            NotificationRecord.objects.create(
                channel_link=channel, source_app="lens", provider_type=provider, payload={}, status="success"
            )

        url = ROOT + "notification-records/"
        listing = self.client.get(url, {"provider_type": "custom", "status": "failed", "page_size": 1})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data["provider_types"], ["custom", "wecom"])
        row = listing.data["results"][0]
        self.assertEqual(row["uuid"], str(failed.uuid))
        self.assertIs(row["has_delivery_error"], True)
        self.assertNotIn("Sensitive", str(listing.data))
        successful = self.client.get(url, {"status": "success"}).data["results"]
        self.assertTrue(all(row["has_delivery_error"] is False for row in successful))

        details = self.client.get(url + f"{failed.uuid}/").data
        self.assertEqual(details["status"], "failed")
        self.assertEqual(details["error_message"], "Delivery failed")
        self.assertEqual(details["payload"]["body"], "Business content")
        self.assertIsNone(details["sent_at"])
        self.assertIsNone(details["response"])
        self.assertEqual(details["target"], {})
        self.assertNotIn("Sensitive", str(details))

    def test_unsaved_validation_record_is_pinned_to_scope(self):
        with notification_record_scope(self.a):
            record = NotificationRecord.objects.create(
                source_app="validation", user=self.platform, provider_type="email", payload={}
            )
        self.assertEqual(record.ownership.tenant_id, self.a.pk)
        self.assertEqual(self.client.get(ROOT + "notification-records/").data["total"], 1)

    def test_test_record_scope_does_not_attach_a_foreign_channel(self):
        """An explicit channel context cannot override the selected tenant boundary."""

        with notification_record_scope(self.a, self.cb):
            record = NotificationRecord.objects.create(
                source_app="validation", provider_type="email", payload={}, status="failed"
            )
        record.refresh_from_db()
        self.assertIsNone(record.channel_link)
        self.assertEqual(record.ownership.tenant_id, self.a.pk)
        self.assertIsNone(self.client.get(ROOT + "channels/").data["results"][0]["last_delivery"])

    def test_unowned_channels_and_records_are_not_exposed(self):
        channel = NotificationChannel.objects.create(name="Unowned", channel_type="email")
        NotificationRecord.objects.create(channel_link=channel, source_app="unknown", provider_type="email", payload={})
        self.assertEqual(self.client.get(ROOT + "channels/").data["total"], 1)
        self.assertEqual(self.client.get(ROOT + "notification-records/").data["total"], 0)

    def test_message_idempotency_is_local_to_tenant(self):
        args = dict(topic="release.ready", idempotency_key="same", title="Ready", body="Body", publisher=self.admin)
        a, first = publish_message(**args, tenant=self.a)
        b, second = publish_message(**args, tenant=self.b)
        repeated, created = publish_message(**args, tenant=self.a)
        self.assertTrue(first and second)
        self.assertFalse(created)
        self.assertEqual(a.pk, repeated.pk)
        self.assertNotEqual(a.pk, b.pk)

    def test_platform_and_delegated_scopes_are_independent(self):
        self.client.force_authenticate(self.platform)
        self.assertEqual(self.client.get(ROOT + "channels/").data["results"][0]["uuid"], str(self.cp.uuid))
        delegation = TenantDelegation.objects.create(
            platform_user=self.platform, tenant=self.a, expires_at=timezone.now() + timedelta(hours=1)
        )
        response = self.client.get(ROOT + "channels/", HTTP_X_DELEGATION_ID=str(delegation.uuid))
        self.assertEqual(response.data["results"][0]["uuid"], str(self.ca.uuid))
        response = self.client.get(
            ROOT + "channels/", HTTP_X_DELEGATION_ID=str(delegation.uuid), HTTP_X_NOTIFICATION_SCOPE="platform"
        )
        self.assertEqual(response.data["results"][0]["uuid"], str(self.cp.uuid))

    def test_audit_never_contains_configuration_or_message_values(self):
        response = self.client.put(
            ROOT + f"channels/{self.ca.uuid}/",
            {"config": {"smtp_password": "new-credential", "url": "secret-url"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        audit = AuditLog.objects.get(action="notification_channel.update")
        self.assertEqual(audit.tenant_id, self.a.pk)
        self.assertNotIn("credential", str(audit.metadata))
        self.assertNotIn("secret-url", str(audit.metadata))

    def test_registration_challenge_cannot_be_polled_by_another_scope(self):
        state = {
            "device_code": "private-device",
            "verification_uri_complete": "https://example.com/qr",
            "interval": 2,
            "expires_in": 100,
        }
        with patch("core.views.notification_records.device_registration.begin_app_registration", return_value=state):
            self.assertEqual(self.client.post(ROOT + "channels/feishu-app/register/start/").status_code, 200)
        self.client.force_authenticate(self.other)
        with patch("core.views.notification_records.device_registration.poll_app_registration") as poll:
            response = self.client.get(ROOT + "channels/feishu-app/register/poll/", {"device_code": "private-device"})
            self.assertEqual(response.status_code, 404)
            poll.assert_not_called()

    def test_readonly_delegation_blocks_send_validate_and_poll(self):
        self.client.force_authenticate(self.platform)
        delegation = TenantDelegation.objects.create(
            platform_user=self.platform, tenant=self.a, mode="readonly", expires_at=timezone.now() + timedelta(hours=1)
        )
        headers = {"HTTP_X_DELEGATION_ID": str(delegation.uuid)}
        event = AlertEvent.objects.create(tenant=self.a, event_type="run_failed")
        self.assertEqual(self.client.get(INBOX, **headers).data["items"][0]["uuid"], str(event.uuid))
        self.assertEqual(
            self.client.post(INBOX, {"items": [event.uuid]}, format="json", **headers).status_code, 403
        )
        self.assertEqual(self.client.post(ROOT + f"channels/{self.ca.uuid}/test/", **headers).status_code, 403)
        self.assertEqual(self.client.post(ROOT + "channels/validate/", {}, format="json", **headers).status_code, 403)
        self.assertEqual(
            self.client.get(ROOT + "channels/feishu-app/register/poll/", {"device_code": "x"}, **headers).status_code,
            403,
        )

    def test_platform_config_changes_real_beat_schedule_atomically(self):
        from agentcore_notifier.adapters.django.services import notification_config
        from django_celery_beat.models import PeriodicTask

        from core.services.notification_config import CLEANUP_TASK

        self.client.force_authenticate(self.platform)
        response = self.client.put(
            ROOT + "global/",
            {"value": {"retention_days": 35, "cleanup_enabled": True, "cleanup_crontab": "7 3 * * *"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        task = PeriodicTask.objects.get(name=CLEANUP_TASK)
        self.assertTrue(task.enabled)
        self.assertEqual(task.crontab.minute, "7")
        self.assertEqual(task.crontab.hour, "3")
        task.last_run_at = timezone.now()
        task.queue, task.kwargs = "operator-queue", '{"keep": true}'
        task.save()
        self.assertEqual(
            self.client.put(ROOT + "global/", {"value": {"cleanup_enabled": False}}, format="json").status_code, 200
        )
        task.refresh_from_db()
        self.assertFalse(task.enabled)
        self.assertIsNone(task.last_run_at)
        self.assertEqual(task.queue, "operator-queue")
        response = self.client.put(
            ROOT + "global/", {"value": {"retention_days": 9, "cleanup_crontab": "99 99 * * *"}}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(notification_config.get_config("global")["retention_days"], 35)

    def test_foreign_user_and_group_recipients_are_rejected(self):
        from django.contrib.auth.models import Group

        from accounts.models import TenantGroup

        group = Group.objects.create(name="Other recipients")
        TenantGroup.objects.create(tenant=self.b, auth_group=group, name="Other")
        for field, value in (("users", self.other.pk), ("groups", group.pk)):
            response = self.client.post(
                RULES,
                {
                    "name": "No",
                    "events": ["run_failed"],
                    "subscriptions": [{"channel_uuid": str(self.ca.uuid), field: [value]}],
                },
                format="json",
            )
            self.assertEqual(response.status_code, 400)

    def test_previous_statistics_window_cannot_count_another_tenant(self):
        for channel in (self.ca, self.cb):
            record = NotificationRecord.objects.create(
                channel_link=channel, provider_type="email", source_app="lens", payload={}, status="success"
            )
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=timezone.now() - timedelta(days=2))
        today = timezone.now().date()
        response = self.client.get(
            ROOT + "notification-stats/",
            {"start_date": str(today - timedelta(days=1)), "end_date": str(today), "granularity": "day"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["summary"]["total"], 0)
        self.assertEqual(response.data["summary_prev"]["total"], 1)
        self.assertEqual(len(response.data["series"]), 24)

    def test_statistics_respects_selected_timezone_for_day_and_month(self):
        for timestamp, status in (
            ("2026-11-22T15:59:59+00:00", "failed"),
            ("2026-11-22T16:00:00+00:00", "success"),
            ("2026-11-23T15:59:59+00:00", "failed"),
            ("2026-11-23T16:00:00+00:00", "success"),
        ):
            record = NotificationRecord.objects.create(
                channel_link=self.ca, provider_type="email", source_app="lens", payload={}, status=status
            )
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=datetime.fromisoformat(timestamp))
        params = {"start_date": "2026-11-23", "end_date": "2026-11-23", "granularity": "day"}
        result = self.client.get(ROOT + "notification-stats/", {**params, "timezone": "Asia/Shanghai"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["summary"]["total"], 2)
        self.assertEqual(result.data["series"][0]["success"], 1)
        self.assertEqual(result.data["series"][23]["failed"], 1)
        self.assertEqual(sum(row["count"] for row in result.data["series"]), 2)
        legacy = self.client.get(ROOT + "notification-stats/", params)
        self.assertEqual(legacy.data["series"][15]["failed"], 1)
        self.assertEqual(legacy.data["series"][16]["success"], 1)
        month = self.client.get(
            ROOT + "notification-stats/",
            {"start_date": "2026-11-01", "end_date": "2026-11-30", "granularity": "month", "timezone": "Asia/Shanghai"},
        )
        self.assertEqual(month.data["series"][22]["count"], 2)

    def test_statistics_timezone_handles_repeated_and_missing_dst_hours(self):
        for timestamp in ("2026-11-01T05:30:00+00:00", "2026-11-01T06:30:00+00:00"):
            record = NotificationRecord.objects.create(
                channel_link=self.ca, provider_type="email", source_app="lens", payload={}, status="success"
            )
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=datetime.fromisoformat(timestamp))
        result = self.client.get(
            ROOT + "notification-stats/",
            {
                "start_date": "2026-11-01",
                "end_date": "2026-11-01",
                "granularity": "day",
                "timezone": "America/New_York",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["summary"]["total"], 2)
        self.assertEqual(result.data["series"][1]["success"], 2)
        self.assertEqual(sum(row["count"] for row in result.data["series"]), 2)
        following_day = self.client.get(
            ROOT + "notification-stats/",
            {
                "start_date": "2026-11-02",
                "end_date": "2026-11-02",
                "granularity": "day",
                "timezone": "America/New_York",
            },
        )
        self.assertEqual(following_day.data["summary"]["total"], 0)
        self.assertEqual(following_day.data["summary_prev"]["total"], 2)
        spring = self.client.get(
            ROOT + "notification-stats/",
            {
                "start_date": "2026-03-08",
                "end_date": "2026-03-08",
                "granularity": "day",
                "timezone": "America/New_York",
            },
        )
        self.assertEqual(spring.status_code, 200)
        self.assertEqual(spring.data["series"][2]["count"], 0)

    def test_statistics_rejects_invalid_timezone(self):
        result = self.client.get(ROOT + "notification-stats/", {"timezone": "Not/A_Timezone"})
        self.assertEqual(result.status_code, 400)
        self.assertIn("timezone", result.data)

    def test_record_date_filters_use_requested_timezone_and_preserve_utc_default(self):
        for timestamp in ("2026-11-22T15:59:59+00:00", "2026-11-22T16:00:00+00:00"):
            record = NotificationRecord.objects.create(
                channel_link=self.ca, provider_type="email", source_app="lens", payload={}, status="success"
            )
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=datetime.fromisoformat(timestamp))
        params = {"start_date": "2026-11-23", "end_date": "2026-11-23"}
        local = self.client.get(ROOT + "notification-records/", {**params, "timezone": "Asia/Shanghai"})
        self.assertEqual(local.status_code, 200)
        self.assertEqual(local.data["total"], 1)
        self.assertEqual(local.data["status_counts"]["total_sent"], 1)
        legacy = self.client.get(ROOT + "notification-records/", params)
        self.assertEqual(legacy.data["total"], 0)
        invalid = self.client.get(ROOT + "notification-records/", {"timezone": "Not/A_Timezone"})
        self.assertEqual(invalid.status_code, 400)

    def test_year_statistics_keep_the_year_for_cross_year_months(self):
        for timestamp in ("2025-12-01T02:00:00+00:00", "2026-12-01T02:00:00+00:00"):
            record = NotificationRecord.objects.create(
                channel_link=self.ca, provider_type="email", source_app="lens", payload={}, status="success"
            )
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=datetime.fromisoformat(timestamp))
        result = self.client.get(
            ROOT + "notification-stats/",
            {
                "start_date": "2025-12-01",
                "end_date": "2026-12-01",
                "granularity": "year",
                "timezone": "Asia/Shanghai",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["summary"]["total"], 2)
        buckets = {row["bucket"]: row["count"] for row in result.data["series"]}
        self.assertEqual(buckets["2025-12"], 1)
        self.assertEqual(buckets["2026-12"], 1)
        self.assertEqual(sum(buckets.values()), 2)

    def test_unbounded_statistics_do_not_fold_other_days_into_hourly_buckets(self):
        for days_ago in (0, 1):
            record = NotificationRecord.objects.create(
                channel_link=self.ca, provider_type="email", source_app="lens", payload={}, status="success"
            )
            NotificationRecord.objects.filter(pk=record.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
        result = self.client.get(ROOT + "notification-stats/", {"granularity": "day", "timezone": "UTC"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["summary"]["total"], 2)
        self.assertEqual(sum(row["count"] for row in result.data["series"]), 1)

    def test_registration_completion_cannot_update_another_tenants_app(self):
        channel = NotificationChannel.objects.create(
            name="Foreign app", channel_type="feishu_app", config={"app_id": "original", "app_secret": "keep"}
        )
        NotificationChannelScope.objects.create(channel=channel, tenant=self.b)
        state = {
            "device_code": "owned-code",
            "verification_uri_complete": "https://example.com/qr",
            "interval": 2,
            "expires_in": 100,
        }
        with patch("core.views.notification_records.device_registration.begin_app_registration", return_value=state):
            self.client.post(ROOT + "channels/feishu-app/register/start/")
        with patch(
            "core.views.notification_records.device_registration.poll_app_registration",
            return_value={"status": "success", "client_id": "new-id", "client_secret": "new-secret"},
        ):
            response = self.client.get(ROOT + "channels/feishu-app/register/poll/", {"device_code": "owned-code"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("new-secret", str(response.data))
        new_channel = NotificationChannel.objects.get(uuid=response.data["channel"]["uuid"])
        self.assertEqual(new_channel.ownership.tenant_id, self.a.pk)
        channel.refresh_from_db()
        self.assertEqual(channel.config["app_secret"], "keep")

    def test_feishu_test_never_falls_back_to_another_tenants_credentials(self):
        foreign = NotificationChannel.objects.create(
            channel_type="feishu_app", name="Foreign app", config={"app_id": "foreign", "app_secret": "secret"}
        )
        NotificationChannelScope.objects.create(channel=foreign, tenant=self.b)
        personal = NotificationChannel.objects.create(
            channel_type="feishu_app", name="Personal", user=self.admin, config={"open_id": "person"}
        )
        NotificationChannelScope.objects.create(channel=personal, tenant=self.a)
        with patch("core.views.notification_targets.notification_test.send_test_message") as send:
            response = self.client.post(ROOT + f"channels/{personal.uuid}/test/")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data, {"success": False, "error_code": "NOTIFICATION_FEISHU_APP_REQUIRED"})
            send.assert_not_called()

    def test_backfill_assigns_legacy_channels_and_surviving_record_ownership(self):
        import importlib
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection

        from lens.models import NotificationRecordScope

        default, _ = Tenant.objects.get_or_create(slug="default", defaults={"name": "Default"})
        channel = NotificationChannel.objects.create(name="Legacy", channel_type="email")
        personal = NotificationChannel.objects.create(name="Personal legacy", channel_type="email", user=self.other)
        record = NotificationRecord.objects.create(source_app="legacy", provider_type="email", payload={})
        backfill = importlib.import_module("lens.migrations.0070_multitenancy").backfill_notification_ownership
        editor = SimpleNamespace(connection=connection)
        backfill(apps, editor)
        backfill(apps, editor)
        self.assertEqual(channel.ownership.tenant_id, default.pk)
        self.assertEqual(personal.ownership.tenant_id, self.b.pk)
        self.assertEqual(NotificationRecordScope.objects.get(record=record).tenant_id, default.pk)
