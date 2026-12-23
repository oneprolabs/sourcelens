"""Preserve the report generators used by existing scheduled tasks."""

from django.db import migrations
from django.db.models import F


def configure_existing_reports(apps, schema_editor):
    """Move existing report behavior to Assistant settings before workers switch."""

    database = schema_editor.connection.alias
    task = apps.get_model("lens", "AutomationTask")
    assistant = apps.get_model("lens", "Assistant")
    assistants = assistant.objects.using(database)
    scheduled = task.objects.using(database).filter(assistant__tenant_id=F("tenant_id"))
    testplanit = scheduled.filter(name__in=("测试质量日报", "TestPlanIt Quality Report")).values("assistant_id")

    for profile, queryset in (
        (
            "testplanit_report",
            assistants.filter(
                pk__in=testplanit, use_acp=False, capability="general_chat", routing_mode="direct",
                skill_bindings__enabled=True, skill_bindings__skill__package_name="testplanit-quality-dashboard",
            ).distinct(),
        ),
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
    ]
