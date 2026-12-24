"""Assert the container startup initialization executes steps in dependency order."""

from io import StringIO
from unittest.mock import patch

from django.test import SimpleTestCase

from core.management.commands.sourcelens_init import Command


class SourceLensInitOrderTests(SimpleTestCase):
    """Keep the documented migrate, bootstrap, periodic, collectstatic order locked."""

    def test_handle_runs_startup_steps_in_order(self):
        events = []

        def record_command(name, *args, **kwargs):
            events.append(f"command:{name}")

        def record_superuser():
            events.append("superuser")

        def record_lensnode():
            events.append("lensnode")

        command = Command(stdout=StringIO(), stderr=StringIO())

        with (
            patch(
                "core.management.commands.sourcelens_init.call_command",
                side_effect=record_command,
            ),
            patch.object(Command, "_ensure_superuser", side_effect=record_superuser),
            patch.object(Command, "_ensure_default_lensnode", side_effect=record_lensnode),
        ):
            command.handle(
                skip_collectstatic=False,
                skip_superuser=False,
                skip_periodic_tasks=False,
            )

        self.assertEqual(
            events,
            [
                "command:migrate",
                "superuser",
                "lensnode",
                "command:register_periodic_tasks",
                "command:collectstatic",
            ],
        )
