from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0071_employee_signature')]

    operations = [
        migrations.AddField(
            model_name='completedstudent',
            name='report_snapshot',
            field=models.JSONField(blank=True, null=True),
        ),
    ]
