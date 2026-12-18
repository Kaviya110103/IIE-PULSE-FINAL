"""One non-repeating skillset round, followed by one wrong-answer retry."""

import random
from datetime import timedelta

from django.core.paginator import Paginator
from django.db import models, transaction
from django.utils import timezone

from .models import QuizQuestion, SkillsetAnswer, SkillsetProgress

PUBLIC_QUESTION_LIMIT = 30
PUBLIC_WINDOW = timedelta(hours=12)
DAY_SIZE = 30
DAY_WAIT = timedelta(hours=12)


def public_limit_state(progress, now=None):
    if not progress or not progress.learner_key.startswith('public:'):
        return {'locked': False, 'unlock_at': None, 'questions_remaining': None}
    now = now or timezone.now()
    started = progress.public_window_started_at
    active = bool(started and now < started + PUBLIC_WINDOW)
    count = progress.public_window_answer_count if active else 0
    locked = count >= PUBLIC_QUESTION_LIMIT
    return {
        'locked': locked,
        'unlock_at': (started + PUBLIC_WINDOW).isoformat() if locked else None,
        'questions_remaining': max(0, PUBLIC_QUESTION_LIMIT - count),
    }


def _question_ids():
    return list(QuizQuestion.objects.filter(
        quiz__quiz_scope='admin_global', quiz__is_published=True,
        quiz__external_source_key__isnull=True,
    ).values_list('id', flat=True))


def day_learner_key(learner_key, day):
    if day < 1:
        raise ValueError('Invalid skillset day.')
    return f'{learner_key}:day:{day}'


def level_attempts(learner_key, level):
    prefix = day_learner_key(learner_key, level)
    return list(SkillsetProgress.objects.filter(
        models.Q(learner_key=prefix) | models.Q(learner_key__startswith=f'{prefix}:attempt:')
    ).order_by('id'))


def score_stars(correct_count):
    if correct_count == DAY_SIZE:
        return 3
    if correct_count >= 22:
        return 2
    if correct_count >= 15:
        return 1
    return 0


def day_status(learner_key, day, now=None, enrolled=False):
    now = now or timezone.now()
    if day < 1:
        raise ValueError('Invalid skillset day.')
    if day == 1:
        return {'status': 'available', 'unlock_at': None}
    previous = [item for item in level_attempts(learner_key, day - 1) if item.phase == 'completed']
    if not previous:
        return {'status': 'locked', 'unlock_at': None}
    if learner_key.startswith('public:') and not enrolled:
        qualifying = next((item for item in previous if item.stars >= 1), None)
        if not qualifying:
            return {'status': 'locked', 'unlock_at': None}
        expiry = qualifying.recharge_expires_at or (qualifying.completed_at + DAY_WAIT if qualifying.completed_at else None)
        if expiry and now < expiry:
            return {'status': 'locked', 'unlock_at': expiry.isoformat()}
    return {'status': 'available', 'unlock_at': None}


def day_list(learner_key, group=None, enrolled=False):
    ids = sorted(_question_ids())
    count = len(ids) // DAY_SIZE
    if not count:
        return []
    attempts_by_level = {}
    prefix = f'{learner_key}:day:'
    for item in SkillsetProgress.objects.filter(learner_key__startswith=prefix).order_by('id'):
        level_text = item.learner_key[len(prefix):].split(':', 1)[0]
        if level_text.isdigit():
            attempts_by_level.setdefault(int(level_text), []).append(item)
    is_public = learner_key.startswith('public:') and not enrolled
    first_incomplete = next((level for level in range(1, count + 1)
                             if not any(item.phase == 'completed' and (not is_public or item.stars >= 1)
                                        for item in attempts_by_level.get(level, []))), count + 1)
    first_visible = ((first_incomplete - 1) // 10) * 10 + 1
    if first_incomplete > count:
        first_visible = ((count - 1) // 10) * 10 + 1
    if group is not None:
        first_visible = min(max(1, group) * 10 - 9, first_visible)
    rows = []
    for level in range(first_visible, min(first_visible + 10, count + 1)):
        attempts = attempts_by_level.get(level, [])
        latest = attempts[-1] if attempts else None
        rows.append({
            'id': level, 'title': f'Level {level} Skillset',
            'started': bool(latest), 'completed': bool(latest and latest.phase == 'completed'),
            'correct_count': latest.correct_count if latest else 0,
            'wrong_count': latest.wrong_count if latest else 0,
            'stars': latest.stars if latest and latest.phase == 'completed' else 0,
            'best_stars': max((item.stars for item in attempts if item.phase == 'completed'), default=0),
            'attempts': len(attempts), **day_status(learner_key, level, enrolled=enrolled),
        })
    return rows


def _ordered(ids, learner_key):
    ordered = sorted(ids)
    random.Random(learner_key).shuffle(ordered)
    return ordered


def _snapshot(progress, question):
    return SkillsetAnswer.objects.get_or_create(
        progress=progress, question_id=question.pk,
        defaults={
            'question_text': question.question_text,
            'option_a': question.option_a or '', 'option_b': question.option_b or '',
            'option_c': question.option_c or '', 'option_d': question.option_d or '',
            'correct_answer': question.correct_answer,
            'explanation': question.explanation or '',
        },
    )[0]


def _summary(progress):
    total = progress.correct_count + progress.wrong_count
    final_correct = progress.correct_count + progress.retry_correct_count
    return {
        'correct_count': progress.correct_count,
        'wrong_count': progress.wrong_count,
        'retry_correct_count': progress.retry_correct_count,
        'retry_wrong_count': progress.retry_wrong_count,
        'percentage': round(100 * progress.correct_count / total, 1) if total else 0,
        'final_percentage': round(100 * final_correct / total, 1) if total else 0,
        'phase': progress.phase,
        'stars': progress.stars,
        'has_retry': bool(progress.retry_question_ids) and not progress.retry_seen_question_ids,
    }


def _level_recharge(progress, enrolled=False):
    expiry = progress.recharge_expires_at
    if progress.learner_key.startswith('public:') and not enrolled and progress.stars >= 1 and expiry:
        return {'locked': timezone.now() < expiry, 'unlock_at': expiry.isoformat()}
    return {'locked': False, 'unlock_at': None}


def stream_state(learner_key, action=None, answer=None, day=None, enrolled=False):
    with transaction.atomic():
        level_mode = day is not None
        if day is not None:
            ids_for_day = sorted(_question_ids())[(day - 1) * DAY_SIZE:day * DAY_SIZE]
            if len(ids_for_day) != DAY_SIZE:
                raise ValueError('This skillset level is not available.')
            if day_status(learner_key, day, enrolled=enrolled)['status'] != 'available':
                raise ValueError('Complete the previous level to unlock this skillset.')
            attempts = level_attempts(learner_key, day)
            latest = attempts[-1] if attempts else None
            if action == 'retake':
                if not latest or latest.phase != 'completed':
                    raise ValueError('Complete this level before retaking it.')
                if learner_key.startswith('public:') and not enrolled and latest.stars > 0:
                    raise ValueError('This level is already qualified.')
                learner_key = f'{day_learner_key(learner_key, day)}:attempt:{len(attempts) + 1}'
                action = None
            else:
                learner_key = latest.learner_key if latest else day_learner_key(learner_key, day)
        progress, _ = SkillsetProgress.objects.select_for_update().get_or_create(learner_key=learner_key)
        ids = ids_for_day if day is not None else _question_ids()
        active_ids = set(ids)
        phase = progress.phase
        is_public = learner_key.startswith('public:') and not enrolled and not level_mode
        if is_public and progress.public_window_started_at and timezone.now() >= progress.public_window_started_at + PUBLIC_WINDOW:
            progress.public_window_started_at = None
            progress.public_window_answer_count = 0
            progress.public_unlock_notified_at = None
        limit = public_limit_state(progress)
        if phase not in ('primary', 'retry', 'completed'):
            phase = progress.phase = 'primary'

        if phase == 'completed':
            if level_mode and action == 'end':
                action = None
            if action == 'retry':
                if level_mode:
                    raise ValueError('Retake the full level instead.')
                if not progress.retry_question_ids or progress.retry_seen_question_ids:
                    raise ValueError('The second chance is unavailable.')
                progress.phase = phase = 'retry'
                progress.current_question_id = None
                progress.selected_answer = ''
            elif action:
                raise ValueError('This challenge is complete.')
        elif action == 'retry':
            raise ValueError('Finish the challenge before starting the second chance.')

        pool = active_ids if phase == 'primary' else set(progress.retry_question_ids)
        seen_field = 'seen_question_ids' if phase == 'primary' else 'retry_seen_question_ids'
        seen = set(getattr(progress, seen_field))
        if progress.current_question_id not in pool:
            progress.current_question_id = None
            progress.selected_answer = ''

        if action == 'answer':
            if not progress.current_question_id:
                raise ValueError('No question is available.')
            if answer not in ('A', 'B', 'C', 'D'):
                raise ValueError('Select an answer from A to D.')
            if not progress.selected_answer:
                if phase == 'primary' and limit['locked']:
                    raise ValueError('Your 30-question practice limit has been reached. Please return after 12 hours.')
                question = QuizQuestion.objects.get(pk=progress.current_question_id)
                record = _snapshot(progress, question)
                field = 'primary_selected' if phase == 'primary' else 'retry_selected'
                if not getattr(record, field):
                    setattr(record, field, answer)
                    record.save(update_fields=[field])
                    if phase == 'primary':
                        if is_public:
                            if progress.public_window_started_at is None:
                                progress.public_window_started_at = timezone.now()
                                progress.public_unlock_notified_at = None
                            progress.public_window_answer_count += 1
                            if progress.public_window_answer_count == PUBLIC_QUESTION_LIMIT:
                                progress.public_window_started_at = timezone.now()
                        if answer == question.correct_answer:
                            progress.correct_count += 1
                        else:
                            progress.wrong_count += 1
                    elif answer == question.correct_answer:
                        progress.retry_correct_count += 1
                    else:
                        progress.retry_wrong_count += 1
                progress.selected_answer = getattr(record, field)
        elif action == 'next':
            if progress.current_question_id and not progress.selected_answer:
                raise ValueError('Answer this question before continuing.')
            if phase == 'primary' and limit['locked']:
                raise ValueError('Your 30-question practice limit has been reached. Please return after 12 hours.')
            progress.current_question_id = None
            progress.selected_answer = ''
        elif action in ('end', 'finish_retry'):
            expected = 'end' if phase == 'primary' else 'finish_retry'
            if action != expected or not pool or pool - seen or (progress.current_question_id and not progress.selected_answer):
                raise ValueError('Complete every question before ending this round.')
            if phase == 'primary':
                progress.retry_question_ids = list(progress.answer_records.exclude(primary_selected='').exclude(
                    primary_selected=models.F('correct_answer'),
                ).values_list('question_id', flat=True))
            progress.phase = 'completed'
            if not progress.completed_at:
                progress.completed_at = timezone.now()
            if level_mode and action == 'end':
                progress.stars = score_stars(progress.correct_count)
                if (learner_key.startswith('public:') and not enrolled and progress.stars >= 1
                        and not any(item.phase == 'completed' and item.stars >= 1 for item in attempts if item.pk != progress.pk)):
                    progress.recharge_expires_at = progress.completed_at + DAY_WAIT
            progress.current_question_id = None
            progress.selected_answer = ''
            progress.save()
            return {**_summary(progress), **(public_limit_state(progress) if not level_mode else _level_recharge(progress, enrolled)),
                    'question': None, 'can_end': False, 'can_finish_retry': False,
                    'can_retake': level_mode and (enrolled or not learner_key.startswith('public:') or progress.stars == 0)}
        elif action not in (None, 'retry'):
            raise ValueError('Invalid practice action.')

        if phase != 'completed' and progress.current_question_id is None and not (phase == 'primary' and limit['locked']):
            remaining = [pk for pk in _ordered(pool, learner_key) if pk not in seen]
            if remaining:
                progress.current_question_id = remaining[0]
                setattr(progress, seen_field, list(getattr(progress, seen_field)) + [remaining[0]])
                seen.add(remaining[0])

        progress.save()
        question = QuizQuestion.objects.filter(pk=progress.current_question_id).first()
        question_data = None
        if question:
            question_data = {
                'id': question.pk, 'question_text': question.question_text,
                'option_a': question.option_a, 'option_b': question.option_b,
                'option_c': question.option_c, 'option_d': question.option_d,
                'selected_answer': progress.selected_answer,
            }
            if progress.selected_answer:
                question_data['correct_answer'] = question.correct_answer
                question_data['explanation'] = question.explanation or ''
        round_done = bool(pool) and not (pool - seen) and bool(progress.selected_answer or not question)
        return {
            **_summary(progress), **(public_limit_state(progress) if not level_mode else _level_recharge(progress, enrolled)), 'question': question_data,
            'can_end': phase == 'primary' and round_done,
            'can_finish_retry': phase == 'retry' and round_done,
            'can_retake': level_mode and phase == 'completed' and (enrolled or not learner_key.startswith('public:') or progress.stars == 0),
        }


def result_page(learner_key, page=1):
    progress = SkillsetProgress.objects.filter(learner_key=learner_key).first()
    if not progress or progress.phase == 'primary':
        raise ValueError('Finish the challenge to view results.')
    records = progress.answer_records.order_by('id')
    paginator = Paginator(records, 30)
    page_obj = paginator.get_page(page)
    results = [{
        'question_text': record.question_text,
        'option_a': record.option_a, 'option_b': record.option_b,
        'option_c': record.option_c, 'option_d': record.option_d,
        'selected_answer': record.primary_selected,
        'retry_selected': record.retry_selected,
        'correct_answer': record.correct_answer,
        'explanation': record.explanation,
        'is_correct': record.primary_selected == record.correct_answer,
    } for record in page_obj]
    return {**_summary(progress), 'results': results,
            'next_page': page_obj.next_page_number() if page_obj.has_next() else None}
