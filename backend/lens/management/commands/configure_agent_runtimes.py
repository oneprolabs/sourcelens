"""Control the rollout of versioned runtime matching for platform Runs."""

from django.core.management.base import BaseCommand
from django.db import transaction

from lens.runtime_capabilities import lock_runtime_rollout


class Command(BaseCommand):
    """Switch versioned placement on after compatible components are active."""

    help = __doc__

    def add_arguments(self, parser):
        """Accept an enable or pause action."""

        parser.add_argument("action", choices=["enable", "pause"])

    @transaction.atomic
    def handle(self, *args, action, **options):
        """Change admission of new snapshots without affecting frozen Runs."""

        setting = lock_runtime_rollout()
        setting.value = action == "enable"
        setting.save(update_fields=["value", "updated_at"])
