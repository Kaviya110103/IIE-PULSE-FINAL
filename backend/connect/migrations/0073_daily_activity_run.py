from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [('connect', '0072_completed_student_report_snapshot')]

    operations = [
        migrations.AddField(
            model_name='dailyactivityattempt',
            name='auto_submitted',
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name='DailyActivityRun',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('started_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('deadline', models.DateTimeField()),
                ('duration_minutes', models.PositiveSmallIntegerField()),
                ('answers', models.JSONField(default=list)),
                ('challenge', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='connect.dailyactivitychallenge')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='connect.students')),
            ],
            options={'unique_together': {('student', 'challenge')}},
        ),
    ]
