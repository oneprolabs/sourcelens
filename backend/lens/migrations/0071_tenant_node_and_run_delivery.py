import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def convert_private_approvals(apps, schema_editor):
    node = apps.get_model("lens", "LensNode")
    node.objects.filter(owner_tenant__isnull=False, enrollment_status="approved").update(
        enrollment_status="private_approved"
    )


def restore_private_approvals(apps, schema_editor):
    node = apps.get_model("lens", "LensNode")
    if node.objects.filter(owner_tenant__isnull=False).exists():
        raise RuntimeError("Remove private nodes before reversing their approval isolation migration.")


def ensure_dispatch_connection_default(apps, schema_editor):
    model = apps.get_model("lens", "RunDispatchAttempt")
    field = model._meta.get_field("delivery_connection_id")
    table = schema_editor.quote_name(model._meta.db_table)
    column = schema_editor.quote_name(field.column)
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(f"ALTER TABLE {table} ALTER COLUMN {column} SET DEFAULT ''")
        return
    old_field = field.clone()
    old_field.model = model
    old_field.concrete = field.concrete
    old_field.column = field.column
    old_field.attname = field.attname
    old_field.db_default = models.NOT_PROVIDED
    schema_editor.alter_field(model, old_field, field, strict=False)


def install_protocol_guards(apps, schema_editor):
    """Keep existing credential namespaces and reject legacy protected admissions."""

    vendor = schema_editor.connection.vendor
    namespace_change = "(substr(OLD.auth_token_hash, 1, 3) = 'v2$') <> (substr(NEW.auth_token_hash, 1, 3) = 'v2$')"
    fresh_admission = (
        "NEW.status IN ('running', 'streaming') AND (NEW.admission_id IS NULL OR "
        "(OLD.status NOT IN ('running', 'streaming') "
        "AND OLD.admission_id IS NOT DISTINCT FROM NEW.admission_id)) "
        "AND EXISTS (SELECT 1 FROM lens_lensnode WHERE id = NEW.lensnode_id AND substr(auth_token_hash, 1, 3) = 'v2$')"
    )
    guards = (
        ("lens_node_protocol_guard", "lens_lensnode", "auth_token_hash", namespace_change),
        ("lens_run_protocol_guard", "lens_run", "status, admission_id, lensnode_id", fresh_admission),
        (
            "lens_dispatch_protocol_guard",
            "lens_rundispatchattempt",
            "protected_admission_id",
            "OLD.protected_admission_id IS DISTINCT FROM NEW.protected_admission_id",
        ),
    )
    for name, table, columns, predicate in guards:
        if vendor == "postgresql":
            schema_editor.execute(
                f"CREATE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$ "
                f"BEGIN IF {predicate} THEN RAISE EXCEPTION '{name}' USING ERRCODE = '23514'; "
                "END IF; RETURN NEW; END; $$"
            )
            schema_editor.execute(
                f"CREATE TRIGGER {name} BEFORE UPDATE OF {columns} ON {table} FOR EACH ROW "
                f"EXECUTE FUNCTION {name}()"
            )
        elif vendor == "sqlite":
            schema_editor.execute(
                f"CREATE TRIGGER {name} BEFORE UPDATE OF {columns} ON {table} FOR EACH ROW "
                f"WHEN ({predicate}) BEGIN SELECT RAISE(ABORT, '{name}'); END"
            )
        else:
            raise NotImplementedError(f"Protected Run protocol guards require PostgreSQL or SQLite ({vendor})")


class Migration(migrations.Migration):
    # Django 5.1 reads the original migration records when resolving replacements.
    replaces = [
        ("lens", "0071_tenantnodepolicy"),
        ("lens", "0072_tenantnodeselection"),
        ("lens", "0073_lensnode_owner_tenant"),
        ("lens", "0074_private_node_approval_scope"),
        ("lens", "0075_lensnodepolicy"),
        ("lens", "0076_lensnode_tenant_concurrency_limit"),
        ("lens", "0077_run_dispatch_evidence"),
        ("lens", "0078_retry_run_stops"),
        ("lens", "0079_run_dispatch_connection"),
        ("lens", "0080_run_dispatch_connection_db_default"),
        ("lens", "0081_ensure_dispatch_connection_db_default"),
        ("lens", "0082_dispatch_delivery_executor"),
        ("lens", "0083_run_tenant_reservation"),
        ("lens", "0084_run_admission_id"),
        ("lens", "0085_run_dispatch_workspace_id"),
        ("lens", "0086_rundispatchattempt_dispatch_stopped_at"),
        ("lens", "0087_protected_run_protocol"),
        ("lens", "0088_protected_run_delivery"),
        ("lens", "0089_protected_run_preprocessing"),
    ]

    dependencies = [
        ("accounts", "0010_agenttoken_description"),
        ("lens", "0070_multitenancy"),
    ]

    operations = [
        migrations.CreateModel(
            name="TenantNodePolicy",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nodes", models.ManyToManyField(blank=True, related_name="tenant_node_policies", to="lens.lensnode")),
                (
                    "tenant",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE, related_name="node_policy", to="accounts.tenant"
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TenantNodeSelection",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.PositiveBigIntegerField(default=1)),
                (
                    "nodes",
                    models.ManyToManyField(blank=True, related_name="tenant_node_selections", to="lens.lensnode"),
                ),
                (
                    "tenant",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE, related_name="node_selection", to="accounts.tenant"
                    ),
                ),
            ],
        ),
        migrations.AddField(
            model_name="lensnode",
            name="owner_tenant",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="private_nodes",
                to="accounts.tenant",
            ),
        ),
        migrations.AlterField(
            model_name="lensnode",
            name="enrollment_status",
            field=models.CharField(
                choices=[
                    ("pending", "Pending"),
                    ("approved", "Approved"),
                    ("private_approved", "Private approved"),
                    ("rejected", "Rejected"),
                ],
                default="pending",
                max_length=16,
            ),
        ),
        migrations.RunPython(
            code=convert_private_approvals,
            reverse_code=restore_private_approvals,
        ),
        migrations.AddConstraint(
            model_name="lensnode",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("enrollment_status", "approved"), ("owner_tenant__isnull", False), _negated=True),
                    models.Q(("enrollment_status", "private_approved"), ("owner_tenant__isnull", True), _negated=True),
                ),
                name="lens_node_approval_scope",
            ),
        ),
        migrations.CreateModel(
            name="LensNodePolicy",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "mode",
                    models.CharField(choices=[("whitelist", "Whitelist"), ("blacklist", "Blacklist")], max_length=16),
                ),
                ("version", models.PositiveBigIntegerField(default=1)),
                (
                    "node",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="visibility_policy",
                        to="lens.lensnode",
                    ),
                ),
                (
                    "tenants",
                    models.ManyToManyField(
                        blank=True, related_name="lensnode_visibility_policies", to="accounts.tenant"
                    ),
                ),
            ],
        ),
        migrations.AddField(
            model_name="lensnode",
            name="tenant_concurrency_limit",
            field=models.PositiveIntegerField(blank=True, db_default=None, default=None, null=True),
        ),
        migrations.AddConstraint(
            model_name="lensnode",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("tenant_concurrency_limit__isnull", True), ("tenant_concurrency_limit__gte", 1), _connector="OR"
                ),
                name="lens_node_tenant_limit_positive",
            ),
        ),
        migrations.CreateModel(
            name="RunStopConfirmation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("executor_instance_ids", models.JSONField(blank=True, default=list)),
                ("started_executions", models.JSONField(blank=True, default=list)),
                ("stop_confirmed_at", models.DateTimeField()),
                ("source", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("lensnode", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="lens.lensnode")),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="stop_confirmations", to="lens.run"
                    ),
                ),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("run", "lensnode"), name="lens_run_node_stop_unique")],
            },
        ),
        migrations.CreateModel(
            name="RunDispatchAttempt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dispatch_id", models.UUIDField(editable=False, unique=True)),
                ("executor_instance_ids", models.JSONField(blank=True, default=list)),
                ("dispatched_at", models.DateTimeField(auto_now_add=True)),
                ("stopped_at", models.DateTimeField(blank=True, null=True)),
                (
                    "lensnode",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="dispatch_attempts",
                        to="lens.lensnode",
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="dispatch_attempts", to="lens.run"
                    ),
                ),
                ("stop_requested_at", models.DateTimeField(blank=True, null=True)),
                ("delivery_connection_id", models.CharField(blank=True, db_default="", default="", max_length=255)),
            ],
            options={
                "indexes": [models.Index(fields=["run", "lensnode"], name="lens_dispatch_run_node_idx")],
            },
        ),
        migrations.RunPython(
            code=ensure_dispatch_connection_default,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AddField(
            model_name="rundispatchattempt",
            name="delivery_executor_instance_id",
            field=models.CharField(blank=True, db_default="", default="", max_length=128),
        ),
        migrations.CreateModel(
            name="RunTenantReservation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("run_uuid", models.UUIDField()),
                ("acquired_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("released_at", models.DateTimeField(blank=True, null=True)),
                ("lensnode", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="lens.lensnode")),
                (
                    "tenant",
                    models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="accounts.tenant"),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("run_uuid", "lensnode"), name="lens_run_node_reservation_uniq")
                ],
                "indexes": [
                    models.Index(fields=["lensnode", "tenant", "released_at"], name="lens_node_tenant_reserve_idx")
                ],
            },
        ),
        migrations.AddField(
            model_name="run",
            name="admission_id",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="rundispatchattempt",
            name="delivery_workspace_id",
            field=models.CharField(blank=True, db_default="", default="", max_length=64),
        ),
        migrations.AddField(
            model_name="rundispatchattempt",
            name="dispatch_stopped_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="rundispatchattempt",
            name="protected_admission_id",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        # Roll back application images without removing guards from the shared database.
        migrations.RunPython(
            code=install_protocol_guards,
        ),
        migrations.CreateModel(
            name="ProtectedRunEnqueue",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("expected_document_count", models.IntegerField()),
                ("next_attempt_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("run", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to="lens.run")),
            ],
        ),
        migrations.CreateModel(
            name="ProtectedRunStart",
            fields=[
                (
                    "attempt",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        serialize=False,
                        to="lens.rundispatchattempt",
                    ),
                ),
                ("question", models.TextField()),
                ("document_uuids", models.JSONField(default=list)),
                ("resume", models.BooleanField(default=False)),
                ("next_attempt_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name="ProtectedRunPreprocessing",
            fields=[
                ("admission_id", models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ("expected_document_count", models.IntegerField()),
                ("lease_expires_at", models.DateTimeField(db_index=True)),
                ("deadline_at", models.DateTimeField()),
                ("retry_after", models.DateTimeField(null=True)),
                ("lensnode", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="lens.lensnode")),
                ("run", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to="lens.run")),
                (
                    "tenant",
                    models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="accounts.tenant"),
                ),
            ],
        ),
    ]

    # These later operations are consumed by the 0088 and 0089 migration entry points.
    model_failover_operations = [
        migrations.CreateModel(
            name="ModelFailoverState",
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
                ("billing_scope", models.CharField(max_length=36)),
                ("config_revision", models.DateTimeField()),
                ("open_until", models.DateTimeField()),
                ("probe_token", models.UUIDField(blank=True, null=True)),
                ("probe_until", models.DateTimeField(blank=True, null=True)),
                (
                    "config",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="agentcore_metering.llmconfig",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("config", "billing_scope"),
                        name="lens_model_failover_scope_uniq",
                    )
                ],
            },
        ),
    ]

    alert_inbox_operations = [
        migrations.CreateModel(
            name="AlertEventRead",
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
                    "event",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="read_receipts",
                        to="lens.alertevent",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("event", "user"), name="lens_alert_event_read_uniq")],
            },
        ),
    ]
