"""Remove the assistant ACP eligibility database constraint."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("lens", "0077_tenant_setting")]

    operations = [
        migrations.RemoveConstraint(model_name="assistant", name="lens_assistant_acp_private_code"),
    ]
