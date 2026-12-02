"""Ensure PostgreSQL installs the datasource history index after the initial squash."""

from importlib import import_module

from django.db import migrations

history_index = import_module("lens.migrations.0050_taskexecution_datasource_history_index")


class Migration(migrations.Migration):
    """Install the existing index outside the squash's transaction."""

    atomic = False
    dependencies = [
        ("agentcore_task_tracker", "0002_rename_execution_table"),
        ("lens", "0070_multitenancy"),
    ]
    operations = [
        migrations.RunPython(
            history_index.create_datasource_history_index,
            migrations.RunPython.noop,
            atomic=False,
        ),
    ]
