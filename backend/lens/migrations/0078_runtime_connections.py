"""Consolidate runtime connections, personal authorization, and model selection."""

import uuid
from uuid import UUID

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


DEEP = UUID("00000000-0000-4000-8000-000000000001")
CODEX = UUID("00000000-0000-4000-8000-000000000002")


def seed_connections(apps, schema_editor):
    """Seed shared runtime connections and migrate assistants to the final identity field."""

    connections = apps.get_model("lens", "RuntimeConnection").objects.using(schema_editor.connection.alias)
    assistants = apps.get_model("lens", "Assistant").objects.using(schema_editor.connection.alias)
    connections.create(uuid=DEEP, name="Deep Agents", runtime_id="deep-agents")
    connections.create(uuid=CODEX, name="Codex ACP", runtime_id="codex", allow_subscription=True)
    assistants.filter(runtime_connection__isnull=True, use_acp=True).update(runtime_connection_id=CODEX)
    assistants.filter(runtime_connection__isnull=True).update(runtime_connection_id=DEEP)
    schema_editor.connection.check_constraints()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0011_automation"),
        ("lens", "0077_tenant_setting"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    replaces = [
        ("lens", "0078_remove_assistant_acp_constraint"),
        ("lens", "0079_acp_subscription"),
        ("lens", "0080_runtime_connections"),
        ("lens", "0081_runtime_model_selection"),
        ("lens", "0082_session_model_selection"),
        ("lens", "0083_session_subscription_model_id"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="assistant", name="lens_assistant_acp_private_code"),
        migrations.AddField(
            model_name="assistant", name="runtime_model_mode",
            field=models.CharField(max_length=24, default="platform_managed", db_default="platform_managed"),
        ),
        migrations.AddField(
            model_name="assistant", name="subscription_model_id",
            field=models.CharField(blank=True, db_default="", default="", max_length=120),
        ),
        migrations.AddField(
            model_name="lensnode", name="acp_subscription_only",
            field=models.BooleanField(default=False, db_default=False),
        ),
        migrations.AddField(
            model_name="lensnode", name="acp_subscription_user",
            field=models.ForeignKey(
                settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
            ),
        ),
        migrations.AddField(
            model_name="lensnode", name="acp_subscription_authorization",
            field=models.UUIDField(null=True, blank=True, unique=True),
        ),
        migrations.AddField(
            model_name="session", name="model_ref",
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="session", name="subscription_model_id",
            field=models.CharField(blank=True, db_default="", default="", max_length=120),
        ),
        migrations.CreateModel(
            name="RuntimeConnection",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "uuid",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=120)),
                ("runtime_id", models.CharField(max_length=32)),
                ("default_model_ref", models.UUIDField(blank=True, null=True)),
                ("allow_subscription", models.BooleanField(default=False)),
                ("enabled", models.BooleanField(default=True)),
                ("version", models.PositiveIntegerField(default=1)),
                (
                    "lensnode",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        to="lens.lensnode",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="runtime_connections",
                        to="accounts.tenant",
                    ),
                ),
            ],
            options={
                "ordering": ("name", "uuid"),
                "constraints": [
                    models.UniqueConstraint(fields=("tenant", "name"), name="lens_runtime_connection_name_uniq"),
                ],
            },
        ),
        migrations.AddField(
            model_name="assistant",
            name="runtime_connection",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="assistants",
                to="lens.runtimeconnection",
                to_field="uuid",
            ),
        ),
        migrations.RunPython(seed_connections),
        migrations.AlterField(
            model_name="assistant",
            name="runtime_connection",
            field=models.ForeignKey(
                "lens.RuntimeConnection",
                to_field="uuid",
                default=DEEP,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="assistants",
            ),
        ),
        migrations.RemoveField(model_name="assistant", name="use_acp"),
    ]
