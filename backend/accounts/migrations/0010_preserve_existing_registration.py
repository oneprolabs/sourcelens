"""Preserve self-service signup for installations with existing accounts."""

from django.db import migrations


def preserve_existing_signup(apps, schema_editor):
    """Leave fresh installations on the invitation-only default."""
    alias = schema_editor.connection.alias
    if apps.get_model("auth", "User").objects.using(alias).exists():
        apps.get_model("lens", "GlobalSetting").objects.using(alias).get_or_create(
            key="auth.registration_policy",
            defaults={"value": {"mode": "create_tenant"}},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0009_multitenancy"),
        ("lens", "0071_ensure_datasource_history_index"),
    ]

    operations = [migrations.RunPython(preserve_existing_signup, migrations.RunPython.noop)]
