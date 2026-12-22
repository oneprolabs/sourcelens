"""Add independent defaults for gateway and personal Codex models."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lens", "0080_runtime_connections")]

    operations = [
        migrations.AddField(
            model_name="runtimeconnection",
            name="default_model_ref",
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="assistant",
            name="subscription_model_id",
            field=models.CharField(blank=True, db_default="", default="", max_length=120),
        ),
    ]
