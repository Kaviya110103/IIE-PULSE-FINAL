from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core import signing
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.test import APIClient

from .admin_practice import CHALLENGE_SOURCE_PREFIX, sync_admin_practice_challenges
from .models import PracticePushDelivery, PublicPushToken, PublicUser, Quiz, QuizQuestion
from .push import send_daily_practice_push


class AdminPracticeTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        for title in ('First file', 'Second file'):
            quiz = Quiz.objects.create(
                title=title, quiz_scope='admin_global', audience='both',
                is_published=True, publish_date=timezone.now(),
            )
            QuizQuestion.objects.bulk_create([
                QuizQuestion(
                    quiz=quiz, question_number=index, question_text=f'{title} question {index}',
                    option_a='Correct', option_b='Wrong', option_c='Other', option_d='None',
                    correct_answer='A', explanation=f'Reason {index}', marks=1,
                ) for index in range(1, 121)
            ])

    def test_daily_challenge_uses_next_ten_per_file(self):
        today = timezone.localdate()
        day_one = timezone.make_aware(datetime.combine(today, time(10, 0)))
        sync_admin_practice_challenges(now=day_one)
        first = Quiz.objects.get(external_source_key=f'{CHALLENGE_SOURCE_PREFIX}1')
        self.assertEqual(first.questions.count(), 60)
        self.assertEqual({int(q.question_text.split()[-1]) for q in first.questions.all()}, set(range(1, 31)))
        response = self.client.get('/api/quiz/practice/')
        self.assertEqual([item['title'] for item in response.json()['results']], ['Day 1 Challenge'])
        self.assertEqual(len(response.json()['results'][0]['questions']), 60)

        sync_admin_practice_challenges(now=day_one + timedelta(days=1))
        second = Quiz.objects.get(external_source_key=f'{CHALLENGE_SOURCE_PREFIX}2')
        self.assertEqual(second.questions.count(), 60)
        self.assertEqual({int(q.question_text.split()[-1]) for q in second.questions.all()}, set(range(31, 61)))
        self.assertEqual(first.questions.count(), 60)

    def test_public_user_can_submit_and_retake(self):
        sync_admin_practice_challenges()
        user = PublicUser.objects.create(
            name='Practice User', username='practice-user', password=make_password('secret'),
        )
        token = signing.dumps({
            'id': user.pk,
            'credential': salted_hmac('public-session', user.password).hexdigest(),
        }, salt='public-session')
        item = self.client.get('/api/quiz/practice/', {'public_session': token}).json()['results'][0]
        self.assertEqual(item['total_questions'], 60)
        self.assertEqual(item['questions'][0]['explanation'], 'Reason ' + item['questions'][0]['question_text'].split()[-1])
        payload = {
            'public_session': token, 'practice_token': item['practice_token'],
            'answers': {str(question['id']): 'A' for question in item['questions']},
        }
        for _ in range(2):
            response = self.client.post(f"/api/quiz/practice/{item['id']}/submit/", payload, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['score'], 60)

    def test_legacy_google_challenges_are_hidden(self):
        old = Quiz.objects.create(
            title='Old sheet challenge', quiz_scope='admin_global', audience='both',
            is_published=True, external_source_key='google-sheet:old:challenge:1',
        )
        listing = self.client.get('/api/quiz/practice/')
        self.assertEqual(listing.status_code, 200)
        self.assertFalse(Quiz.objects.get(pk=old.pk).is_published)
        self.assertNotIn(old.pk, [item['id'] for item in listing.json()['results']])

    def test_admin_csv_accepts_explanation_and_both_audiences(self):
        admin = User.objects.create_superuser(username='csv-admin', password='secret')
        self.client.force_authenticate(user=admin)
        content = b'Questions,Option A,Option B,Option C,Option D,Correct Answer,Explanation\nChoose A,Yes,No,Maybe,Never,A,Because A is right\n'
        response = self.client.post('/api/quiz/upload/', {
            'title': 'New question file', 'audience': 'students',
            'source_file': SimpleUploadedFile('questions.csv', content, content_type='text/csv'),
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        quiz = Quiz.objects.get(pk=response.data['quiz_id'])
        self.assertEqual(quiz.audience, 'both')
        self.assertEqual(quiz.questions.get().explanation, 'Because A is right')

    def test_first_login_publishes_before_ten_then_next_day_waits(self):
        today = timezone.localdate()
        early = timezone.make_aware(datetime.combine(today, time(8, 0)))
        first, created = sync_admin_practice_challenges(now=early)
        self.assertTrue(created)
        self.assertEqual(first.total_questions, 60)
        same, created = sync_admin_practice_challenges(now=early + timedelta(days=1))
        self.assertFalse(created)
        self.assertEqual(same.pk, first.pk)
        second, created = sync_admin_practice_challenges(now=early + timedelta(days=1, hours=2))
        self.assertTrue(created)
        self.assertEqual(second.title, 'Day 2 Challenge')

    @patch('connect.push._send_push_tokens', side_effect=lambda tokens, *_: tokens)
    def test_daily_push_is_once_per_challenge_and_device(self, _send):
        challenge, _ = sync_admin_practice_challenges()
        user = PublicUser.objects.create(name='Push Learner', username='push-learner')
        PublicPushToken.objects.create(public_user=user, token='ExponentPushToken[daily-test]', platform='android')
        self.assertEqual(send_daily_practice_push(challenge), 1)
        self.assertEqual(send_daily_practice_push(challenge), 0)
        self.assertEqual(PracticePushDelivery.objects.count(), 1)

    def test_three_files_contribute_twenty_questions_each(self):
        source = Quiz.objects.create(
            title='Third file', quiz_scope='admin_global', audience='both',
            is_published=True, publish_date=timezone.now(),
        )
        QuizQuestion.objects.bulk_create([
            QuizQuestion(
                quiz=source, question_number=index, question_text=f'Third question {index}',
                option_a='A', option_b='B', option_c='C', option_d='D', correct_answer='A',
            ) for index in range(1, 61)
        ])
        challenge, created = sync_admin_practice_challenges()
        self.assertTrue(created)
        counts = [challenge.questions.filter(question_text__startswith=prefix).count()
                  for prefix in ('First file', 'Second file', 'Third')]
        self.assertEqual(counts, [20, 20, 20])

    @patch('connect.push._send_push_tokens', side_effect=[[], ['ExponentPushToken[retry-test]']])
    def test_failed_push_is_retryable(self, _send):
        challenge, _ = sync_admin_practice_challenges()
        user = PublicUser.objects.create(name='Retry Learner', username='retry-learner')
        PublicPushToken.objects.create(public_user=user, token='ExponentPushToken[retry-test]')
        self.assertEqual(send_daily_practice_push(challenge), 0)
        self.assertEqual(send_daily_practice_push(challenge), 1)
        self.assertEqual(PracticePushDelivery.objects.count(), 1)
