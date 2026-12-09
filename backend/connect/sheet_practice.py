"""Import public practice questions from every tab of the linked Google workbook."""

import hashlib
import io
import json
import logging
import random
import re
import zipfile

import openpyxl
import requests
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .models import Quiz, QuizQuestion


logger = logging.getLogger(__name__)
SHEET_ID = '1NH3jTuhG80COFqmnZds1V6uTiy-cJG3qfxRBYSEtWN4'
SHEET_SOURCE_PREFIX = f'google-sheet:{SHEET_ID}:'
SHEET_REFRESH_SECONDS = 300
PRACTICE_QUESTION_COUNT = 30
CHALLENGE_SOURCE_PREFIX = SHEET_SOURCE_PREFIX + 'challenge:'


def _header(value):
    return re.sub(r'[^a-z0-9]', '', str(value or '').lower())


def _parse_sheet(sheet):
    rows = sheet.iter_rows(values_only=True)
    headers = [_header(value) for value in next(rows, ())]

    def column(*names):
        return next((headers.index(name) for name in names if name in headers), None)

    indexes = {
        'question': column('questions', 'question'),
        'a': column('option1', 'optiona'),
        'b': column('option2', 'optionb'),
        'c': column('option3', 'optionc'),
        'd': column('option4', 'optiond'),
        'answer': column('correctanswer', 'answer'),
        'explanation': column('explanation', 'explaination'),
    }
    if any(indexes[key] is None for key in ('question', 'a', 'b', 'c', 'd', 'answer')):
        logger.warning('Skipping practice tab %s: missing question columns', sheet.title)
        return []

    questions = []
    invalid_answer_rows = []
    for row_number, row in enumerate(rows, start=2):
        def value(key):
            index = indexes[key]
            return str(row[index] if index is not None and index < len(row) and row[index] is not None else '').strip()

        prompt = value('question')
        options = [value(key) for key in ('a', 'b', 'c', 'd')]
        answer = value('answer')
        if not prompt or not all(options) or not answer:
            continue
        letter = answer.upper()
        if letter not in ('A', 'B', 'C', 'D'):
            letter = next((key for key, option in zip('ABCD', options) if option.casefold() == answer.casefold()), '')
        if not letter:
            invalid_answer_rows.append(row_number)
            continue
        questions.append({
            'question_number': len(questions) + 1,
            'question_text': prompt,
            'option_a': options[0], 'option_b': options[1],
            'option_c': options[2], 'option_d': options[3],
            'correct_answer': letter,
            'explanation': value('explanation'),
            'marks': 1,
        })
    if invalid_answer_rows:
        logger.warning(
            'Skipped %s practice questions in %s because the answer is not an option (first rows: %s)',
            len(invalid_answer_rows), sheet.title, invalid_answer_rows[:5],
        )
    return questions


def sync_sheet_practice_quizzes():
    """Refresh at most once per five minutes per app process; preserve data on fetch failure."""
    if cache.get('sheet-practice-refreshed') or not cache.add('sheet-practice-refreshing', True, 90):
        return
    try:
        url = f'https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx'
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        if len(response.content) > 8 * 1024 * 1024:
            raise ValueError('Practice workbook is too large')
        workbook = openpyxl.load_workbook(io.BytesIO(response.content), read_only=True, data_only=True)
        questions = []
        for sheet in workbook.worksheets:
            questions.extend(_parse_sheet(sheet))
        if len(questions) < PRACTICE_QUESTION_COUNT:
            raise ValueError('The practice workbook needs at least 30 valid questions')
        random.Random(SHEET_ID).shuffle(questions)
        seen = set()
        for offset in range(0, len(questions), PRACTICE_QUESTION_COUNT):
            number = offset // PRACTICE_QUESTION_COUNT + 1
            source_key = f'{CHALLENGE_SOURCE_PREFIX}{number}'
            seen.add(source_key)
            chunk = questions[offset:offset + PRACTICE_QUESTION_COUNT]
            if len(chunk) < PRACTICE_QUESTION_COUNT:
                chunk += questions[:PRACTICE_QUESTION_COUNT - len(chunk)]
            challenge_questions = [
                {**question, 'question_number': index}
                for index, question in enumerate(chunk, start=1)
            ]
            checksum = hashlib.sha256(json.dumps(challenge_questions, sort_keys=True).encode('utf-8')).hexdigest()
            with transaction.atomic():
                quiz = Quiz.objects.filter(external_source_key=source_key).first()
                if quiz is None:
                    quiz = Quiz.objects.create(
                        title=f'Challenge {number}', description='', quiz_scope='admin_global',
                        audience='both', is_published=True, publish_date=timezone.now(),
                        duration_minutes=30, passing_marks=35,
                        external_source_key=source_key,
                    )
                if quiz.external_source_hash == checksum and quiz.duration_minutes == 30 and quiz.is_published:
                    continue
                existing = {question.question_number: question for question in quiz.questions.all()}
                updates, creates = [], []
                for data in challenge_questions:
                    question = existing.pop(data['question_number'], None)
                    if question is None:
                        creates.append(QuizQuestion(quiz=quiz, **data))
                    else:
                        for field, value in data.items():
                            setattr(question, field, value)
                        updates.append(question)
                if updates:
                    QuizQuestion.objects.bulk_update(updates, [
                        'question_text', 'option_a', 'option_b', 'option_c', 'option_d',
                        'correct_answer', 'explanation', 'marks',
                    ], batch_size=200)
                if creates:
                    QuizQuestion.objects.bulk_create(creates, batch_size=500)
                if existing:
                    QuizQuestion.objects.filter(pk__in=[question.pk for question in existing.values()]).delete()
                quiz.title = f'Challenge {number}'
                quiz.total_questions = len(challenge_questions)
                quiz.total_marks = len(challenge_questions)
                quiz.duration_minutes = 30
                quiz.external_source_hash = checksum
                quiz.is_published = True
                quiz.save(update_fields=[
                    'title', 'total_questions', 'total_marks', 'external_source_hash',
                    'duration_minutes', 'is_published', 'updated_at',
                ])
        Quiz.objects.filter(external_source_key__startswith=SHEET_SOURCE_PREFIX).exclude(
            external_source_key__in=seen,
        ).update(is_published=False)
        cache.set('sheet-practice-refreshed', True, SHEET_REFRESH_SECONDS)
    except (requests.RequestException, ValueError, OSError, zipfile.BadZipFile, openpyxl.utils.exceptions.InvalidFileException):
        logger.exception('Could not refresh sheet practice questions; retaining last imported data')
    finally:
        cache.delete('sheet-practice-refreshing')
