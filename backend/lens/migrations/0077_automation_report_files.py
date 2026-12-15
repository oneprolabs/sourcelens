from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lens", "0076_automation")]

    operations = [
        migrations.AddField(
            model_name="automationreport",
            name="files",
            field=models.ManyToManyField(blank=True, related_name="automation_reports", to="lens.runoutputfile"),
        ),
    ]
