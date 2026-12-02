"""Verify searchable session history remains scoped to its owner and tenant."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.models import Assistant, Message, Run, Session, SharedQA


class SessionHistoryTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="History", slug="history")
        self.foreign_tenant = Tenant.objects.create(name="Foreign", slug="history-foreign")
        self.user = get_user_model().objects.create_user(username="history-owner")
        self.other = get_user_model().objects.create_user(username="history-other")
        TenantMembership.objects.create(user=self.user, tenant=self.tenant, role="member")
        TenantMembership.objects.create(user=self.other, tenant=self.tenant, role="member")
        self.assistant = Assistant.objects.create(
            name="History assistant", slug="history-assistant", tenant=self.tenant, visibility="tenant"
        )
        self.first = self.session("First", self.user, self.tenant)
        self.second = self.session("Second", self.user, self.tenant)
        self.session("Foreign owner", self.other, self.tenant)
        self.session("Foreign tenant", self.user, self.foreign_tenant)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def session(self, title, user, tenant):
        return Session.objects.create(assistant=self.assistant, user=user, tenant=tenant, title=title)

    def test_search_status_pagination_and_owner_scope(self):
        message = Message.objects.create(session=self.first, role="user", content="Needle in conversation", sequence=1)
        Message.objects.create(session=self.first, role="assistant", content="Answer", sequence=2)
        Run.objects.create(session=self.first, tenant=self.tenant, input_message=message, status=Run.Status.FAILED)
        Message.objects.create(session=self.second, role="system", content="Needle hidden", sequence=1)

        response = self.client.get("/api/lens/sessions/history/", {"search": "needle", "failed": "true"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(row["uuid"], str(self.first.uuid))
        self.assertEqual(row["message_count"], 2)
        self.assertTrue(row["has_failed_runs"])

        response = self.client.get("/api/lens/sessions/history/", {"page_size": 1, "page": 2})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)

    def test_activity_date_filters_include_sessions_without_runs(self):
        old = timezone.now() - timedelta(days=10)
        Session.objects.filter(pk=self.first.pk).update(updated_at=old)
        threshold = timezone.now() - timedelta(days=7)
        response = self.client.get("/api/lens/sessions/history/", {"updated_before": threshold.isoformat()})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([row["uuid"] for row in response.data["results"]], [str(self.first.uuid)])
        response = self.client.get("/api/lens/sessions/history/", {"updated_after": "bad"})
        self.assertEqual(response.status_code, 400)

    def test_corrupt_foreign_run_does_not_change_history_aggregates(self):
        message = Message.objects.create(session=self.first, role="user", content="Private foreign", sequence=1)
        run = Run.objects.create(
            session=self.first, tenant=self.foreign_tenant, input_message=message, status=Run.Status.FAILED
        )
        message.run = run
        message.save(update_fields=["run"])
        response = self.client.get("/api/lens/sessions/history/", {"search": "Private foreign"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 0)

    def test_history_shared_status_uses_published_shares_owned_by_user_in_tenant(self):
        message = Message.objects.create(session=self.first, role="user", content="Question", sequence=1)
        run = Run.objects.create(session=self.first, tenant=self.tenant, input_message=message)
        share = SharedQA.objects.create(
            run=run, assistant=self.assistant, token="history-share", published_by=self.user,
            status=SharedQA.Status.PUBLISHED,
        )
        response = self.client.get("/api/lens/sessions/history/")
        rows = {row["uuid"]: row for row in response.data["results"]}
        self.assertTrue(rows[str(self.first.uuid)]["has_shared_qa"])
        self.assertFalse(rows[str(self.second.uuid)]["has_shared_qa"])

        share.status = SharedQA.Status.HIDDEN
        share.save(update_fields=["status"])
        SharedQA.objects.create(run=run, assistant=self.assistant, token="other-share", published_by=self.other)
        foreign = Run.objects.create(session=self.first, tenant=self.foreign_tenant, input_message=message)
        SharedQA.objects.create(run=foreign, assistant=self.assistant, token="foreign-share", published_by=self.user)
        response = self.client.get("/api/lens/sessions/history/")
        rows = {row["uuid"]: row for row in response.data["results"]}
        self.assertFalse(rows[str(self.first.uuid)]["has_shared_qa"])
