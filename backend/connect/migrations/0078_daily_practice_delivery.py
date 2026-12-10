from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('connect', '0077_quiz_sheet_source')]

    operations = [
        migrations.CreateModel(
            name='PracticeQuestionCursor',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('next_offset', models.PositiveIntegerField(default=0)),
                ('source', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='practice_cursor', to='connect.quiz')),
            ],
        ),
        migrations.CreateModel(
            name='PracticePushDelivery',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token', models.CharField(max_length=255)),
                ('sent_at', models.DateTimeField(auto_now_add=True)),
                ('challenge', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='connect.quiz')),
            ],
        ),
        migrations.AddConstraint(
            model_name='practicepushdelivery',
            constraint=models.UniqueConstraint(fields=('challenge', 'token'), name='unique_practice_challenge_push'),
        ),
    ]
