from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lens", "0081_runtime_model_selection")]

    operations = [
        migrations.AddField(
            model_name="session",
            name="model_ref",
            field=models.UUIDField(blank=True, null=True),
        ),
    ]
