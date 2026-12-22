"""Store the selected ACP model source and personal node authorization."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lens", "0078_remove_assistant_acp_constraint"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="assistant", name="runtime_model_mode",
            field=models.CharField(max_length=24, default="platform_managed", db_default="platform_managed"),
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
    ]
