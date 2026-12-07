"""Opt private code assistants into the ACP runtime."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lens", "0071_ensure_datasource_history_index")]

    operations = [
        migrations.AddField(
            model_name="assistant",
            name="use_acp",
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.AddConstraint(
            model_name="assistant",
            constraint=models.CheckConstraint(
                condition=models.Q(use_acp=False)
                | models.Q(
                    visibility="private",
                    capability="code_analysis",
                    routing_mode="direct",
                    is_system=False,
                ),
                name="lens_assistant_acp_private_code",
            ),
        ),
    ]
