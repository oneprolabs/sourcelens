"""Verify monitoring filters use the displayed state of each scoped run."""

from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.models import Assistant, LensNode, Message, ProtectedRunPreprocessing, Run, RunExecution, Session


class AdminRunMonitorTests(TestCase):
    """Keep operational filter counts and rows consistent across pages."""

    def make_session(self, owner):
        user = get_user_model().objects.create_user(username=owner.slug)
        TenantMembership.objects.create(tenant=owner, user=user, role="tenant_admin")
        assistant = Assistant.objects.create(tenant=owner, name="Demo assistant", slug=owner.slug)
        return Session.objects.create(tenant=owner, user=user, assistant=assistant)

    def test_monitor_states_match_filtered_rows_and_preserve_raw_status(self):
        tenant = Tenant.objects.create(name="Monitor tenant", slug="monitor-tenant")
        foreign = Tenant.objects.create(name="Other tenant", slug="monitor-other")
        client = APIClient()
        url = "/api/lens/admin/runs/"

        def make_run(session, status, outcome="", question="monitor target"):
            message = Message.objects.create(
                session=session, role="user", sequence=session.message_set.count() + 1, content=question
            )
            return Run.objects.bulk_create(
                [Run(tenant=session.tenant, session=session, input_message=message, status=status, outcome=outcome)]
            )[0]

        session = self.make_session(tenant)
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
        make_run(self.make_session(foreign), Run.Status.DONE, Run.Outcome.BLOCKED)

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

    def test_stall_warning_uses_scoped_dispatch_activity_not_run_age(self):
        tenant = Tenant.objects.create(name="Monitor tenant", slug="monitor-tenant")
        foreign = Tenant.objects.create(name="Other tenant", slug="monitor-other")
        session = self.make_session(tenant)
        node = LensNode.objects.create(name="Monitor node")
        now = timezone.now()
        old = now - timedelta(minutes=11)
        url = "/api/lens/admin/runs/"
        client = APIClient()
        client.force_authenticate(session.user)

        def make_run(
            owner=session, *, status=Run.Status.RUNNING, activity=old, admitted_at=old,
            dispatch=True, resume_by=None, question="activity target",
        ):
            message = Message.objects.create(
                session=owner, role="user", sequence=owner.message_set.count() + 1, content=question,
            )
            run = Run.objects.bulk_create([Run(
                tenant=owner.tenant, session=owner, input_message=message, status=status, started_at=old,
                lensnode=node, admission_id=uuid4(), last_activity_at=activity, resume_by=resume_by,
            )])[0]
            RunExecution.objects.create(
                run=run, lensnode=node, dispatch_id=uuid4() if dispatch else None,
                status=RunExecution.Status.RUNNING if admitted_at else RunExecution.Status.DISPATCHED,
                started_at=old, admitted_at=admitted_at,
            )
            return run

        stalled = make_run()
        streaming = make_run(status=Run.Status.STREAMING)
        fresh = make_run(activity=now - timedelta(minutes=9))
        missing_activity = make_run(activity=None)
        fresh_admission = make_run(admitted_at=now)
        node_queued = make_run(admitted_at=None)
        pending = make_run(dispatch=False)
        queued = make_run(status=Run.Status.QUEUED)
        completed = make_run(status=Run.Status.DONE)
        awaiting = make_run(resume_by=now + timedelta(minutes=5))
        protected = make_run()
        lease = ProtectedRunPreprocessing.objects.create(
            run=protected, admission_id=protected.admission_id, lensnode=node, tenant=tenant,
            expected_document_count=1, deadline_at=now + timedelta(minutes=1), lease_expires_at=now,
        )
        make_run(self.make_session(foreign))
        make_run(question="outside search")

        payload = client.get(url, {"q": "activity target"}).data
        self.assertEqual(payload["monitor_stalled_count"], 2)
        flags = {row["uuid"]: row["monitor_suspected_stalled"] for row in payload["results"]}
        self.assertEqual(
            {str(run.uuid): True for run in (stalled, streaming)} | {
                str(run.uuid): False for run in (
                    fresh, missing_activity, fresh_admission, node_queued, pending, queued, completed,
                    awaiting, protected,
                )
            },
            flags,
        )
        paginated = client.get(url, {"q": "activity target", "monitor_status": "done", "page_size": 1}).data
        self.assertEqual(paginated["monitor_stalled_count"], 2)
        self.assertFalse(paginated["results"][0]["monitor_suspected_stalled"])
        running = client.get(url, {"q": "activity target", "monitor_status": "running"}).data
        self.assertEqual(running["total"], 9)

        ProtectedRunPreprocessing.objects.filter(pk=lease.pk).update(deadline_at=now)
        Run.objects.filter(pk=stalled.pk).update(last_activity_at=now)
        payload = client.get(url, {"q": "activity target"}).data
        self.assertEqual(payload["monitor_stalled_count"], 2)
        self.assertEqual(
            {row["uuid"] for row in payload["results"] if row["monitor_suspected_stalled"]},
            {str(streaming.uuid), str(protected.uuid)},
        )
