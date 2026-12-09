import logging
import re
import threading

import requests
from django.db import transaction

from .models import Batches, PublicPushToken, SessionNotification, StudentPushToken, Students


logger = logging.getLogger(__name__)
EXPO_PUSH_URL = 'https://exp.host/--/api/v2/push/send'
EXPO_TOKEN_RE = re.compile(r'^(Expo(nent)?PushToken)\[[^\]\s]+\]$')


def send_student_push(user_ids, title, body, route, data=None):
    tokens = list(StudentPushToken.objects.filter(user_id__in=set(user_ids)).values_list('token', flat=True))
    _send_push_tokens(tokens, title, body, route, data, StudentPushToken)


def send_public_push(public_user_ids, title, body, route, data=None):
    tokens = list(PublicPushToken.objects.filter(public_user_id__in=set(public_user_ids)).values_list('token', flat=True))
    _send_push_tokens(tokens, title, body, route, data, PublicPushToken)


def _send_push_tokens(tokens, title, body, route, data, token_model):
    for offset in range(0, len(tokens), 100):
        batch = tokens[offset:offset + 100]
        messages = [
            {'to': token, 'title': title, 'body': body, 'sound': 'default',
             'channelId': 'student-updates', 'data': {'route': route, **(data or {})}}
            for token in batch
        ]
        try:
            response = requests.post(EXPO_PUSH_URL, json=messages, timeout=8)
            response.raise_for_status()
            tickets = response.json().get('data', [])
            invalid = [
                token for token, ticket in zip(batch, tickets)
                if ticket.get('details', {}).get('error') == 'DeviceNotRegistered'
            ]
            if invalid:
                token_model.objects.filter(token__in=invalid).delete()
            for ticket in tickets:
                if ticket.get('status') == 'error':
                    logger.warning('Expo push rejected a notification: %s', ticket.get('message'))
        except (requests.RequestException, ValueError):
            logger.exception('Student push delivery failed')


def queue_student_push(user_ids, title, body, route, data=None):
    ids = tuple(set(user_ids))
    if not ids:
        return

    def dispatch():
        threading.Thread(
            target=send_student_push, args=(ids, title, body, route, data), daemon=True
        ).start()

    transaction.on_commit(dispatch)


def queue_public_push(public_user_ids, title, body, route, data=None):
    ids = tuple(set(public_user_ids))
    if not ids:
        return

    def dispatch():
        threading.Thread(target=send_public_push, args=(ids, title, body, route, data), daemon=True).start()

    transaction.on_commit(dispatch)


def queue_all_public_push(title, body, route, data=None):
    queue_public_push(PublicPushToken.objects.values_list('public_user_id', flat=True), title, body, route, data)


def queue_all_enrolled_student_push(title, body, route, data=None):
    registered = StudentPushToken.objects.values_list('user_id', flat=True)
    user_ids = Students.objects.filter(user_id__in=registered).values_list('user_id', flat=True)
    queue_student_push(user_ids, title, body, route, data)


def send_batch_ending_student_reminders(today=None):
    from datetime import timedelta

    from django.contrib.auth.models import User
    from django.utils import timezone

    from .student_counts import active_students_for_batch

    today = today or timezone.localdate()
    actor = User.objects.filter(is_staff=True).order_by('pk').first()
    sent = 0
    for days in (10, 4):
        for batch in Batches.objects.filter(end_date=today + timedelta(days=days)).select_related('faculty__user'):
            sender = actor or getattr(batch.faculty, 'user', None)
            if not sender:
                continue
            code = batch.batch_code or batch.batch_number
            title = f'Batch ending in {days} days'
            body = f'{code} ends on {batch.end_date.strftime("%d %b %Y")}. Complete your remaining work soon.'
            recipients = []
            for student in active_students_for_batch(batch).select_related('user'):
                if not student.user_id:
                    continue
                _, created = SessionNotification.objects.get_or_create(
                    to_user=student.user,
                    notification_type='batch_ending_soon',
                    title=f'{title} - {code} - {batch.end_date.isoformat()}',
                    defaults={'from_user': sender, 'message': body, 'user': student.user},
                )
                if created:
                    recipients.append(student.user_id)
            if recipients:
                send_student_push(recipients, title, body, '/studentdesk')
                sent += len(recipients)
    return sent
