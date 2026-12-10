"""Manage new assistant ACP opt-ins during a blue/green rollout."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lens.acp_rollout import lock_acp_opt_in
from lens.models import Assistant, EvaluationRun, Run, RunExecution


class Command(BaseCommand):
    """Keep rollback to a backend that does not understand ACP safe."""

    help = __doc__

    def add_arguments(self, parser):
        """Accept an opt-in change or a checked rollback preparation."""
        parser.add_argument("action", choices=["enable", "pause", "prepare-rollback"])

    @transaction.atomic
    def handle(self, *args, action, **options):
        """Block rollback until assistants and their submitted runs are drained."""
        setting = lock_acp_opt_in()
        if action == "prepare-rollback":
            if Assistant.objects.filter(use_acp=True).exists():
                raise CommandError("Turn off ACP on all assistants before rolling back.")
            if RunExecution.objects.filter(
                runtime_snapshot__use_acp=True,
                run__status__in=[
                    Run.Status.QUEUED,
                    Run.Status.RUNNING,
                    Run.Status.STREAMING,
                    Run.Status.AWAITING_USER_INPUT,
                ],
            ).exists():
                raise CommandError("Wait for ACP runs to finish or cancel them before rolling back.")
            if EvaluationRun.objects.filter(
                config_snapshot__assistant__use_acp=True,
                status__in=[EvaluationRun.Status.QUEUED, EvaluationRun.Status.RUNNING, EvaluationRun.Status.PAUSED],
            ).exists():
                raise CommandError("Cancel unfinished ACP evaluation batches before rolling back.")
        setting.value = action == "enable"
        setting.save(update_fields=["value", "updated_at"])
