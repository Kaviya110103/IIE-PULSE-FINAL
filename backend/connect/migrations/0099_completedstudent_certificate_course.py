from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('connect', '0098_completedstudent_counselor_handoff')]

    operations = [
        migrations.AddField(
            model_name='completedstudent',
            name='certificate_course',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='completed_certificates', to='connect.courses',
            ),
        ),
    ]
