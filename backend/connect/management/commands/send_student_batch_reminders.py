from django.core.management.base import BaseCommand

from connect.push import send_batch_ending_student_reminders


class Command(BaseCommand):
    help = 'Send student push reminders for batches ending in 10 or 4 days.'

    def handle(self, *args, **options):
        count = send_batch_ending_student_reminders()
        self.stdout.write(self.style.SUCCESS(f'Sent {count} batch-ending reminders.'))
