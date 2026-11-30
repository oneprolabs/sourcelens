"""Keep the original upgrade path for databases that have applied one step."""

from importlib import import_module

from django.conf import settings
from django.db import migrations

delivery = import_module(".0071_tenant_node_and_run_delivery", __package__).Migration


class Migration(migrations.Migration):

    dependencies = [
        ("lens", "0088_model_failover_state"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = delivery.alert_inbox_operations
