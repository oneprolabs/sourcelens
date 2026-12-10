"""Verify the public projection of actual LensNode tool activity."""

from unittest import TestCase

from lens.runtime_events import public_step_detail


class PublicToolProgressTests(TestCase):
    def test_replay_exposes_only_allowed_progress_fields(self):
        activity_id = "a" * 32
        event = {
            "visibility": "user",
            "event_type": "tool.progress",
            "payload": {
                "id": activity_id,
                "kind": "github",
                "status": "in_progress",
                "arguments": {"repositories": ["private-repo"]},
                "result": "private data",
            },
        }
        detail = public_step_detail({
            "events": [
                event,
                {**event, "payload": {**event["payload"], "status": "failed"}},
                {**event, "payload": {**event["payload"], "kind": "unknown"}},
                {**event, "payload": {**event["payload"], "id": "raw-provider-call-id"}},
            ],
        })
        self.assertEqual(
            [item["payload"] for item in detail["events"]],
            [
                {"id": activity_id, "kind": "github", "status": "in_progress"},
                {"id": activity_id, "kind": "github", "status": "failed"},
            ],
        )
