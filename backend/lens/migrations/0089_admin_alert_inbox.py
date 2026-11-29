"""Keep the original upgrade path for databases that have applied one step."""

from importlib import import_module

from django.conf import settings
from django.db import migrations


combined = import_module(".0088_model_failover_and_alert_inbox", __package__).Migration


class Migration(migrations.Migration):

    dependencies = [
        ("lens", "0088_model_failover_state"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = combined.alert_inbox_operations
