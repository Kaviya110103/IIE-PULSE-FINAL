"""Publish a 60-question daily challenge from admin-managed CSV banks."""

import hashlib
import json
import random
from datetime import time

from django.db import transaction
from django.utils import timezone

from .models import PracticeQuestionCursor, Quiz, QuizQuestion


CHALLENGE_SOURCE_PREFIX = 'admin-daily:challenge:'
DAILY_QUESTION_COUNT = 60
PUBLISH_TIME = time(10, 0)


def sync_admin_practice_challenges(now=None):
    """Return the latest challenge, publishing once per local day at 10:00.

    The first challenge is available immediately when the first learner opens
    the module, even before 10:00. The daily command handles later releases.
    """
    now = now or timezone.now()
    today = timezone.localtime(now).date()
    with transaction.atomic():
        sources = list(Quiz.objects.select_for_update().filter(
            quiz_scope='admin_global', is_published=True, external_source_key__isnull=True,
        ).order_by('publish_date', 'id'))
        latest = Quiz.objects.filter(
            external_source_key__startswith=CHALLENGE_SOURCE_PREFIX,
            is_published=True,
        ).order_by('-publish_date', '-id').first()
        if not sources:
            return latest, False
        if latest and timezone.localtime(latest.publish_date or latest.created_at).date() == today:
            return latest, False
        if latest and timezone.localtime(now).time() < PUBLISH_TIME:
            return latest, False

        pools = {source.id: list(source.questions.all().order_by('question_number', 'id')) for source in sources}
        if sum(len(pool) for pool in pools.values()) < DAILY_QUESTION_COUNT:
            return latest, False

        cursors = {}
        for source in sources:
            cursor, _ = PracticeQuestionCursor.objects.select_for_update().get_or_create(source=source)
            cursors[source.id] = cursor

        selected = []
        used = {source.id: 0 for source in sources}
        while len(selected) < DAILY_QUESTION_COUNT:
            advanced = False
            for source in sources:
                pool = pools[source.id]
                if used[source.id] >= len(pool):
                    continue
                cursor = cursors[source.id]
                selected.append(pool[(cursor.next_offset + used[source.id]) % len(pool)])
                used[source.id] += 1
                advanced = True
                if len(selected) == DAILY_QUESTION_COUNT:
                    break
            if not advanced:
                return latest, False

        number = Quiz.objects.filter(external_source_key__startswith=CHALLENGE_SOURCE_PREFIX).count() + 1
        source_key = f'{CHALLENGE_SOURCE_PREFIX}{number}'
        random.Random(today.isoformat() + source_key).shuffle(selected)
        data = [{
            'question_number': index,
            'question_text': question.question_text,
            'option_a': question.option_a, 'option_b': question.option_b,
            'option_c': question.option_c, 'option_d': question.option_d,
            'correct_answer': question.correct_answer,
            'explanation': question.explanation or '', 'marks': question.marks or 1,
        } for index, question in enumerate(selected, 1)]
        challenge = Quiz.objects.create(
            title=f'Day {number} Challenge', quiz_scope='admin_global', audience='both',
            is_published=True, publish_date=now, duration_minutes=0, passing_marks=35,
            total_questions=len(data), total_marks=sum(item['marks'] for item in data),
            external_source_key=source_key,
            external_source_hash=hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
        )
        QuizQuestion.objects.bulk_create([QuizQuestion(quiz=challenge, **item) for item in data])
        for source in sources:
            cursor = cursors[source.id]
            cursor.next_offset = (cursor.next_offset + used[source.id]) % len(pools[source.id])
            cursor.save(update_fields=['next_offset'])
        return challenge, True
