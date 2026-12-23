"""Preserve legacy report profiles and add credential and backfill references."""

from django.db import migrations, models
from django.db.models import F, Q


def configure_existing_reports(apps, schema_editor):
    """Move existing report behavior to Assistant settings before workers switch."""

    database = schema_editor.connection.alias
    task = apps.get_model("lens", "AutomationTask")
    assistant = apps.get_model("lens", "Assistant")
    assistants = assistant.objects.using(database)
    scheduled = task.objects.using(database).filter(assistant__tenant_id=F("tenant_id"))

    # Preserve the restricted profile even when its package is currently unavailable.
    testplanit = {
        assistant_id
        for assistant_id, name in scheduled.values_list("assistant_id", "name").iterator()
        if name.strip() in {"测试质量日报", "TestPlanIt Quality Report"}
    }

    for profile, queryset in (
        ("testplanit_report", assistants.filter(pk__in=testplanit)),
        ("acp_report", assistants.filter(pk__in=scheduled.values("assistant_id"), use_acp=True)),
    ):
        for row in queryset.iterator():
            settings = row.settings if isinstance(row.settings, dict) else {}
            if "execution_profile" not in settings:
                assistants.filter(pk=row.pk).update(settings={**settings, "execution_profile": profile})


class Migration(migrations.Migration):
    dependencies = [
        ("lens", "0077_tenant_setting"),
    ]

    operations = [
        migrations.RunPython(configure_existing_reports, migrations.RunPython.noop),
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
