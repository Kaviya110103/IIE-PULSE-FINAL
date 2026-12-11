from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from types import SimpleNamespace
from unittest.mock import patch

from .models import Quiz, QuizQuestion, SkillsetProgress
from .skillset_stream import result_page, stream_state


class SkillsetStreamTests(TestCase):
    def setUp(self):
        self.quiz = Quiz.objects.create(
            title='First CSV', quiz_scope='admin_global', audience='both',
            is_published=True, publish_date=timezone.now(),
        )
        for number in range(1, 4):
            QuizQuestion.objects.create(
                quiz=self.quiz, question_number=number,
                question_text=f'Question {number}', option_a='Yes',
                option_b='No', option_c='Maybe', option_d='Other',
                correct_answer='A', explanation='Because yes', marks=1,
            )

    def test_answer_feedback_and_idempotent_count(self):
        first = stream_state('student:123')
        self.assertNotIn('correct_answer', first['question'])
        answered = stream_state('student:123', 'answer', 'B')
        self.assertEqual(answered['wrong_count'], 1)
        self.assertEqual(answered['question']['correct_answer'], 'A')
        self.assertEqual(answered['question']['explanation'], 'Because yes')
        self.assertEqual(stream_state('student:123', 'answer', 'A')['wrong_count'], 1)
        following = stream_state('student:123', 'next')
        self.assertNotEqual(following['question']['id'], first['question']['id'])

    def test_unique_round_ends_with_results_and_one_wrong_only_retry(self):
        key = 'student:round'
        seen = set()
        for index in range(3):
            current = stream_state(key)
            question_id = current['question']['id']
            self.assertNotIn(question_id, seen)
            seen.add(question_id)
            answered = stream_state(key, 'answer', 'B' if index == 0 else 'A')
            if index < 2:
                self.assertFalse(answered['can_end'])
                stream_state(key, 'next')
        self.assertTrue(answered['can_end'])
        ended = stream_state(key, 'end')
        self.assertEqual(ended['phase'], 'completed')
        self.assertIsNone(ended['question'])
        self.assertEqual(ended['percentage'], 66.7)
        self.assertTrue(ended['has_retry'])
        self.assertEqual(len(result_page(key)['results']), 3)

        retry = stream_state(key, 'retry')
        self.assertEqual(retry['phase'], 'retry')
        self.assertEqual(retry['question']['id'], next(
            record.question_id for record in SkillsetProgress.objects.get(learner_key=key).answer_records.all()
            if record.primary_selected == 'B'
        ))
        retried = stream_state(key, 'answer', 'A')
        self.assertTrue(retried['can_finish_retry'])
        finished = stream_state(key, 'finish_retry')
        self.assertEqual(finished['final_percentage'], 100)
        self.assertFalse(finished['has_retry'])
        self.assertEqual(result_page(key)['results'][0]['explanation'], 'Because yes')
        with self.assertRaisesMessage(ValueError, 'complete'):
            stream_state(key, 'next')

    def test_cannot_end_before_answering_every_question(self):
        key = 'student:early'
        stream_state(key)
        with self.assertRaisesMessage(ValueError, 'Complete every question'):
            stream_state(key, 'end')

    def test_next_requires_answer_and_added_csv_joins_stream(self):
        first = stream_state('public:456')
        with self.assertRaisesMessage(ValueError, 'Answer this question'):
            stream_state('public:456', 'next')
        second_file = Quiz.objects.create(
            title='Second CSV', quiz_scope='admin_global', audience='both',
            is_published=True, publish_date=timezone.now(),
        )
        new_question = QuizQuestion.objects.create(
            quiz=second_file, question_number=1, question_text='New question',
            option_a='Yes', option_b='No', option_c='Maybe', option_d='Other',
            correct_answer='A', explanation='New reason', marks=1,
        )
        observed = {first['question']['id']}
        for _ in range(3):
            stream_state('public:456', 'answer', 'A')
            following = stream_state('public:456', 'next')
            observed.add(following['question']['id'])
        self.assertIn(new_question.id, observed)
        self.assertEqual(SkillsetProgress.objects.get(learner_key='public:456').correct_count, 3)

    def test_listing_exposes_one_entry_without_total(self):
        response = APIClient().get('/api/quiz/practice/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 1)
        self.assertNotIn('total_questions', response.data['results'][0])

    @patch('connect.api_views._practice_learner')
    def test_progress_is_read_only_and_persists_after_answer(self, learner):
        learner.return_value = (SimpleNamespace(pk=123), None, [])
        client = APIClient()
        first = client.get('/api/quiz/practice/progress/')
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.data['started'])
        self.assertFalse(SkillsetProgress.objects.filter(learner_key='student:123').exists())

        stream_state('student:123')
        stream_state('student:123', 'answer', 'A')
        resumed = client.get('/api/quiz/practice/progress/')
        self.assertTrue(resumed.data['started'])
        self.assertEqual(resumed.data['correct_count'], 1)
        self.assertEqual(resumed.data['wrong_count'], 0)
    def test_admin_csv_upload_is_available_without_publish_or_assignment(self):
        admin = User.objects.create_superuser('skillset-admin', 'admin@example.com', 'password')
        client = APIClient()
        client.force_authenticate(user=admin)
        source = SimpleUploadedFile(
            'questions.csv',
            b'Questions,Option A,Option B,Option C,Option D,Correct Answer,Explanation\n'
            b'Fresh question,Yes,No,Maybe,Other,A,Because yes\n',
            content_type='text/csv',
        )
        response = client.post('/api/quiz/upload/', {'title': 'Fresh bank', 'source_file': source}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        bank = Quiz.objects.get(pk=response.data['quiz_id'])
        self.assertTrue(bank.is_published)
        self.assertIsNone(bank.scheduled_publish_at)
        self.assertEqual(bank.audience, 'both')
        self.assertEqual(bank.quiz_scope, 'admin_global')
        self.assertEqual(bank.questions.count(), 1)
        delete_response = client.delete(f'/api/quiz/{bank.pk}/delete/')
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(Quiz.objects.filter(pk=bank.pk).exists())
