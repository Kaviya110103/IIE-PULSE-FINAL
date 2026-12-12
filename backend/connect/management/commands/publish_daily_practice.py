from django.core.management.base import BaseCommand
class Command(BaseCommand):
    help = 'Deprecated: skillset CSV questions are available immediately after upload.'

    def handle(self, *args, **options):
        self.stdout.write('Daily skillset publishing is disabled; remove this scheduled job.')
