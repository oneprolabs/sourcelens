from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("lens", "0078_runtime_connections"),
    ]

    operations = [
        migrations.AddField(
            model_name="runtimeconnection",
            name="model_source",
            field=models.CharField(default="platform_managed", db_default="platform_managed", max_length=24),
        ),
        migrations.AddField(
            model_name="runtimeconnection",
            name="subscription_model_id",
            field=models.CharField(blank=True, db_default="", default="", max_length=120),
        ),
        migrations.AlterField(
            model_name="runtimeconnection",
            name="allow_subscription",
            field=models.BooleanField(default=False, db_default=False),
        ),
        migrations.AlterField(
            model_name="lensnode",
            name="acp_subscription_user",
            field=models.ForeignKey(
                settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                related_name="+", db_constraint=False,
            ),
        ),
        # Old API instances still read these columns during the deployment overlap.
        migrations.SeparateDatabaseAndState(state_operations=[
            migrations.RemoveField(model_name="runtimeconnection", name="allow_subscription"),
            migrations.RemoveField(model_name="assistant", name="runtime_model_mode"),
        ]),
    ]
