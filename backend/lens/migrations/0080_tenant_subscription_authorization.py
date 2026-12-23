from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("lens", "0079_tenant_subscription_connections"),
    ]

    operations = [
        migrations.AddField(
            model_name="lensnode",
            name="tenant_acp_subscription_authorization",
            field=models.UUIDField(null=True, blank=True, unique=True),
        ),
        # Keep personal authorization data readable by the previous API during deployment.
        migrations.SeparateDatabaseAndState(state_operations=[
            migrations.RemoveField(model_name="lensnode", name="acp_subscription_authorization"),
            migrations.RemoveField(model_name="lensnode", name="acp_subscription_user"),
        ]),
    ]
