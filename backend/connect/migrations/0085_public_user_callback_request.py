from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0084_alter_practicepushdelivery_challenge_and_more')]

    operations = [
        migrations.AddField(
            model_name='publicuser',
            name='callback_requested_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
