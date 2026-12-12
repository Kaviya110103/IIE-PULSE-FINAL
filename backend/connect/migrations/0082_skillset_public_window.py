from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0081_skillset_results_and_retry')]

    operations = [
        migrations.AddField(
            model_name='skillsetprogress', name='public_window_started_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='skillsetprogress', name='public_window_answer_count',
            field=models.PositiveIntegerField(default=0),
        ),
    ]
