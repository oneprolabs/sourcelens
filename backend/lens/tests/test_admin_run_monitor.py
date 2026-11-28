"""Verify monitoring filters use the displayed state of each scoped run."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.models import Assistant, Message, Run, Session


class AdminRunMonitorTests(TestCase):
    """Keep operational filter counts and rows consistent across pages."""

    def test_monitor_states_match_filtered_rows_and_preserve_raw_status(self):
        tenant = Tenant.objects.create(name="Monitor tenant", slug="monitor-tenant")
        foreign = Tenant.objects.create(name="Other tenant", slug="monitor-other")
        client = APIClient()
        url = "/api/lens/admin/runs/"

        def make_session(owner):
            user = get_user_model().objects.create_user(username=owner.slug)
            TenantMembership.objects.create(tenant=owner, user=user, role="tenant_admin")
            assistant = Assistant.objects.create(tenant=owner, name="Demo assistant", slug=owner.slug)
            return Session.objects.create(tenant=owner, user=user, assistant=assistant)

        def make_run(session, status, outcome="", question="monitor target"):
            message = Message.objects.create(
                session=session, role="user", sequence=session.message_set.count() + 1, content=question
            )
            return Run.objects.bulk_create(
                [Run(tenant=session.tenant, session=session, input_message=message, status=status, outcome=outcome)]
            )[0]

        session = make_session(tenant)
        client.force_authenticate(session.user)
        complete = make_run(session, Run.Status.DONE, Run.Outcome.COMPLETED)
        legacy = make_run(session, Run.Status.DONE)
        partial = make_run(session, Run.Status.DONE, Run.Outcome.PARTIAL)
        blocked = make_run(session, Run.Status.DONE, Run.Outcome.BLOCKED)
        failed = make_run(session, Run.Status.FAILED)
        queued = make_run(session, Run.Status.QUEUED)
        running = make_run(session, Run.Status.RUNNING)
        streaming = make_run(session, Run.Status.STREAMING)
        cancelled = make_run(session, Run.Status.CANCELLED)
        awaiting = make_run(session, Run.Status.AWAITING_USER_INPUT)
        make_run(session, Run.Status.DONE, Run.Outcome.BLOCKED, question="other question")
        make_run(make_session(foreign), Run.Status.DONE, Run.Outcome.BLOCKED)

        states = {
            "done": [complete, legacy],
            "failed": [failed],
            "running": [running, streaming],
            "queued": [queued],
            "cancelled": [cancelled],
            "blocked": [blocked],
            "partial": [partial],
            "awaiting_user_input": [awaiting],
        }
        counts = {key: len(rows) for key, rows in states.items()}
        for key, expected in states.items():
            with self.subTest(key=key):
                data = client.get(url, {"monitor_status": key, "q": "monitor target"}).data
                self.assertEqual(data["monitor_summary"], counts)
                self.assertEqual(data["total"], len(expected))
                self.assertEqual({row["uuid"] for row in data["results"]}, {str(run.uuid) for run in expected})
        page = client.get(url, {"monitor_status": "done", "q": "monitor target", "page_size": 1, "page": 2}).data
        self.assertEqual((page["total"], len(page["results"])), (2, 1))
        self.assertEqual(page["monitor_summary"], counts)
        raw = client.get(url, {"status": "done", "q": "monitor target"}).data
        self.assertEqual((raw["total"], raw["summary"]["done"], raw["result_summary"]["failed"]), (4, 4, 2))
        history = client.get(url, {"result": "failed", "q": "monitor target"}).data
        self.assertEqual({row["uuid"] for row in history["results"]}, {str(failed.uuid), str(blocked.uuid)})
