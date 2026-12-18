from datetime import timedelta

from django.db import migrations, models


def backfill_level_results(apps, schema_editor):
    Progress = apps.get_model('connect', 'SkillsetProgress')
    for progress in Progress.objects.filter(learner_key__contains=':day:', phase='completed').iterator():
        correct = progress.correct_count
        progress.stars = 3 if correct == 30 else 2 if correct >= 22 else 1 if correct >= 15 else 0
        if (progress.learner_key.startswith('public:') and progress.learner_key.endswith(':day:1')
                and progress.stars == 1 and progress.completed_at):
            progress.recharge_expires_at = progress.completed_at + timedelta(hours=12)
        progress.save(update_fields=['stars', 'recharge_expires_at'])


class Migration(migrations.Migration):
    dependencies = [('connect', '0085_public_user_callback_request')]

    operations = [
        migrations.AddField(model_name='skillsetprogress', name='completed_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='skillsetprogress', name='stars', field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddField(model_name='skillsetprogress', name='recharge_expires_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(backfill_level_results, migrations.RunPython.noop),
    ]
