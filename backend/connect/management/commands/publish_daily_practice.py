from django.core.management.base import BaseCommand
from django.utils import timezone

from connect.admin_practice import sync_admin_practice_challenges
from connect.push import send_daily_practice_push


class Command(BaseCommand):
    help = 'Publish the 10:00 IST skillset challenge and send retryable Expo pushes.'

    def handle(self, *args, **options):
        challenge, created = sync_admin_practice_challenges()
        if challenge is None:
            self.stdout.write('No daily challenge: publish CSV banks with at least 60 questions.')
            return
        if timezone.localtime(challenge.publish_date).date() != timezone.localdate():
            self.stdout.write('Waiting for the next 10:00 IST release.')
            return
        sent = send_daily_practice_push(challenge)
        self.stdout.write(self.style.SUCCESS(
            f'{challenge.title}: {"published" if created else "already published"}; {sent} push notifications accepted.'
        ))
