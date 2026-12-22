"""Manage new assistant ACP opt-ins during a blue/green rollout."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lens.acp_rollout import lock_acp_opt_in
from lens.models import Assistant, EvaluationRun, Run, RunExecution
from lens.runtime_capabilities import SNAPSHOT_KEY, lock_runtime_rollout
from lens.runtime_connections import CONNECTION_SNAPSHOT_KEY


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
            runtime_rollout = lock_runtime_rollout()
            if runtime_rollout.value is True:
                raise CommandError("Pause versioned agent runtime matching before rolling back.")
            if RunExecution.objects.filter(
                runtime_snapshot__has_key=SNAPSHOT_KEY,
                run__status__in=[
                    Run.Status.QUEUED, Run.Status.RUNNING, Run.Status.STREAMING, Run.Status.AWAITING_USER_INPUT,
                ],
            ).exists():
                raise CommandError("Wait for versioned agent Runs to finish or cancel them before rolling back.")
            if EvaluationRun.objects.filter(
                config_snapshot__has_key=SNAPSHOT_KEY,
                status__in=[EvaluationRun.Status.QUEUED, EvaluationRun.Status.RUNNING, EvaluationRun.Status.PAUSED],
            ).exists():
                raise CommandError("Cancel unfinished versioned agent evaluation batches before rolling back.")
            if Assistant.objects.filter(use_acp=True).exists():
                raise CommandError("Turn off ACP on all assistants before rolling back.")
            if Assistant.objects.filter(runtime_connection__isnull=False).exists():
                raise CommandError("Remove managed runtime connections from assistants before rolling back.")
            if RunExecution.objects.filter(
                **{f"runtime_snapshot__{CONNECTION_SNAPSHOT_KEY}__managed": True},
                run__status__in=[
                    Run.Status.QUEUED, Run.Status.RUNNING, Run.Status.STREAMING, Run.Status.AWAITING_USER_INPUT,
                ],
            ).exists():
                raise CommandError("Wait for managed runtime Runs to finish or cancel them before rolling back.")
            if EvaluationRun.objects.filter(
                **{f"config_snapshot__{CONNECTION_SNAPSHOT_KEY}__managed": True},
                status__in=[EvaluationRun.Status.QUEUED, EvaluationRun.Status.RUNNING, EvaluationRun.Status.PAUSED],
            ).exists():
                raise CommandError("Cancel unfinished managed runtime evaluation batches before rolling back.")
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
