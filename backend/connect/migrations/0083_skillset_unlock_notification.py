from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0082_skillset_public_window')]

    operations = [
        migrations.AddField(
            model_name='skillsetprogress', name='public_unlock_notified_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
