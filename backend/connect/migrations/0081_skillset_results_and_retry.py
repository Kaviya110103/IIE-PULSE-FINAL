from django.db import migrations, models
import django.db.models.deletion


def backfill_existing_progress(apps, schema_editor):
    Progress = apps.get_model('connect', 'SkillsetProgress')
    Answer = apps.get_model('connect', 'SkillsetAnswer')
    Question = apps.get_model('connect', 'QuizQuestion')
    for progress in Progress.objects.exclude(seen_question_ids=[]).iterator():
        ids = list(dict.fromkeys(progress.seen_question_ids or []))
        if progress.current_question_id and not progress.selected_answer:
            ids = [pk for pk in ids if pk != progress.current_question_id]
        for offset in range(0, len(ids), 500):
            records = []
            for question in Question.objects.filter(pk__in=ids[offset:offset + 500]):
                records.append(Answer(
                    progress_id=progress.pk, question_id=question.pk,
                    question_text=question.question_text,
                    option_a=question.option_a or '', option_b=question.option_b or '',
                    option_c=question.option_c or '', option_d=question.option_d or '',
                    correct_answer=question.correct_answer,
                    explanation=question.explanation or '',
                    primary_selected=progress.selected_answer if question.pk == progress.current_question_id else '',
                ))
            Answer.objects.bulk_create(records, batch_size=500, ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [('connect', '0080_immediate_skillset_banks')]

    operations = [
        migrations.AddField(model_name='skillsetprogress', name='phase', field=models.CharField(default='primary', max_length=12)),
        migrations.AddField(model_name='skillsetprogress', name='retry_question_ids', field=models.JSONField(default=list)),
        migrations.AddField(model_name='skillsetprogress', name='retry_seen_question_ids', field=models.JSONField(default=list)),
        migrations.AddField(model_name='skillsetprogress', name='retry_correct_count', field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name='skillsetprogress', name='retry_wrong_count', field=models.PositiveIntegerField(default=0)),
        migrations.CreateModel(
            name='SkillsetAnswer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('question_id', models.PositiveBigIntegerField()),
                ('question_text', models.TextField()),
                ('option_a', models.CharField(max_length=500)),
                ('option_b', models.CharField(max_length=500)),
                ('option_c', models.CharField(blank=True, max_length=500)),
                ('option_d', models.CharField(blank=True, max_length=500)),
                ('correct_answer', models.CharField(max_length=1)),
                ('explanation', models.TextField(blank=True)),
                ('primary_selected', models.CharField(blank=True, max_length=1)),
                ('retry_selected', models.CharField(blank=True, max_length=1)),
                ('progress', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='answer_records', to='connect.skillsetprogress')),
            ],
        ),
        migrations.AddConstraint(model_name='skillsetanswer', constraint=models.UniqueConstraint(fields=('progress', 'question_id'), name='unique_skillset_answer')),
        migrations.RunPython(backfill_existing_progress, migrations.RunPython.noop),
    ]
