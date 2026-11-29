"""Keep the original upgrade path for databases that have applied one step."""

from importlib import import_module

from django.db import migrations


combined = import_module(".0088_model_failover_and_alert_inbox", __package__).Migration


class Migration(migrations.Migration):

    dependencies = [
        ("agentcore_metering", "0019_increase_cost_precision"),
        # Depend on the final original key so Django rejects a partial squash.
        ("lens", "0089_protected_run_preprocessing"),
    ]

    operations = combined.model_failover_operations
