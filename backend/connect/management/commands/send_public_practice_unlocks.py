from django.core.management.base import BaseCommand

from connect.push import send_due_public_practice_unlocks


class Command(BaseCommand):
    help = 'Send one push when a public learner\'s 12-hour skillset practice lock expires.'

    def handle(self, *args, **options):
        count = send_due_public_practice_unlocks()
        self.stdout.write(self.style.SUCCESS(f'Sent {count} public skillset unlock reminders.'))
