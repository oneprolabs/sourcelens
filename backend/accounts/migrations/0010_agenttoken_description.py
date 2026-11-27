from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0009_multitenancy")]

    operations = [
        migrations.AddField(
            model_name="agenttoken",
            name="description",
            field=models.CharField(blank=True, db_default="", default="", max_length=200),
        ),
    ]
