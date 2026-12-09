import csv
import io
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import DailyActivityAttempt as Attempt, DailyActivityChallenge as Challenge, DailyActivityRun as Run, Employee, Students
from .push import queue_all_enrolled_student_push


ALLOWED_DURATIONS = (10, 15, 20, 25, 30)


def _valid_answers(answers, count):
    return isinstance(answers, list) and len(answers) == count and all(type(value) is int and -1 <= value < 4 for value in answers)


def _finish_attempt(student, item, run, answers, *, auto_submitted=False):
    previous = Attempt.objects.filter(student=student)
    today = timezone.localdate()
    anchor = previous.order_by('cycle_start').values_list('cycle_start', flat=True).first() or today
    return Attempt.objects.create(
        student=student, challenge=item, answers=answers, activity_day=today,
        cycle_start=cycle_for(anchor, today),
        score=sum(answer >= 0 and question['correct'] == answer for question, answer in zip(item.questions, answers)),
        auto_submitted=auto_submitted,
        attempt_number=run.attempt_number, duration_minutes=run.duration_minutes,
    )


def _close_expired_run(student, item):
    with transaction.atomic():
        run = Run.objects.select_for_update().filter(student=student, challenge=item).first()
        if not run or run.deadline > timezone.now():
            return False
        Students.objects.select_for_update().get(pk=student.pk)
        if not Attempt.objects.filter(student=student, challenge=item, attempt_number=run.attempt_number).exists():
            answers = run.answers if _valid_answers(run.answers, len(item.questions)) else [-1] * len(item.questions)
            _finish_attempt(student, item, run, answers, auto_submitted=True)
        return True


def _close_expired_runs(student):
    for run in Run.objects.filter(student=student, deadline__lte=timezone.now()).select_related('challenge'):
        _close_expired_run(student, run.challenge)


def parse_questions(upload):
    headers = ['question', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_answer', 'explanation']
    if not upload or upload.size > 2_000_000:
        raise ValidationError('Choose a CSV file under 2 MB.')
    try:
        reader = csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig')), strict=True)
        aliases = {'questions': 'question', 'explaination': 'explanation'}
        names = [h.strip().lower().replace(' ', '_') for h in reader.fieldnames or []]
        reader.fieldnames = [aliases.get(h, h) for h in names]
        if not set(headers).issubset(reader.fieldnames) or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValidationError('Required CSV columns: Questions, Option A, Option B, Option C, Option D, Correct Answer, Explaination.')
        questions = []
        for row in reader:
            values = [(row[h] or '').strip() for h in headers]
            question, *options, key, explanation = values
            answer = key.upper()
            if answer in ('A', 'B', 'C', 'D'):
                correct_index = ord(answer) - ord('A')
            else:
                matches = [index for index, option in enumerate(options) if option.casefold() == key.casefold()]
                correct_index = matches[0] if len(matches) == 1 else None
            if not all(values) or None in row or len({option.casefold() for option in options}) != 4 or correct_index is None:
                raise ValidationError(f'Invalid row {reader.line_num}: supply four distinct options, an answer A-D or the exact option value, and an explanation.')
            questions.append(dict(question=question, options=options, correct=correct_index, explanation=explanation))
            if len(questions) > 500:
                raise ValidationError('A challenge can contain at most 500 questions.')
    except (UnicodeError, csv.Error) as exc:
        raise ValidationError('Use a valid UTF-8 CSV file.') from exc
    if not questions:
        raise ValidationError('Include at least one question.')
    return questions


def student_for(request):
    student = Students.objects.filter(user=request.user).first()
    if not student:
        raise PermissionDenied('Student access required.')
    return student


def cycle_for(anchor, today):
    return anchor + timedelta(days=30 * ((today - anchor).days // 30))


def unseen(student):
    return Challenge.objects.filter(is_deleted=False).exclude(viewed_by=student).exclude(pk__in=Attempt.objects.filter(student=student).values('challenge_id'))


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def activity_inbox(request):
    student = student_for(request)
    if request.method == 'POST':
        ids = request.data.get('ids')
        if not isinstance(ids, list) or any(type(i) is not int for i in ids):
            raise ValidationError('Expected challenge IDs.')
        Challenge.viewed_by.through.objects.bulk_create([
            Challenge.viewed_by.through(dailyactivitychallenge_id=i, students_id=student.pk)
            for i in unseen(student).filter(pk__in=ids).values_list('pk', flat=True)
        ], ignore_conflicts=True)
    return Response({'unread': list(unseen(student).values_list('pk', flat=True))})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def challenges(request):
    staff = Employee.objects.filter(user=request.user).first()
    if request.method == 'POST':
        if not staff:
            raise PermissionDenied('Staff access required.')
        title = str(request.data.get('title', '')).strip()
        category = request.data.get('category')
        if not title or len(title) > 200 or category not in ('Aptitude', 'Grammar', 'Behaviour'):
            raise ValidationError('Enter a title (up to 200 characters) and a valid category.')
        item = Challenge.objects.create(title=title, category=category, uploader=staff, questions=parse_questions(request.FILES.get('file')))
        queue_all_enrolled_student_push(
            'New daily challenge', f'{category}: {title} is ready to try.', '/challenge'
        )
        return Response({'id': item.pk}, status=201)
    student = None if staff else student_for(request)
    if student:
        _close_expired_runs(student)
    attempts = [] if staff else list(Attempt.objects.filter(student=student).select_related('challenge').order_by('-submitted_at', '-pk'))
    runs = {} if staff else {run.challenge_id: run for run in Run.objects.filter(student=student)}
    done = {a.challenge_id for a in attempts}
    latest = {}
    for attempt in attempts:
        latest.setdefault(attempt.challenge_id, attempt.pk)
    cycle_counts = {}
    counted = set()
    for a in reversed(attempts):
        if a.auto_submitted or a.challenge_id in counted:
            continue
        counted.add(a.challenge_id)
        cycle_counts[a.cycle_start] = cycle_counts.get(a.cycle_start, 0) + 1
    today = timezone.localdate()
    current = cycle_for(min(cycle_counts), today) if cycle_counts else today
    return Response({
        'challenges': [dict(id=c.pk, title=c.title, category=c.category, uploaded_at=c.uploaded_at,
                            uploader=f'{c.uploader.first_name} {c.uploader.last_name or ""}'.strip(),
                            total=len(c.questions), completed=c.pk in done,
                            deadline=runs[c.pk].deadline if c.pk in runs and not any(a.challenge_id == c.pk and a.attempt_number == runs[c.pk].attempt_number for a in attempts) else None,
                            duration_minutes=runs[c.pk].duration_minutes if c.pk in runs else None)
                       | {'can_delete': bool(staff and c.uploader_id == staff.pk)}
                       for c in Challenge.objects.filter(is_deleted=False).select_related('uploader').order_by('-uploaded_at')],
        'results': [dict(id=a.challenge_id, attempt_id=a.pk, attempt_number=a.attempt_number,
                         title=a.challenge.title, category=a.challenge.category,
                         date=a.submitted_at, score=a.score, total=len(a.answers),
                         duration_minutes=a.duration_minutes, auto_submitted=a.auto_submitted,
                         can_retake=not a.challenge.is_deleted and latest[a.challenge_id] == a.pk
                         and (a.challenge_id not in runs or runs[a.challenge_id].attempt_number == a.attempt_number),
                         in_progress=a.challenge_id in runs and runs[a.challenge_id].attempt_number > a.attempt_number
                         and latest[a.challenge_id] == a.pk,
                         deadline=runs[a.challenge_id].deadline if a.challenge_id in runs and runs[a.challenge_id].attempt_number > a.attempt_number and latest[a.challenge_id] == a.pk else None) for a in attempts],
        'streak': min(30, cycle_counts.get(current, 0)), 'completed': len(done),
        'history': [dict(start=start, days=min(30, count)) for start, count in cycle_counts.items() if start != current],
    })


@api_view(['GET', 'POST', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def challenge_detail(request, pk):
    item = get_object_or_404(Challenge, pk=pk)
    if request.method == 'DELETE':
        if not Employee.objects.filter(pk=item.uploader_id, user=request.user).exists():
            raise PermissionDenied('Only the uploading trainer can delete this challenge.')
        Challenge.objects.filter(pk=pk).update(is_deleted=True)
        return Response(status=204)
    if item.is_deleted and not (request.method == 'GET' and Attempt.objects.filter(challenge=item, student__user=request.user).exists()):
        return Response({'detail': 'Challenge no longer available.'}, status=404)
    if request.method == 'GET' and Employee.objects.filter(user=request.user).exists():
        return Response({'title': item.title, 'questions': item.questions})
    student = student_for(request)
    _close_expired_run(student, item)
    if request.method == 'POST':
        answers = request.data.get('answers')
        if not _valid_answers(answers, len(item.questions)) or -1 in answers:
            raise ValidationError('Select one answer for every question.')
        with transaction.atomic():
            get_object_or_404(Challenge.objects.select_for_update(), pk=pk, is_deleted=False)
            Students.objects.select_for_update().get(pk=student.pk)
            run = Run.objects.select_for_update().filter(student=student, challenge=item).first()
            if not run:
                raise ValidationError('Start the challenge and choose a duration first.')
            if Attempt.objects.filter(student=student, challenge=item, attempt_number=run.attempt_number).exists():
                return Response({'detail': 'Already submitted.'}, status=409)
            if run.deadline <= timezone.now():
                _close_expired_run(student, item)
                return Response({'detail': 'Time is up. Your challenge was completed automatically.'}, status=409)
            _finish_attempt(student, item, run, answers)
        return Response({'submitted': True}, status=201)
    if request.method == 'PATCH':
        answers = request.data.get('answers')
        if not _valid_answers(answers, len(item.questions)):
            raise ValidationError('Invalid answers.')
        with transaction.atomic():
            run = Run.objects.select_for_update().filter(student=student, challenge=item).first()
            if not run or Attempt.objects.filter(student=student, challenge=item, attempt_number=run.attempt_number).exists() or run.deadline <= timezone.now():
                return Response({'detail': 'Challenge is no longer active.'}, status=409)
            run.answers = answers
            run.save(update_fields=['answers'])
        return Response({'saved': True})
    run = Run.objects.filter(student=student, challenge=item).first()
    attempt_id = request.query_params.get('attempt_id')
    if attempt_id:
        attempt = get_object_or_404(Attempt, pk=attempt_id, student=student, challenge=item)
    else:
        attempt = Attempt.objects.filter(student=student, challenge=item, attempt_number=run.attempt_number).first() if run else Attempt.objects.filter(student=student, challenge=item).order_by('-attempt_number').first()
    if not attempt and not run:
        return Response({'detail': 'Choose a duration and start the challenge first.'}, status=403)
    return Response({'title': item.title, 'completed': bool(attempt), 'questions': [
        dict(**q, selected=attempt.answers[i]) if attempt else dict(question=q['question'], options=q['options'])
        for i, q in enumerate(item.questions)
    ], 'deadline': run.deadline if run and not attempt else None,
       'duration_minutes': run.duration_minutes if run and not attempt else None,
       'answers': run.answers if run and not attempt else None,
       'auto_submitted': attempt.auto_submitted if attempt else False,
       'attempt_number': attempt.attempt_number if attempt else run.attempt_number})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def start_challenge(request, pk):
    student = student_for(request)
    item = get_object_or_404(Challenge, pk=pk, is_deleted=False)
    try:
        duration = int(request.data.get('duration_minutes'))
    except (TypeError, ValueError):
        raise ValidationError('Choose a duration of 10, 15, 20, 25, or 30 minutes.')
    if duration not in ALLOWED_DURATIONS:
        raise ValidationError('Choose a duration of 10, 15, 20, 25, or 30 minutes.')
    _close_expired_run(student, item)
    retake = request.data.get('retake') is True
    with transaction.atomic():
        Students.objects.select_for_update().get(pk=student.pk)
        run = Run.objects.select_for_update().filter(student=student, challenge=item).first()
        if run and Attempt.objects.filter(student=student, challenge=item, attempt_number=run.attempt_number).exists():
            if not retake:
                return Response({'detail': 'Already completed.'}, status=409)
            run.attempt_number += 1
            run.started_at = timezone.now()
            run.deadline = run.started_at + timedelta(minutes=duration)
            run.duration_minutes = duration
            run.answers = [-1] * len(item.questions)
            run.save(update_fields=['attempt_number', 'started_at', 'deadline', 'duration_minutes', 'answers'])
        elif not run:
            if Attempt.objects.filter(student=student, challenge=item).exists():
                if not retake:
                    return Response({'detail': 'Already completed.'}, status=409)
                attempt_number = Attempt.objects.filter(student=student, challenge=item).order_by('-attempt_number').values_list('attempt_number', flat=True).first() + 1
            else:
                attempt_number = 1
            started_at = timezone.now()
            run = Run.objects.create(
                student=student, challenge=item, attempt_number=attempt_number,
                started_at=started_at, duration_minutes=duration,
                deadline=started_at + timedelta(minutes=duration), answers=[-1] * len(item.questions),
            )
    return Response({'deadline': run.deadline, 'duration_minutes': run.duration_minutes})
