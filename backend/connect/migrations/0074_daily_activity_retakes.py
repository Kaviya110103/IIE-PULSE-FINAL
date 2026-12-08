from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0073_daily_activity_run')]

    operations = [
        migrations.AddField(
            model_name='dailyactivityattempt', name='attempt_number',
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name='dailyactivityattempt', name='duration_minutes',
            field=models.PositiveSmallIntegerField(default=10),
        ),
        migrations.AddField(
            model_name='dailyactivityrun', name='attempt_number',
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AlterUniqueTogether(
            name='dailyactivityattempt', unique_together={('student', 'challenge', 'attempt_number')},
        ),
    ]
