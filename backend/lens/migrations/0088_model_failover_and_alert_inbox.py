"""Apply the model and alert tables together on databases without either table."""

from importlib import import_module

from django.conf import settings
from django.db import migrations

delivery = import_module(".0071_tenant_node_and_run_delivery", __package__).Migration


class Migration(migrations.Migration):

    replaces = [
        ("lens", "0088_model_failover_state"),
        ("lens", "0089_admin_alert_inbox"),
    ]

    dependencies = [
        ("agentcore_metering", "0019_increase_cost_precision"),
        # Keep the final original key as a guard against a partial delivery squash.
        ("lens", "0089_protected_run_preprocessing"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = delivery.model_failover_operations + delivery.alert_inbox_operations
