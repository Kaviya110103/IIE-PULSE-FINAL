from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('connect', '0097_courses_total_hours'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name='completedstudent', name='counselor_handoff_required', field=models.BooleanField(default=False)),
        migrations.AddField(model_name='completedstudent', name='counselor_handoff_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='completedstudent', name='counselor_handoff_by', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='graduate_handoffs', to=settings.AUTH_USER_MODEL)),
    ]
