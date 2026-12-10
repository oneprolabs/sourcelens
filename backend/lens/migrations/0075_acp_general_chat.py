"""Allow private direct general-chat assistants to opt into ACP."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lens", "0074_file_key_length")]

    operations = [
        migrations.RemoveConstraint(model_name="assistant", name="lens_assistant_acp_private_code"),
        migrations.AddConstraint(
            model_name="assistant",
            constraint=models.CheckConstraint(
                condition=models.Q(use_acp=False)
                | models.Q(
                    visibility="private", capability__in=["code_analysis", "general_chat"],
                    routing_mode="direct", is_system=False,
                ),
                name="lens_assistant_acp_private_code",
            ),
        ),
    ]
