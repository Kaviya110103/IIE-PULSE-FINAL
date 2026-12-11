from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0078_daily_practice_delivery')]

    operations = [
        migrations.CreateModel(
            name='SkillsetProgress',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('learner_key', models.CharField(max_length=120, unique=True)),
                ('seen_question_ids', models.JSONField(default=list)),
                ('current_question_id', models.PositiveBigIntegerField(blank=True, null=True)),
                ('selected_answer', models.CharField(blank=True, max_length=1)),
                ('correct_count', models.PositiveIntegerField(default=0)),
                ('wrong_count', models.PositiveIntegerField(default=0)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
