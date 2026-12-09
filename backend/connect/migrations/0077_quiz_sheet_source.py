from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0076_public_push_token')]

    operations = [
        migrations.AddField(
            model_name='quiz', name='external_source_key',
            field=models.CharField(blank=True, max_length=160, null=True, unique=True),
        ),
        migrations.AddField(
            model_name='quiz', name='external_source_hash',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
    ]
