from django.db import migrations
from django.db.models import Q
from django.utils import timezone


def publish_existing_banks(apps, schema_editor):
    Quiz = apps.get_model('connect', 'Quiz')
    Quiz.objects.filter(
        quiz_scope='admin_global', external_source_key__isnull=True,
    ).filter(
        Q(is_published=False) | Q(scheduled_publish_at__isnull=False),
    ).update(is_published=True, scheduled_publish_at=None, publish_date=timezone.now())


class Migration(migrations.Migration):
    dependencies = [('connect', '0079_skillset_progress')]

    operations = [migrations.RunPython(publish_existing_banks, migrations.RunPython.noop)]
