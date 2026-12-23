"""Add credential and backfill references."""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("lens", "0077_tenant_setting"),
    ]

    operations = [
        migrations.AddField(
            model_name="run",
            name="agent_token_ref",
            field=models.UUIDField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name="automationexecution",
            name="backfill_for",
            field=models.DateTimeField(null=True),
        ),
        migrations.AlterField(
            model_name="automationexecution",
            name="kind",
            field=models.CharField(
                choices=[("scheduled", "Scheduled"), ("trial", "Trial"), ("backfill", "Backfill")],
                max_length=12,
            ),
        ),
        migrations.RemoveConstraint(model_name="automationexecution", name="lens_automation_slot_kind"),
        migrations.AddConstraint(
            model_name="automationexecution",
            constraint=models.CheckConstraint(
                condition=(
                    Q(kind="scheduled", scheduled_at__isnull=False, backfill_for__isnull=True)
                    | Q(kind="trial", scheduled_at__isnull=True, backfill_for__isnull=True)
                    | Q(kind="backfill", scheduled_at__isnull=True, backfill_for__isnull=False)
                ),
                name="lens_automation_slot_kind",
            ),
        ),
    ]
