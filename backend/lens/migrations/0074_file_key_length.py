"""Allow tenant-scoped file keys to exceed the legacy 100-character limit."""

from django.db import migrations, models

import lens.models


class Migration(migrations.Migration):
    dependencies = [("lens", "0073_chatgpt_connector")]

    operations = [
        migrations.AlterField(
            model_name="messageattachment",
            name="file",
            field=models.ImageField(max_length=500, upload_to=lens.models.message_attachment_upload_to),
        ),
        migrations.AlterField(
            model_name="runoutputfile",
            name="file",
            field=models.FileField(
                max_length=500,
                storage=lens.models.deliverable_storage,
                upload_to=lens.models.run_output_file_upload_to,
            ),
        ),
        migrations.AlterField(
            model_name="sharedqafile",
            name="file",
            field=models.FileField(
                max_length=500,
                storage=lens.models.deliverable_storage,
                upload_to=lens.models.shared_qa_file_upload_to,
            ),
        ),
    ]
