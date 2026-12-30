import json
import io
import tempfile
import unittest
from uuid import uuid4
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from unittest.mock import Mock

from django.contrib.auth.models import User
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache, caches
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .daily_activity import parse_questions


class CourseOfferTests(TestCase):
    def setUp(self):
        from .models import Employee
        self.client = APIClient()
        self.counselor = User.objects.create_user('offer-counselor', password='secret')
        self.other = User.objects.create_user('other-counselor', password='secret')
        for index, user in enumerate((self.counselor, self.other), start=1):
            Employee.objects.create(
                user=user, staff_id=f'OFFER{index}', email=f'offer{index}@example.com',
                first_name='Course', last_name='Counselor', mobile_no=9000000100 + index,
                date_of_birth=date(1990, 1, 1), designation='counselor', branch='100ft',
                gender='Female', address='Coimbatore',
            )

    def test_public_read_and_counselor_owned_management(self):
        from .models import CourseOffer
        url = '/api/course-offers/'
        payload = {'course_name': 'Data Analytics', 'description': 'Build practical analytics skills with IIE.'}
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 401)
        self.client.force_authenticate(user=self.counselor)
        created = self.client.post(url, payload, format='json')
        self.assertEqual(created.status_code, 201)
        offer_id = created.data['id']
        self.assertEqual(CourseOffer.objects.get(pk=offer_id).created_by, self.counselor)
        self.assertEqual(len(self.client.get(f'{url}?mine=1').data), 1)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url).data[0]['course_name'], payload['course_name'])
        self.client.force_authenticate(user=self.other)
        self.assertEqual(self.client.patch(f'{url}{offer_id}/', {'course_name': 'Changed'}, format='json').status_code, 403)
        self.assertEqual(self.client.delete(f'{url}{offer_id}/').status_code, 403)
        self.client.force_authenticate(user=self.counselor)
        self.assertEqual(self.client.patch(f'{url}{offer_id}/', {'course_name': 'Advanced Analytics'}, format='json').status_code, 200)
        self.assertEqual(self.client.delete(f'{url}{offer_id}/').status_code, 204)
        self.assertFalse(CourseOffer.objects.filter(pk=offer_id).exists())

    def test_offer_copy_must_fit_poster(self):
        self.client.force_authenticate(user=self.counselor)
        self.assertEqual(self.client.post('/api/course-offers/', {
            'course_name': 'A' * 61, 'description': 'Short description for poster.'
        }, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/course-offers/', {
            'course_name': 'Python', 'description': 'Too short'
        }, format='json').status_code, 400)

    def test_student_interest_is_saved_once_and_visible_to_counselor(self):
        from .models import CourseOffer, CourseOfferInterest, Students
        offer = CourseOffer.objects.create(course_name='AWS', description='Learn cloud skills with IIE.', created_by=self.counselor)
        user = User.objects.create_user('offer-student', password='secret')
        student = Students.objects.create(
            user=user, student_id='OFFER-STU1', email='offerstudent@example.com',
            first_name='Student', last_name='One', mobile_no='9000000001',
            date_of_birth=date(2000, 1, 1), city='Coimbatore', state='Tamil Nadu',
            qualification='Graduate', course='AWS', gender='Female', branch='100ft',
        )
        url = f'/api/course-offers/{offer.id}/interest/'
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 403)
        self.client.force_authenticate(user=user)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 201)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 200)
        self.assertEqual(CourseOfferInterest.objects.filter(offer=offer, student=student).count(), 1)
        self.assertEqual(self.client.get('/api/course-offers/interests/').data['offer_ids'], [offer.id])
        self.client.force_authenticate(user=self.counselor)
        leads = self.client.get('/api/counselor/interested-students/').data['results']
        self.assertEqual(leads[0]['area_of_interest'], 'AWS')
        self.assertEqual(leads[0]['source'], 'course_offer')
        self.assertEqual(self.client.delete(f'/api/course-offers/{offer.id}/').status_code, 204)
        self.assertFalse(CourseOffer.objects.filter(pk=offer.id).exists())
        self.assertFalse(CourseOfferInterest.objects.filter(offer_id=offer.id).exists())

    def test_offer_interest_is_individual_to_each_student(self):
        from .models import CourseOffer, CourseOfferInterest, Students
        offer = CourseOffer.objects.create(course_name='AWS', description='Learn cloud skills with IIE.', created_by=self.counselor)
        learners = []
        for number in (1, 2):
            user = User.objects.create_user(f'offer-learner-{number}', password='secret')
            Students.objects.create(
                user=user, student_id=f'OFFER-LEARNER-{number}', email=f'learner{number}@example.com',
                first_name=f'Learner{number}', last_name='Test', mobile_no=f'900000000{number}',
                date_of_birth=date(2000, 1, 1), city='Coimbatore', state='Tamil Nadu',
                qualification='Graduate', course='AWS', gender='Female', branch='100ft',
            )
            learners.append(user)

        self.client.force_authenticate(user=learners[0])
        self.assertEqual(self.client.post(f'/api/course-offers/{offer.id}/interest/', {}, format='json').status_code, 201)
        first = self.client.get('/api/course-offers/interests/')
        self.assertEqual(first.data['offer_ids'], [offer.id])
        self.assertEqual(first['Cache-Control'], 'private, no-store')

        self.client.force_authenticate(user=learners[1])
        second = self.client.get('/api/course-offers/interests/')
        self.assertEqual(second.data['offer_ids'], [])
        self.assertEqual(second['Cache-Control'], 'private, no-store')

        self.client.force_authenticate(user=self.counselor)
        leads = self.client.get('/api/counselor/interested-students/').data['results']
        offer_leads = [lead for lead in leads if lead['source'] == 'course_offer']
        self.assertEqual(len(offer_leads), 1)
        self.assertEqual(offer_leads[0]['name'], 'Learner1 Test')
        self.assertEqual(CourseOfferInterest.objects.filter(offer=offer).count(), 1)


class InterestedStudentCallbackTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        from django.core import signing
        from django.utils.crypto import salted_hmac
        from .models import Employee, PublicUser

        self.public_user = PublicUser.objects.create(
            name='Interested Candidate', username='interested-candidate',
            password=make_password('secret'), mobile='9000000001',
            email='interested@example.com', branch='100ft',
        )
        self.session = signing.dumps({
            'id': self.public_user.pk,
            'credential': salted_hmac('public-session', self.public_user.password).hexdigest(),
        }, salt='public-session')
        self.counselor_user = User.objects.create_user('callback-counselor', password='secret')
        Employee.objects.create(
            user=self.counselor_user, staff_id='CALL001', email='callback-counselor@example.com',
            first_name='Branch', last_name='Counselor', mobile_no=9000000002,
            date_of_birth=date(1990, 1, 1), designation='counselor', branch='100ft',
            gender='Female', address='Coimbatore',
        )

    def test_callback_requires_signed_public_session_and_is_idempotent(self):
        url = '/api/public-users/request-callback/'
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 403)
        self.assertEqual(self.client.post(url, {'public_session': 'invalid'}, format='json').status_code, 403)
        first = self.client.post(url, {'public_session': self.session}, format='json')
        self.assertEqual(first.status_code, 200)
        self.public_user.refresh_from_db()
        requested_at = self.public_user.callback_requested_at
        self.assertIsNotNone(requested_at)
        self.assertEqual(self.client.post(url, {'public_session': self.session}, format='json').status_code, 200)
        self.public_user.refresh_from_db()
        self.assertEqual(self.public_user.callback_requested_at, requested_at)

    def test_counselor_sees_only_their_branch_requests(self):
        from .models import PublicUser
        self.client.post('/api/public-users/request-callback/', {'public_session': self.session}, format='json')
        PublicUser.objects.create(
            name='Other Branch', username='other-candidate', password=make_password('secret'),
            branch='hopes', callback_requested_at=timezone.now(),
        )
        self.assertEqual(self.client.get('/api/counselor/interested-students/').status_code, 401)
        self.client.force_authenticate(user=self.counselor_user)
        response = self.client.get('/api/counselor/interested-students/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['name'] for item in response.data['results']], ['Interested Candidate'])

    def test_public_interest_uses_signed_session_and_is_idempotent(self):
        from .models import CourseOffer, CourseOfferInterest
        offer = CourseOffer.objects.create(course_name='AWS', description='Learn cloud skills with IIE.', created_by=self.counselor_user)
        url = f'/api/course-offers/{offer.id}/interest/'
        self.assertEqual(self.client.post(url, {'public_session': 'invalid'}, format='json').status_code, 403)
        self.assertEqual(self.client.post(url, {'public_session': self.session}, format='json').status_code, 201)
        self.assertEqual(self.client.post(url, {'public_session': self.session}, format='json').status_code, 200)
        self.assertEqual(CourseOfferInterest.objects.filter(offer=offer, public_user=self.public_user).count(), 1)
        self.assertEqual(self.client.get('/api/course-offers/interests/', {'public_session': self.session}).data['offer_ids'], [offer.id])
        self.client.force_authenticate(user=self.counselor_user)
        leads = self.client.get('/api/counselor/interested-students/').data['results']
        self.assertEqual(leads[0]['area_of_interest'], 'AWS')


@unittest.skip('Google Sheet practice source replaced by admin CSV uploads')
class SheetPracticeIntegrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache.delete('sheet-practice-refreshed')
        cache.delete('sheet-practice-refreshing')

    @staticmethod
    def workbook_bytes(tab_counts):
        import openpyxl

        workbook = openpyxl.Workbook()
        workbook.remove(workbook.active)
        for title, count in tab_counts.items():
            sheet = workbook.create_sheet(title)
            sheet.append(['Leveel', 'Questions', 'Option 1', 'Option 2', 'Option 3', 'Option 4', 'Correct Answer', 'Explaination'])
            for number in range(count):
                sheet.append(['', f'{title} question {number}', 'Right', 'Wrong 1', 'Wrong 2', 'Wrong 3', 'Right', 'Reason'])
        data = io.BytesIO()
        workbook.save(data)
        return data.getvalue()

    @patch('connect.sheet_practice.requests.get')
    def test_two_tabs_create_one_challenge_and_allow_retakes(self, get):
        from .models import PublicPracticeResult, PublicUser, Quiz
        from .sheet_practice import CHALLENGE_SOURCE_PREFIX

        get.return_value = Mock(content=self.workbook_bytes({'Aptitude': 32, 'Grammar': 33}))
        public_user = PublicUser.objects.create(name='Sheet Learner', username='sheet-learner', password=make_password('secret'))
        login = self.client.post('/api/public-users/login/', {'username': public_user.username, 'password': 'secret'}, format='json')
        self.assertEqual(login.status_code, 200)
        session = login.json()['data']['public_session']
        Quiz.objects.create(
            title='Challenge 2', quiz_scope='admin_global', audience='both',
            is_published=True, external_source_key=f'{CHALLENGE_SOURCE_PREFIX}2',
        )
        first = self.client.get('/api/quiz/practice/', {'public_session': session})
        self.assertEqual(first.status_code, 200)
        items = first.json()['results']
        self.assertEqual([item['title'] for item in items], ['Challenge 1'])
        self.assertEqual([item['total_questions'] for item in items], [30])
        self.assertEqual(items[0]['status'], 'available')
        self.assertEqual(len(items[0]['questions']), 30)
        self.assertEqual(sum('Aptitude question' in q['question_text'] for q in items[0]['questions']), 15)
        self.assertEqual(sum('Grammar question' in q['question_text'] for q in items[0]['questions']), 15)
        self.assertEqual(Quiz.objects.filter(external_source_key__contains=':challenge:', is_published=True).count(), 1)
        self.assertFalse(Quiz.objects.get(external_source_key=f'{CHALLENGE_SOURCE_PREFIX}2').is_published)

        admin = User.objects.create_superuser(username='sheet-admin', password='secret')
        self.client.force_authenticate(user=admin)
        management = self.client.get('/api/quiz/')
        self.assertEqual(management.status_code, 200)
        self.assertNotIn('Challenge 1', {item['title'] for item in management.json()['results']})
        self.client.force_authenticate(user=None)

        item = items[0]
        payload = {
            'practice_token': item['practice_token'], 'public_session': session,
            'answers': {str(question['id']): 'A' for question in item['questions']},
        }
        response = self.client.post(f"/api/quiz/practice/{item['id']}/submit/", payload, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json()['score'], 30)
        self.assertEqual(response.json()['total_questions'], 30)
        self.assertEqual(len(response.json()['explanations']), 30)
        self.assertEqual(PublicPracticeResult.objects.count(), 1)

        progress = self.client.get('/api/quiz/practice/', {'public_session': session}).json()['results']
        self.assertTrue(progress[0]['completed'])
        self.assertEqual(len(progress), 1)
        self.assertEqual(self.client.post(f"/api/quiz/practice/{item['id']}/submit/", payload, format='json').status_code, 200)
        self.assertEqual(PublicPracticeResult.objects.count(), 2)

        missing_token = self.client.post(f"/api/quiz/practice/{item['id']}/submit/", {
            'answers': {str(question['id']): 'A' for question in item['questions']},
            'public_session': session,
        }, format='json')
        self.assertEqual(missing_token.status_code, 400)

        get.return_value = Mock(content=self.workbook_bytes({'Aptitude': 32, 'Grammar': 33, 'Behaviour': 5}))
        cache.delete('sheet-practice-refreshed')
        updated = self.client.get('/api/quiz/practice/', {'public_session': session})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual([item['total_questions'] for item in updated.json()['results']], [30])

    @patch('connect.sheet_practice.requests.get')
    def test_enrolled_student_progress_is_not_shared_with_other_students(self, get):
        from .models import Students

        get.return_value = Mock(content=self.workbook_bytes({'Aptitude': 31, 'Grammar': 31}))
        first_user = User.objects.create_user(username='first-practice-student', password='secret')
        second_user = User.objects.create_user(username='second-practice-student', password='secret')
        for index, user in enumerate((first_user, second_user), start=1):
            Students.objects.create(
                user=user, student_id=f'PRACTICE-{index}', email=f'practice{index}@example.com',
                first_name='Practice', mobile_no=f'900000000{index}', date_of_birth=date(2000, 1, 1),
                city='Coimbatore', state='Tamil Nadu', qualification='Graduate',
                course='Python', gender='Female', branch='100ft',
            )
        self.client.force_authenticate(user=first_user)
        items = self.client.get('/api/quiz/practice/').json()['results']
        self.assertFalse(items[0]['completed'])
        first = items[0]
        response = self.client.post(f"/api/quiz/practice/{first['id']}/submit/", {
            'practice_token': first['practice_token'], 'answers': {},
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(self.client.get('/api/quiz/practice/').json()['results'][0]['completed'])
        self.client.force_authenticate(user=second_user)
        self.assertFalse(self.client.get('/api/quiz/practice/').json()['results'][0]['completed'])


class PublicSkillsetLimitTests(TestCase):
    def setUp(self):
        from .models import Quiz, QuizQuestion

        quiz = Quiz.objects.create(title='Open practice', quiz_scope='admin_global', is_published=True)
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, question_number=i, question_text=f'Question {i}',
                         option_a='Yes', option_b='No', correct_answer='A')
            for i in range(1, 33)
        ])

    def _add_second_level(self):
        from .models import Quiz, QuizQuestion
        quiz = Quiz.objects.get(title='Open practice')
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, question_number=i, question_text=f'Question {i}',
                         option_a='Yes', option_b='No', correct_answer='A')
            for i in range(33, 61)
        ])

    def _submit_level(self, key, correct, level=1):
        from .skillset_stream import stream_state
        state = stream_state(key, day=level)
        for number in range(30):
            state = stream_state(key, 'answer', 'A' if number < correct else 'B', day=level)
            if number < 29:
                state = stream_state(key, 'next', day=level)
        self.assertTrue(state['can_end'])
        return stream_state(key, 'end', day=level)

    def test_level_star_boundaries(self):
        from .skillset_stream import score_stars
        self.assertEqual([score_stars(value) for value in (0, 14, 15, 21, 22, 29, 30)],
                         [0, 0, 1, 1, 2, 2, 3])

    def test_public_zero_star_retake_then_two_stars_recharges(self):
        from .skillset_stream import day_status, stream_state
        from .models import SkillsetProgress
        self._add_second_level()
        key = 'public:zero-star'
        first = self._submit_level(key, 14)
        self.assertEqual(first['stars'], 0)
        self.assertTrue(first['can_retake'])
        self.assertEqual(day_status(key, 2)['status'], 'locked')
        with self.assertRaises(ValueError):
            stream_state(key, day=2)
        stream_state(key, 'retake', day=1)
        second = self._submit_level(key, 22)
        self.assertEqual(second['stars'], 2)
        self.assertFalse(second['can_retake'])
        self.assertEqual(day_status(key, 2)['status'], 'locked')
        expiry = SkillsetProgress.objects.get(learner_key=f'{key}:day:1:attempt:2').recharge_expires_at
        self.assertIsNotNone(expiry)
        with patch('connect.skillset_stream.timezone.now', return_value=expiry + timedelta(seconds=1)):
            self.assertEqual(day_status(key, 2)['status'], 'available')
        self.assertEqual(SkillsetProgress.objects.get(learner_key=f'{key}:day:1').stars, 0)
        self.assertEqual(SkillsetProgress.objects.get(learner_key=f'{key}:day:1:attempt:2').stars, 2)

    def test_public_three_stars_recharges(self):
        from .skillset_stream import day_status
        from .models import SkillsetProgress
        self._add_second_level()
        key = 'public:perfect-level'
        result = self._submit_level(key, 30)
        self.assertEqual(result['stars'], 3)
        self.assertFalse(result['can_retake'])
        self.assertEqual(day_status(key, 2)['status'], 'locked')
        expiry = SkillsetProgress.objects.get(learner_key=f'{key}:day:1').recharge_expires_at
        self.assertIsNotNone(expiry)
        with patch('connect.skillset_stream.timezone.now', return_value=expiry + timedelta(seconds=1)):
            self.assertEqual(day_status(key, 2)['status'], 'available')

    def test_public_each_level_recharges_even_after_three_stars(self):
        from .models import Quiz, QuizQuestion, SkillsetProgress
        from .skillset_stream import day_status, stream_state
        self._add_second_level()
        quiz = Quiz.objects.get(title='Open practice')
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, question_number=i, question_text=f'Question {i}',
                         option_a='Yes', option_b='No', correct_answer='A')
            for i in range(61, 91)
        ])
        key = 'public:three-levels'
        self._submit_level(key, 30)
        first_expiry = SkillsetProgress.objects.get(learner_key=f'{key}:day:1').recharge_expires_at
        with patch('connect.skillset_stream.timezone.now', return_value=first_expiry + timedelta(seconds=1)):
            self._submit_level(key, 22, level=2)
        second_expiry = SkillsetProgress.objects.get(learner_key=f'{key}:day:2').recharge_expires_at
        self.assertEqual(second_expiry, first_expiry + timedelta(hours=12, seconds=1))
        self.assertEqual(day_status(key, 3, now=second_expiry - timedelta(seconds=1))['status'], 'locked')
        with self.assertRaises(ValueError):
            stream_state(key, day=3)
        self.assertEqual(day_status(key, 3, now=second_expiry)['status'], 'available')

    @patch('connect.push.send_public_push')
    def test_level_unlock_notification_sent_only_once(self, send_push):
        from .models import PublicUser, SkillsetProgress
        from .push import send_due_public_practice_unlocks
        public = PublicUser.objects.create(name='Level Learner', username='level-learner', password=make_password('secret'))
        completed = timezone.now() - timedelta(hours=12, minutes=1)
        progress = SkillsetProgress.objects.create(
            learner_key=f'public:{public.pk}:day:1', phase='completed', stars=3,
            completed_at=completed, recharge_expires_at=completed + timedelta(hours=12),
        )
        send_push.return_value = ['ExponentPushToken[practice-device]']
        self.assertEqual(send_due_public_practice_unlocks(), 1)
        self.assertEqual(send_due_public_practice_unlocks(), 0)
        progress.refresh_from_db()
        self.assertIsNotNone(progress.public_unlock_notified_at)
        self.assertEqual(send_push.call_args.args[1], 'Level 2 unlocked')

    def test_student_zero_star_unlocks_and_can_retake_without_recharge(self):
        from .skillset_stream import day_status, stream_state
        self._add_second_level()
        key = 'student:unlimited'
        first = self._submit_level(key, 0)
        self.assertEqual(first['stars'], 0)
        self.assertTrue(first['can_retake'])
        self.assertEqual(day_status(key, 2)['status'], 'available')
        self.assertIsNotNone(stream_state(key, day=2)['question'])
        self.assertIsNotNone(stream_state(key, 'retake', day=1)['question'])
        self.assertEqual(self._submit_level(key, 21)['stars'], 1)
        self.assertEqual(day_status(key, 2)['status'], 'available')
        self.assertIsNotNone(stream_state(key, 'retake', day=1)['question'])

    def test_enrolled_account_keeps_full_energy_with_linked_public_progress(self):
        from .skillset_stream import day_status, stream_state
        from .models import SkillsetProgress
        self._add_second_level()
        key = 'public:promoted-student'
        SkillsetProgress.objects.create(
            learner_key=f'{key}:day:1', phase='completed', stars=1,
            completed_at=timezone.now(), recharge_expires_at=timezone.now() + timedelta(hours=12),
        )
        self.assertEqual(day_status(key, 2)['status'], 'locked')
        self.assertEqual(day_status(key, 2, enrolled=True)['status'], 'available')
        self.assertIsNotNone(stream_state(key, day=2, enrolled=True)['question'])
        self.assertIsNotNone(stream_state(key, 'retake', day=1, enrolled=True)['question'])

    def test_mobile_days_unlock_only_after_completion_and_twelve_hours(self):
        from .skillset_stream import day_list, stream_state
        from .models import SkillsetProgress, Quiz, QuizQuestion

        quiz = Quiz.objects.get(title='Open practice')
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, question_number=i, question_text=f'Question {i}',
                         option_a='Yes', option_b='No', correct_answer='A')
            for i in range(33, 61)
        ])

        key = 'public:mobile-day-test'
        self.assertEqual([item['id'] for item in day_list(key)], [1, 2])
        self.assertEqual(day_list(key)[1]['status'], 'locked')
        with self.assertRaises(ValueError):
            stream_state(key, day=2)

        state = stream_state(key, day=1)
        first_day_ids = set()
        for number in range(30):
            first_day_ids.add(state['question']['id'])
            state = stream_state(key, 'answer', 'A' if number < 15 else 'B', day=1)
            if number < 29:
                state = stream_state(key, 'next', day=1)
        self.assertTrue(state['can_end'])
        submitted = stream_state(key, 'end', day=1)
        self.assertEqual(submitted['stars'], 1)
        completed_at = SkillsetProgress.objects.get(learner_key=f'{key}:day:1').completed_at
        expiry = SkillsetProgress.objects.get(learner_key=f'{key}:day:1').recharge_expires_at
        self.assertEqual(expiry, completed_at + timedelta(hours=12))
        self.assertEqual(stream_state(key, 'end', day=1)['stars'], 1)
        self.assertEqual(SkillsetProgress.objects.get(learner_key=f'{key}:day:1').recharge_expires_at, expiry)
        self.assertEqual(day_list(key)[1]['status'], 'locked')
        with patch('connect.skillset_stream.timezone.now', return_value=completed_at + timedelta(hours=12, seconds=1)):
            self.assertEqual(day_list(key)[1]['status'], 'available')
            next_day = stream_state(key, day=2)
        self.assertNotIn(next_day['question']['id'], first_day_ids)

    def test_mobile_day_list_shows_ten_days_at_a_time(self):
        from .models import Quiz, QuizQuestion, SkillsetProgress
        from .skillset_stream import day_list

        quiz = Quiz.objects.filter(quiz_scope='admin_global').first()
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, question_number=number, question_text=f'Extra {number}',
                         option_a='Yes', option_b='No', correct_answer='A')
            for number in range(33, 361)
        ])
        key = 'student:mobile-day-list'
        self.assertEqual([item['id'] for item in day_list(key)], list(range(1, 11)))
        for day in range(1, 11):
            SkillsetProgress.objects.create(
                learner_key=f'{key}:day:{day}', phase='completed', completed_at=timezone.now(),
            )
        self.assertEqual([item['id'] for item in day_list(key)], [11, 12])
        self.assertEqual([item['id'] for item in day_list(key, group=1)], list(range(1, 11)))
        self.assertEqual(day_list(key)[0]['status'], 'available')

    def test_public_limit_unlocks_after_twelve_hours(self):
        from .skillset_stream import stream_state

        key = 'public:123'
        state = stream_state(key)
        for number in range(30):
            self.assertIsNotNone(state['question'])
            if number == 29:
                self.assertFalse(state['locked'])
                self.assertEqual(state['questions_remaining'], 1)
                thirtieth_question_id = state['question']['id']
            state = stream_state(key, 'answer', 'A')
            if number < 29:
                state = stream_state(key, 'next')
        self.assertTrue(state['locked'])
        self.assertEqual(state['questions_remaining'], 0)
        self.assertEqual(state['question']['id'], thirtieth_question_id)
        with self.assertRaises(ValueError):
            stream_state(key, 'next')
        from .models import SkillsetProgress
        progress = SkillsetProgress.objects.get(learner_key=key)
        started = progress.public_window_started_at
        self.assertEqual(progress.public_window_answer_count, 30)
        with patch('connect.skillset_stream.timezone.now', return_value=started + timedelta(hours=12, seconds=1)):
            state = stream_state(key, 'next')
            self.assertFalse(state['locked'])
            self.assertEqual(state['questions_remaining'], 30)
            self.assertIsNotNone(state['question'])
            self.assertNotEqual(state['question']['id'], thirtieth_question_id)
            state = stream_state(key, 'answer', 'A')
            self.assertEqual(state['questions_remaining'], 29)

    def test_public_lock_wait_starts_after_thirtieth_answer(self):
        from .models import SkillsetProgress
        from .skillset_stream import stream_state

        key = 'public:456'
        first_answer_at = timezone.now()
        with patch('connect.skillset_stream.timezone.now', return_value=first_answer_at):
            state = stream_state(key)
            for _ in range(29):
                state = stream_state(key, 'answer', 'A')
                self.assertFalse(state['locked'])
                state = stream_state(key, 'next')

        thirtieth_answer_at = first_answer_at + timedelta(hours=2)
        with patch('connect.skillset_stream.timezone.now', return_value=thirtieth_answer_at):
            self.assertEqual(state['questions_remaining'], 1)
            state = stream_state(key, 'answer', 'A')
        self.assertTrue(state['locked'])
        self.assertEqual(state['unlock_at'], (thirtieth_answer_at + timedelta(hours=12)).isoformat())
        self.assertEqual(SkillsetProgress.objects.get(learner_key=key).public_window_answer_count, 30)

    def test_public_progress_reviews_only_answered_questions(self):
        from django.core import signing
        from django.utils.crypto import salted_hmac
        from .models import PublicUser
        from .skillset_stream import stream_state

        public = PublicUser.objects.create(
            name='Review Learner', username='review-learner',
            password=make_password('secret'),
        )
        session = signing.dumps({
            'id': public.pk,
            'credential': salted_hmac('public-session', public.password).hexdigest(),
        }, salt='public-session')
        state = stream_state(f'public:{public.pk}')
        answered_text = state['question']['question_text']
        stream_state(f'public:{public.pk}', 'answer', 'B')
        response = self.client.get('/api/quiz/practice/progress/', {'public_session': session})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['answered_count'], 1)
        self.assertEqual(response.data['wrong_count'], 1)
        self.assertEqual(response.data['accuracy'], 0)
        self.assertEqual(len(response.data['recent_answers']), 1)
        self.assertEqual(response.data['recent_answers'][0]['question_text'], answered_text)
        self.assertEqual(response.data['recent_answers'][0]['selected_text'], 'No')
        self.assertEqual(response.data['recent_answers'][0]['correct_text'], 'Yes')
        self.assertEqual(response.data['recent_attempt']['answered_count'], 1)
        self.assertIsNotNone(response.data['recent_attempt']['date'])
        self.assertEqual(response.data['overall_progress_percentage'], 3.1)
        self.assertNotIn('published_count', response.data)

    def test_public_progress_keeps_cumulative_count_across_windows(self):
        from django.core import signing
        from django.utils.crypto import salted_hmac
        from .models import PublicUser, Quiz, QuizQuestion, SkillsetProgress

        quiz = Quiz.objects.get(title='Open practice')
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, question_number=i, question_text=f'Question {i}',
                         option_a='Yes', option_b='No', correct_answer='A')
            for i in range(33, 1201)
        ])

        public = PublicUser.objects.create(
            name='Returning Learner', username='returning-learner',
            password=make_password('secret'),
        )
        SkillsetProgress.objects.create(
            learner_key=f'public:{public.pk}', correct_count=42, wrong_count=18,
            public_window_started_at=timezone.now(), public_window_answer_count=30,
        )
        session = signing.dumps({
            'id': public.pk,
            'credential': salted_hmac('public-session', public.password).hexdigest(),
        }, salt='public-session')
        response = self.client.get('/api/quiz/practice/progress/', {'public_session': session})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['answered_count'], 60)
        self.assertEqual(response.data['correct_count'], 42)
        self.assertEqual(response.data['wrong_count'], 18)
        self.assertEqual(response.data['accuracy'], 70)
        self.assertEqual(response.data['overall_progress_percentage'], 5.0)
        self.assertEqual(response.data['recent_attempt']['answered_count'], 30)

    def test_enrolled_student_has_no_question_limit(self):
        from .skillset_stream import stream_state

        key = 'student:456'
        state = stream_state(key)
        for _ in range(31):
            state = stream_state(key, 'answer', 'A')
            self.assertFalse(state['locked'])
            self.assertIsNone(state['questions_remaining'])
            state = stream_state(key, 'next')
        self.assertIsNotNone(state['question'])

    @patch('connect.push.send_public_push')
    def test_unlock_push_is_once_per_public_window(self, send_push):
        from .models import PublicUser, SkillsetProgress
        from .push import send_due_public_practice_unlocks

        public = PublicUser.objects.create(name='Practice Learner', username='practice-learner', password=make_password('secret'))
        started = timezone.now() - timedelta(hours=12, minutes=1)
        progress = SkillsetProgress.objects.create(
            learner_key=f'public:{public.pk}', public_window_started_at=started,
            public_window_answer_count=30,
        )
        send_push.return_value = []
        self.assertEqual(send_due_public_practice_unlocks(), 0)
        progress.refresh_from_db()
        self.assertIsNone(progress.public_unlock_notified_at)
        send_push.return_value = ['ExponentPushToken[practice-device]']
        self.assertEqual(send_due_public_practice_unlocks(), 1)
        self.assertEqual(send_due_public_practice_unlocks(), 0)
        self.assertEqual(send_push.call_count, 2)
        self.assertEqual(send_push.call_args.args[0], [public.pk])
        self.assertEqual(send_push.call_args.args[1], 'Skillset practice unlocked')
        self.assertEqual(send_push.call_args.args[3:], ('/welcome', {'module': 'practice'}))

    @patch('connect.push.send_public_push')
    def test_unlock_push_waits_twelve_hours(self, send_push):
        from .models import PublicUser, SkillsetProgress
        from .push import send_due_public_practice_unlocks

        public = PublicUser.objects.create(name='Waiting Learner', username='waiting-learner', password=make_password('secret'))
        started = timezone.now() - timedelta(hours=11, minutes=59)
        SkillsetProgress.objects.create(
            learner_key=f'public:{public.pk}', public_window_started_at=started,
            public_window_answer_count=30,
        )
        self.assertEqual(send_due_public_practice_unlocks(now=started + timedelta(hours=11, minutes=59)), 0)
        send_push.assert_not_called()


class SharedContentPushTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=User.objects.create_superuser(
            username='content-admin', password='secret', email='admin@example.com',
        ))

    @patch('connect.api_views.queue_all_public_push')
    @patch('connect.api_views._push_enrolled_students')
    def test_uploads_notify_both_audiences(self, enrolled_push, public_push):
        from PIL import Image

        image = io.BytesIO()
        Image.new('RGB', (2, 2), 'white').save(image, format='PNG')
        cases = [
            ('/api/gallery/', {'title': 'Open day', 'image': ('photo.png', image.getvalue(), 'image/png')}, 'gallery', 'New gallery photo'),
            ('/api/vlogs/', {'title': 'Campus tour', 'video': ('tour.mp4', b'video', 'video/mp4')}, 'gallery', 'New gallery video'),
            ('/api/awards/', {'title': 'Student award', 'image': ('award.png', image.getvalue(), 'image/png')}, 'awards', 'New award'),
            ('/api/calendar-events/', {'event_name': 'Open house', 'event_date': '2026-12-20',
                                       'event_time': '10:00:00', 'message': 'Meet the trainers.'}, 'calendar', 'Upcoming New Event'),
        ]
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            for url, values, module, title in cases:
                with self.subTest(url=url):
                    enrolled_push.reset_mock()
                    public_push.reset_mock()
                    payload = {key: SimpleUploadedFile(*value) if isinstance(value, tuple) else value
                               for key, value in values.items()}
                    response = self.client.post(url, payload, format='json' if module == 'calendar' else 'multipart')
                    self.assertEqual(response.status_code, 201, response.data)
                    self.assertEqual(enrolled_push.call_count, 1)
                    self.assertEqual(public_push.call_count, 1)
                    self.assertEqual(enrolled_push.call_args.args[0], title)
                    self.assertEqual(enrolled_push.call_args.args[:1], public_push.call_args.args[:1])
                    if module == 'gallery':
                        self.assertNotIn(values.get('title', ''), enrolled_push.call_args.args[1])
                        self.assertEqual(response.data['title'], 'Gallery photo' if url == '/api/gallery/' else 'Gallery video')
                    self.assertEqual(enrolled_push.call_args.args[2], '/welcome')
                    self.assertEqual(public_push.call_args.args[2], '/welcome')
                    expected = {'module': module, 'itemId': response.data['id']}
                    if url == '/api/gallery/':
                        expected['mediaType'] = 'photo'
                    elif url == '/api/vlogs/':
                        expected['mediaType'] = 'video'
                    self.assertEqual(enrolled_push.call_args.args[3], expected)
                    self.assertEqual(public_push.call_args.args[3], expected)

    def test_existing_gallery_file_titles_are_not_exposed(self):
        from .models import GalleryItem, VlogItem
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            GalleryItem.objects.create(title='old_photo_filename', folder_name='Graduation Day', image='gallery/old_photo_filename.png')
            VlogItem.objects.create(title='old_video_filename', folder_name='Graduation Day', video='vlogs/old_video_filename.mp4')
            self.assertEqual(self.client.get('/api/gallery/').data['results'][0]['title'], 'Graduation Day')
            self.assertEqual(self.client.get('/api/vlogs/').data['results'][0]['title'], 'Graduation Day')


class StudentPushNotificationTests(TestCase):
    def setUp(self):
        from .models import Students

        self.user = User.objects.create_user(username='push-student', password='secret')
        self.student = Students.objects.create(
            user=self.user, student_id='PUSH-001', email='push@example.com',
            first_name='Push', mobile_no='9000000001', date_of_birth=date(2000, 1, 1),
            city='Coimbatore', state='Tamil Nadu', qualification='Graduate',
            course='Python', gender='Female', branch='100ft',
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.token = 'ExponentPushToken[student-device-token]'

    def test_token_registration_and_removal_are_student_owned(self):
        from .models import StudentPushToken

        url = '/api/notifications/push-token/'
        self.assertEqual(self.client.post(url, {'token': self.token, 'platform': 'android'}).status_code, 200)
        self.assertEqual(StudentPushToken.objects.get(token=self.token).user, self.user)

        other = User.objects.create_user(username='other-push', password='secret')
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.delete(url, {'token': self.token}, format='json').status_code, 403)
        self.assertTrue(StudentPushToken.objects.filter(token=self.token).exists())

        self.client.force_authenticate(user=self.user)
        self.assertEqual(self.client.delete(url, {'token': self.token}, format='json').status_code, 204)
        self.assertFalse(StudentPushToken.objects.filter(token=self.token).exists())

    @patch('connect.api_views.queue_public_push')
    def test_public_push_token_welcomes_on_login_only(self, welcome):
        from django.core import signing
        from django.utils.crypto import salted_hmac
        from .models import PublicPushToken, PublicUser

        public = PublicUser.objects.create(
            name='New Learner', username='new-learner', email='new@example.com',
            password=make_password('secret'), branch='100ft',
        )
        session = signing.dumps({
            'id': public.pk,
            'credential': salted_hmac('public-session', public.password).hexdigest(),
        }, salt='public-session')
        self.client.force_authenticate(user=None)
        url = '/api/notifications/public-push-token/'
        payload = {'token': self.token, 'platform': 'android', 'public_session': session}
        self.assertEqual(self.client.post(url, {**payload, 'public_session': 'invalid'}).status_code, 403)
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        self.assertEqual(PublicPushToken.objects.get(token=self.token).public_user, public)
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        welcome.assert_not_called()
        self.assertEqual(self.client.post(url, {**payload, 'welcome_on_login': True}, format='json').status_code, 200)
        welcome.assert_called_once()
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        welcome.assert_called_once()
        self.assertEqual(self.client.delete(url, payload, format='json').status_code, 204)
        self.assertFalse(PublicPushToken.objects.filter(token=self.token).exists())

    @patch('connect.api_views.queue_student_push')
    def test_enrolled_student_push_welcomes_on_login_only(self, welcome):
        url = '/api/notifications/push-token/'
        payload = {'token': self.token, 'platform': 'android'}
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        welcome.assert_not_called()
        self.assertEqual(self.client.post(url, {**payload, 'welcome_on_login': True}, format='json').status_code, 200)
        welcome.assert_called_once()
        self.assertEqual(welcome.call_args.args[0], [self.user.id])
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        welcome.assert_called_once()

    @patch('connect.api_views.queue_all_public_push')
    @patch('connect.api_views._push_enrolled_students')
    def test_retired_manual_publication_does_not_send_challenge_push(self, enrolled_push, public_push):
        from .models import Quiz

        admin = User.objects.create_superuser(username='publish-admin', password='secret')
        quiz = Quiz.objects.create(title='Aptitude skills', quiz_scope='admin_global', audience='both')
        self.client.force_authenticate(user=admin)
        result = self.client.patch(f'/api/quiz/{quiz.pk}/toggle-publish/', {}, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertIn('manual publishing are no longer used', result.data['error'])
        quiz.refresh_from_db()
        self.assertFalse(quiz.is_published)
        enrolled_push.assert_not_called()
        public_push.assert_not_called()

    @patch('connect.api_views.queue_student_push')
    def test_admin_announcement_push_respects_student_audience(self, queue):
        from .api_views import _push_student_announcement
        from .models import Announcement, Students

        other_user = User.objects.create_user(username='other-student', password='secret')
        Students.objects.create(
            user=other_user, student_id='PUSH-002', email='other-push@example.com',
            first_name='Other', mobile_no='9000000002', date_of_birth=date(2000, 1, 1),
            city='Coimbatore', state='Tamil Nadu', qualification='Graduate',
            course='Python', gender='Female', branch='100ft',
        )
        admin = User.objects.create_user(username='push-admin', password='secret', is_staff=True)
        announcement = Announcement.objects.create(
            created_by=admin, title='For one student', message='Details', recipient_type='specific',
        )
        announcement.specific_students.add(self.student)
        _push_student_announcement(announcement, 'admin')
        self.assertEqual(set(queue.call_args.args[0]), {self.user.id})
        announcement.is_published = False
        announcement.save(update_fields=['is_published'])
        queue.reset_mock()
        _push_student_announcement(announcement, 'admin')
        queue.assert_not_called()

    @patch('connect.push.requests.post')
    def test_push_service_receives_student_token_and_removes_invalid_token(self, post):
        from .models import StudentPushToken
        from .push import send_student_push

        StudentPushToken.objects.create(user=self.user, token=self.token, platform='android')
        post.return_value.json.return_value = {
            'data': [{'status': 'error', 'details': {'error': 'DeviceNotRegistered'}}]
        }
        send_student_push([self.user.id], 'Session complete', 'Please confirm.', '/studentdesk')
        self.assertEqual(post.call_args.kwargs['json'][0]['data']['route'], '/studentdesk')
        self.assertFalse(StudentPushToken.objects.filter(token=self.token).exists())

    @patch('connect.push.requests.post')
    def test_fee_push_contains_only_authenticated_bill_reference(self, post):
        from .models import StudentPushToken
        from .push import send_student_push

        StudentPushToken.objects.create(user=self.user, token=self.token, platform='android')
        post.return_value.json.return_value = {'data': [{'status': 'ok'}]}
        send_student_push([self.user.id], 'Fee approved', 'View your bill.', '/feestatus', {'feeId': 7})
        payload = post.call_args.kwargs['json'][0]['data']
        self.assertEqual(payload, {'route': '/feestatus', 'feeId': 7})

    @patch('connect.push.send_student_push')
    def test_batch_reminders_fire_once_at_ten_and_four_days(self, send):
        from .models import Batches, Courses, Employee, SessionNotification
        from .push import send_batch_ending_student_reminders

        today = date(2026, 12, 8)
        admin = User.objects.create_user(username='reminder-admin', is_staff=True)
        mentor_user = User.objects.create_user(username='reminder-mentor')
        mentor = Employee.objects.create(
            user=mentor_user, staff_id='REM-1', email='mentor-reminder@example.com',
            first_name='Mentor', last_name='One', mobile_no=9000000003,
            date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft',
            gender='Male', address='Coimbatore',
        )
        course = Courses.objects.create(
            course_name='Reminder Course', course_type='software', duration='1 month', fee=1000,
        )
        batch = Batches.objects.create(
            batch_number='REM-B1', batch_code='10AM-REM', course_type='software',
            course_name=course, faculty=mentor, start_date=today,
            end_date=today + timedelta(days=10), batch_timing='morning', branch='100ft',
        )
        self.student.assigned_batch = batch
        self.student.save(update_fields=['assigned_batch'])

        self.assertEqual(send_batch_ending_student_reminders(today), 1)
        self.assertEqual(send_batch_ending_student_reminders(today), 0)
        batch.end_date = today + timedelta(days=4)
        batch.save(update_fields=['end_date'])
        self.assertEqual(send_batch_ending_student_reminders(today), 1)
        self.assertEqual(SessionNotification.objects.filter(to_user=self.user, notification_type='batch_ending_soon').count(), 2)
        self.assertEqual(send.call_count, 2)


class DailyActivityCsvParsingTests(SimpleTestCase):
    def test_accepts_option_value_as_correct_answer(self):
        upload = SimpleUploadedFile(
            'book1.csv',
            b'Questions,Option A,Option B,Option C,Option D,Correct Answer,Explaination\n'
            b'What is this?,1,2,3,4,1,IIE\n',
        )
        self.assertEqual(parse_questions(upload)[0]['correct'], 0)

    def test_accepts_answer_letter(self):
        upload = SimpleUploadedFile(
            'template.csv',
            b'Questions,Option A,Option B,Option C,Option D,Correct Answer,Explaination\n'
            b'What is 2 plus 3?,4,5,6,7,B,2 plus 3 equals 5.\n',
        )
        self.assertEqual(parse_questions(upload)[0]['correct'], 1)

from .models import (
    Batches,
    BatchSessionProgress,
    ChallengeQuestionPool,
    CompletedStudent,
    CourseSession,
    Courses,
    DailySessionCompletion,
    Employee,
    FeePayment,
    ReassignedStudentRecord,
    Quiz,
    QuizQuestion,
    StudyMaterial,
    StudyMaterialAssignment,
    StudentLeaveApplication,
    StudentBatchEnrollment,
    StudentChallenge,
    StudentChallengeAchievement,
    StudentChallengeDay,
    StudentChallengeDayQuestion,
    StudentCourseEnrollment,
    StudentSupportRequest,
    StudentSessionStatus,
    Student_Session_Progress,
    SessionCompletion,
    SessionCompletionRequest,
    SessionNotification,
    Students,
    AssignedTest,
    QuizTest,
    TestResult,
    FeeTransaction,
    UserActivity,
    PublicUser,
)
from .services.challenge_ai import (
    ChallengeAIError,
    extract_session_learning_content,
    generate_questions_for_completed_session,
    validate_ai_response,
)
from .services.challenge_service import (
    ChallengeValidationError,
    create_manual_question_pool_record,
    get_available_questions,
    get_eligible_sessions,
    get_or_create_student_challenge,
    get_or_create_today_challenge_day,
    get_student_session_counts,
    submit_challenge_day,
    validate_question_eligibility,
)
from .api_views import _send_batch_duration_notifications, generate_student_id
from .student_counts import active_students_queryset, completed_students_for_staff


class AccountEmailWorkflowTests(TestCase):
    """Verify account email workflows without delivering mail to real recipients."""

    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='account-test-admin',
            email='account-test-admin@example.com',
            password='pass123',
        )
        self.course = Courses.objects.create(
            course_name='Account Workflow Course',
            course_type='software',
            duration='1 month',
            fee=1000,
        )

    def test_generated_student_id_uses_iie_prefix_and_preserves_branch_sequence(self):
        Students.objects.create(
            student_id='100FT-STU182',
            email='legacy.id@example.com',
            first_name='Legacy',
            last_name='Student',
            mobile_no='9000000110',
            date_of_birth=date(2000, 1, 1),
            city='Coimbatore',
            state='Tamil Nadu',
            qualification='Graduate',
            course=self.course.course_name,
            gender='Female',
            branch='100ft',
        )

        self.assertEqual(generate_student_id('100ft'), 'IIE-100FT-STU183')

    @patch('connect.api_views.send_email_async')
    def test_creating_student_queues_welcome_credentials_email(self, send_email_async_mock):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post('/api/students/create/', {
            'student_id': 'EMAIL-STU-1',
            'first_name': 'Email',
            'last_name': 'Student',
            'email': 'email.student@example.com',
            'mobile_no': '9000000111',
            'date_of_birth': '2000-01-01',
            'city': 'Coimbatore',
            'state': 'Tamil Nadu',
            'qualification': 'Graduate',
            'gender': 'Female',
            'branch': '100ft',
            'course_ids': [self.course.id],
        }, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['email_status'], 'queued')
        send_email_async_mock.assert_called_once()
        self.assertEqual(send_email_async_mock.call_args.kwargs['recipient_list'], ['email.student@example.com'])
        self.assertIn('email.student@example.com', send_email_async_mock.call_args.kwargs['message'])
        self.assertIn('9000000111', send_email_async_mock.call_args.kwargs['message'])

    @patch('connect.api_views.send_email_async')
    def test_creating_student_accepts_the_browser_multipart_form_payload(self, _send_email_async_mock):
        """Keep the counselor's FormData request contract covered by QA."""
        self.client.force_authenticate(user=self.admin)

        response = self.client.post('/api/students/create/', {
            'student_id': 'MULTIPART-STU-1',
            'first_name': 'Multipart',
            'last_name': 'Student',
            'email': 'multipart.student@example.com',
            'mobile_no': '9000000113',
            'date_of_birth': '2000-01-01',
            'city': 'Coimbatore',
            'state': 'Tamil Nadu',
            'qualification': 'Graduate',
            'gender': 'Male',
            'branch': '100ft',
            'course': self.course.course_name,
            'course_ids': str(self.course.id),
            'course_fee_overrides': json.dumps({
                str(self.course.id): {
                    'course_fee': self.course.fee,
                    'eligible_discount': 0,
                    'actual_fee': self.course.fee,
                },
            }),
        }, format='multipart')

        self.assertEqual(response.status_code, 201, response.data)

    @patch('connect.api_views.send_configured_email')
    @patch('connect.api_views.random.randint', return_value=123456)
    def test_student_can_request_otp_and_reset_password(self, _random_mock, send_email_mock):
        user = User.objects.create_user(
            username='reset.student@example.com',
            email='reset.student@example.com',
            password='old-password',
        )
        Students.objects.create(
            user=user,
            student_id='RESET-STU-1',
            email='reset.student@example.com',
            first_name='Reset',
            last_name='Student',
            mobile_no='9000000112',
            date_of_birth=date(2000, 1, 1),
            city='Coimbatore',
            state='Tamil Nadu',
            qualification='Graduate',
            course=self.course.course_name,
            gender='Female',
            branch='100ft',
        )

        forgot_response = self.client.post('/api/auth/forgot-password/', {
            'email': 'reset.student@example.com',
        }, format='json')
        self.assertEqual(forgot_response.status_code, 200)
        send_email_mock.assert_called_once()
        self.assertEqual(send_email_mock.call_args.kwargs['to_email'], 'reset.student@example.com')

        # A separate worker cache instance must read the same reset request.
        from django.core.cache.backends.db import DatabaseCache
        independent_cache = DatabaseCache('password_reset_cache', {'TIMEOUT': 600})
        key = 'password_reset_otp_reset.student@example.com'
        self.assertEqual(independent_cache.get(key)['otp'], '123456')
        cache.clear()
        invalid = self.client.post('/api/auth/reset-password/', {
            'email': 'reset.student@example.com', 'otp': '654321',
            'new_password': 'New-Password-123',
        }, format='json')
        self.assertEqual(invalid.status_code, 400)

        reset_response = self.client.post('/api/auth/reset-password/', {
            'email': 'reset.student@example.com',
            'otp': '123456',
            'new_password': 'New-Password-123',
        }, format='json')
        self.assertEqual(reset_response.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password('New-Password-123'))
        self.assertIsNone(caches['password_reset'].get(key))
        self.assertIsNone(independent_cache.get(key))
        replay = self.client.post('/api/auth/reset-password/', {
            'email': 'reset.student@example.com', 'otp': '123456',
            'new_password': 'Another-Password-123',
        }, format='json')
        self.assertEqual(replay.status_code, 400)

    @patch('connect.api_views.send_configured_email')
    @patch('connect.api_views.random.randint', return_value=123456)
    def test_public_user_can_request_otp_and_reset_password(self, _random_mock, send_email_mock):
        public_user = PublicUser.objects.create(
            name='Public Reset',
            email='public.reset@example.com',
            mobile='9000000114',
            branch='100ft',
            username='public.reset@example.com',
            password=make_password('old-password'),
        )

        forgot_response = self.client.post('/api/auth/forgot-password/', {
            'email': public_user.email,
        }, format='json')
        self.assertEqual(forgot_response.status_code, 200, forgot_response.data)
        send_email_mock.assert_called_once()

        reset_response = self.client.post('/api/auth/reset-password/', {
            'email': public_user.email,
            'otp': '123456',
            'new_password': 'New-Public-Password-123',
        }, format='json')
        self.assertEqual(reset_response.status_code, 200, reset_response.data)
        public_user.refresh_from_db()
        self.assertTrue(check_password('New-Public-Password-123', public_user.password))


    def test_expired_shared_reset_state_is_rejected(self):
        from .models import PasswordResetCacheEntry
        caches['password_reset'].set('password_reset_otp_expired@example.com', {
            'otp': '123456', 'account_type': 'student', 'account_id': 999999,
        }, timeout=600)
        PasswordResetCacheEntry.objects.update(expires=timezone.now() - timedelta(minutes=1))
        response = self.client.post('/api/auth/reset-password/', {
            'email': 'expired@example.com', 'otp': '123456',
            'new_password': 'New-Password-123',
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('expired', response.data['error'])


class CompletedStudentOwnershipTests(TestCase):
    def setUp(self):
        self.owner_user = User.objects.create_user('graduate-owner', password='pass123')
        self.other_user = User.objects.create_user('graduate-other', password='pass123')
        self.owner = Employee.objects.create(
            user=self.owner_user, staff_id='GRAD-OWNER', email='graduate-owner@example.com',
            first_name='Graduate', last_name='Owner', mobile_no='9000000113',
            date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft', gender='Male', address='Coimbatore',
        )
        self.other = Employee.objects.create(
            user=self.other_user, staff_id='GRAD-OTHER', email='graduate-other@example.com',
            first_name='Graduate', last_name='Other', mobile_no='9000000114',
            date_of_birth=date(1991, 1, 1), designation='mentor', branch='100ft', gender='Female', address='Coimbatore',
        )
        self.course = Courses.objects.create(course_name='Graduate Ownership Course', course_type='software', duration='1 month', fee=1000)
        self.batch = Batches.objects.create(
            batch_number='GRAD-OWN-B1', course_type='software', course_name=self.course,
            faculty=self.owner, start_date=date(2026, 1, 1), end_date=date(2026, 2, 1), batch_timing='Morning', branch='100ft',
        )

    def _completed(self, student_id, trainer=None):
        return CompletedStudent.objects.create(
            original_student_id=student_id, student_id=student_id, email=f'{student_id}@example.com',
            first_name='Graduate', last_name='Student', mobile_no='9000000115', date_of_birth=date(2000, 1, 1),
            city='Coimbatore', state='Tamil Nadu', qualification='Graduate', course=self.course.course_name,
            gender='Female', branch='100ft', batch_number=self.batch.batch_number, batch_id=str(self.batch.id),
            batch_start_date=self.batch.start_date, batch_end_date=self.batch.end_date, faculty_name='Graduate Owner',
            course_name=self.course.course_name, graduated_from_trainer=trainer,
        )

    def test_explicit_graduating_trainer_owns_completed_student(self):
        owned = self._completed('OWNED-STU', trainer=self.owner)
        other_trainers_graduate = self._completed('OTHER-STU', trainer=self.other)
        legacy = self._completed('LEGACY-STU')

        owner_rows = completed_students_for_staff(self.owner)
        other_rows = completed_students_for_staff(self.other)
        self.assertIn(owned, owner_rows)
        self.assertIn(legacy, owner_rows)
        self.assertNotIn(other_trainers_graduate, owner_rows)
        self.assertIn(other_trainers_graduate, other_rows)
        self.assertNotIn(owned, other_rows)


class MultiCourseCompletionTests(TestCase):
    """Completing one course must leave the student's other course active."""

    def setUp(self):
        self.client = APIClient()
        suffix = uuid4().hex[:8]
        self.trainer_user = User.objects.create_user(f'multi-course-trainer-{suffix}', password='pass123')
        self.student_user = User.objects.create_user(f'multi-course-student-{suffix}', password='pass123')
        self.trainer = Employee.objects.create(
            user=self.trainer_user, staff_id=f'MULTI-TRAINER-{suffix}', email=f'multi-trainer-{suffix}@example.com',
            first_name='Course', last_name='Trainer', mobile_no='9000000211', date_of_birth=date(1990, 1, 1),
            designation='mentor', branch='100ft', gender='Male', address='Coimbatore',
        )
        self.analytics = Courses.objects.create(course_name=f'Data Analytics {suffix}', course_type='software', duration='1 month', fee=1000)
        self.python = Courses.objects.create(course_name=f'Python {suffix}', course_type='software', duration='1 month', fee=1000)
        self.analytics_batch = Batches.objects.create(
            batch_number=f'ANALYTICS-{suffix}', course_type='software', course_name=self.analytics, faculty=self.trainer,
            start_date=date(2026, 1, 1), end_date=date(2026, 2, 1), batch_timing='Morning', branch='100ft',
        )
        self.python_batch = Batches.objects.create(
            batch_number=f'PYTHON-{suffix}', course_type='software', course_name=self.python, faculty=self.trainer,
            start_date=date(2026, 1, 1), end_date=date(2026, 2, 1), batch_timing='Evening', branch='100ft',
        )
        self.student = Students.objects.create(
            student_id=f'MULTI-STU-{suffix}', email=f'multi-student-{suffix}@example.com', first_name='Multi', last_name='Course',
            mobile_no='9000000212', date_of_birth=date(2000, 1, 1), city='Coimbatore', state='Tamil Nadu', qualification='Graduate',
            course=f'{self.analytics.course_name}, {self.python.course_name}', gender='Female', branch='100ft', user=self.student_user,
            assigned_staff=self.trainer, assigned_batch=self.analytics_batch,
        )
        self.analytics_enrollment = StudentCourseEnrollment.objects.create(student=self.student, course=self.analytics)
        self.python_enrollment = StudentCourseEnrollment.objects.create(student=self.student, course=self.python)
        StudentBatchEnrollment.objects.create(student=self.student, batch=self.analytics_batch, course_enrollment=self.analytics_enrollment)
        StudentBatchEnrollment.objects.create(student=self.student, batch=self.python_batch, course_enrollment=self.python_enrollment)
        self.session = CourseSession.objects.create(batch=self.analytics_batch, session_number=1, title='Analytics session', staff_completed=True)
        Student_Session_Progress.objects.create(
            student=self.student, session=self.session, staff_completed=True, completed=True, student_status='completed',
        )

    def test_completing_one_course_keeps_other_course_active(self):
        self.client.force_authenticate(user=self.trainer_user)

        response = self.client.post(
            f'/api/students/{self.student.id}/complete/',
            {'batch_id': self.analytics_batch.id},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.analytics_enrollment.refresh_from_db()
        self.python_enrollment.refresh_from_db()
        self.student.refresh_from_db()
        self.assertFalse(self.analytics_enrollment.is_active)
        self.assertTrue(self.python_enrollment.is_active)
        self.assertEqual(self.student.assigned_batch_id, self.python_batch.id)
        self.assertTrue(active_students_queryset().filter(id=self.student.id).exists())
        self.assertTrue(CompletedStudent.objects.filter(
            original_student_id=str(self.student.id),
            course_name=self.analytics.course_name,
        ).exists())
        self.assertFalse(CompletedStudent.objects.filter(
            original_student_id=str(self.student.id),
            course_name=self.python.course_name,
        ).exists())

        python_session = CourseSession.objects.create(
            batch=self.python_batch, session_number=1, title='Python session', staff_completed=True,
        )
        Student_Session_Progress.objects.create(
            student=self.student, session=python_session, staff_completed=True, completed=True, student_status='completed',
        )
        final_response = self.client.post(
            f'/api/students/{self.student.id}/complete/',
            {'batch_id': self.python_batch.id},
            format='json',
        )
        self.assertEqual(final_response.status_code, 200, final_response.data)
        self.assertFalse(active_students_queryset().filter(id=self.student.id).exists())
        self.assertEqual(CompletedStudent.objects.filter(original_student_id=str(self.student.id)).count(), 2)

    def test_graduate_report_stays_completed_after_trainer_unticks(self):
        self.client.force_authenticate(user=self.trainer_user)
        response = self.client.post(
            f'/api/students/{self.student.id}/complete/',
            {'batch_id': self.analytics_batch.id}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        completed = CompletedStudent.objects.get(pk=response.data['completed_student_id'])
        self.assertTrue(completed.report_snapshot['sessions'][0]['trainer_completed'])
        self.assertTrue(completed.report_snapshot['sessions'][0]['student_completed'])

        CourseSession.objects.filter(pk=self.session.pk).update(staff_completed=False, completed_date=None)
        Student_Session_Progress.objects.filter(student=self.student, session=self.session).update(
            staff_completed=False, completed=False, student_status='not_started',
        )
        from connect.api_views import _completion_report_payload
        report = _completion_report_payload(completed)
        self.assertTrue(report['sessions'][0]['trainer_completed'])
        self.assertTrue(report['sessions'][0]['student_completed'])

    def test_existing_graduate_report_recovers_and_freezes_full_session_history(self):
        completed = CompletedStudent.objects.create(
            original_student_id=str(self.student.id), student_id=self.student.student_id,
            email=self.student.email, first_name=self.student.first_name,
            last_name=self.student.last_name, mobile_no=self.student.mobile_no,
            date_of_birth=self.student.date_of_birth, city=self.student.city,
            state=self.student.state, qualification=self.student.qualification,
            course=self.analytics.course_name, gender=self.student.gender,
            branch=self.student.branch, batch_number=self.analytics_batch.batch_number,
            batch_id=str(self.analytics_batch.id), batch_start_date=self.analytics_batch.start_date,
            batch_end_date=self.analytics_batch.end_date, faculty_name='Course Trainer',
            course_name=self.analytics.course_name, completed_sessions_count=1,
            total_sessions_count=1,
        )
        CourseSession.objects.filter(pk=self.session.pk).update(staff_completed=False, completed_date=None)
        Student_Session_Progress.objects.filter(student=self.student, session=self.session).update(
            staff_completed=False, completed=False, student_status='not_started',
        )
        from connect.api_views import _completion_report_payload
        report = _completion_report_payload(completed)
        self.assertTrue(report['sessions'][0]['trainer_completed'])
        self.assertTrue(report['sessions'][0]['student_completed'])
        completed.refresh_from_db()
        self.assertEqual(completed.report_snapshot, report)

    def test_admin_cannot_graduate_unconfirmed_sessions(self):
        admin = User.objects.create_superuser(
            f'completion-admin-{uuid4().hex[:8]}', 'completion-admin@example.com', 'pass123',
        )
        self.client.force_authenticate(user=admin)
        Student_Session_Progress.objects.filter(student=self.student, session=self.session).update(
            completed=False, student_status='pending',
        )

        response = self.client.post(
            f'/api/students/{self.student.id}/mark-completed/',
            {'batch_id': self.analytics_batch.id}, format='json',
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(CompletedStudent.objects.filter(original_student_id=str(self.student.id)).exists())

    def test_completed_course_stays_visible_to_student_with_lifelong_content_access(self):
        self.client.force_authenticate(user=self.trainer_user)
        response = self.client.post(
            f'/api/students/{self.student.id}/complete/',
            {'batch_id': self.analytics_batch.id},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

        material = StudyMaterial.objects.create(
            batch=self.analytics_batch,
            uploaded_by=self.trainer,
            title='Analytics notes added after completion',
            file='materials/analytics-notes.pdf',
        )
        test = QuizTest.objects.create(
            title='Analytics assessment after completion',
            test_type='technical',
            creation_method='manual',
            course=self.analytics,
            created_by=self.trainer,
        )
        AssignedTest.objects.create(test=test, batch=self.analytics_batch)
        quiz = Quiz.objects.create(
            title='Analytics quiz after completion',
            batch=self.analytics_batch,
            quiz_scope='staff_batch',
            audience='students',
            created_by=self.trainer,
            is_published=True,
        )

        self.client.force_authenticate(user=self.student_user)
        batches_response = self.client.get('/api/student/batches/')
        self.assertEqual(batches_response.status_code, 200)
        completed_batch = next(
            item for item in batches_response.data['results']
            if item['id'] == self.analytics_batch.id
        )
        self.assertEqual(completed_batch['status'], 'Completed')

        materials_response = self.client.get('/api/materials/')
        self.assertEqual(materials_response.status_code, 200)
        self.assertIn(
            material.id,
            {item['id'] for item in materials_response.data['results']},
        )

        tests_response = self.client.get('/api/student-tests/')
        self.assertEqual(tests_response.status_code, 200)
        self.assertIn(test.id, {item['test_id'] for item in tests_response.data})

        quizzes_response = self.client.get('/api/quiz/student/')
        self.assertEqual(quizzes_response.status_code, 200)
        self.assertIn(quiz.id, {item['id'] for item in quizzes_response.data['results']})


class StudentChallengePhaseOneTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.student_user = User.objects.create_user(username='student1', password='pass123')
        self.other_user = User.objects.create_user(username='student2', password='pass123')
        self.staff_user = User.objects.create_user(username='mentor1', password='pass123')
        self.staff = Employee.objects.create(
            user=self.staff_user,
            staff_id='EMP001',
            email='mentor1@example.com',
            first_name='Mentor',
            last_name='One',
            mobile_no=9876543210,
            date_of_birth=date(1990, 1, 1),
            designation='mentor',
            branch='100ft',
            gender='Male',
            address='Coimbatore',
        )
        self.course = Courses.objects.create(
            course_name='Python',
            course_type='software',
            duration='2 months',
            fee=1000,
            course_logsheet='course_logsheets/python.pdf',
        )
        self.other_course = Courses.objects.create(
            course_name='Java',
            course_type='software',
            duration='2 months',
            fee=1000,
            course_logsheet='course_logsheets/java.pdf',
        )
        self.batch = Batches.objects.create(
            batch_number='BAT001',
            course_type='software',
            course_name=self.course,
            faculty=self.staff,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 3, 1),
            batch_timing='morning',
            branch='100ft',
        )
        self.other_batch = Batches.objects.create(
            batch_number='BAT002',
            course_type='software',
            course_name=self.other_course,
            faculty=self.staff,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 3, 1),
            batch_timing='morning',
            branch='100ft',
        )
        self.student = Students.objects.create(
            student_id='STU001',
            email='student1@example.com',
            first_name='Student',
            last_name='One',
            mobile_no='9999999999',
            date_of_birth=date(2000, 1, 1),
            city='Coimbatore',
            state='Tamil Nadu',
            qualification='UG',
            course='Python',
            gender='Female',
            branch='100ft',
            user=self.student_user,
            assigned_staff=self.staff,
            assigned_batch=self.batch,
        )
        self.other_student = Students.objects.create(
            student_id='STU002',
            email='student2@example.com',
            first_name='Student',
            last_name='Two',
            mobile_no='9999999998',
            date_of_birth=date(2000, 1, 1),
            city='Coimbatore',
            state='Tamil Nadu',
            qualification='UG',
            course='Python',
            gender='Female',
            branch='100ft',
            user=self.other_user,
        )
        self.course_enrollment = StudentCourseEnrollment.objects.create(
            student=self.student,
            course=self.course,
            enrolled_by=self.staff_user,
        )
        StudentBatchEnrollment.objects.create(
            student=self.student,
            batch=self.batch,
            course_enrollment=self.course_enrollment,
            assigned_by=self.staff_user,
        )
        self.completed_session = CourseSession.objects.create(
            batch=self.batch,
            session_number=1,
            title='Variables',
            topics='Variables and types',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )
        self.incomplete_session = CourseSession.objects.create(
            batch=self.batch,
            session_number=2,
            title='Loops',
            topics='For loops',
            staff_completed=False,
        )
        Student_Session_Progress.objects.create(
            student=self.student,
            session=self.completed_session,
            completed=True,
            student_status='completed',
            staff_completed=True,
            staff_completed_at=timezone.now(),
            student_confirmed_at=timezone.now(),
        )

    def create_pool_questions(self, count=5, difficulty='easy', session=None):
        session = session or self.completed_session
        return [
            create_manual_question_pool_record(
                self.course,
                self.batch,
                session,
                topic_name=f'Topic {index}',
                difficulty=difficulty,
                question_text=f'Question {index}?',
                option_a='A',
                option_b='B',
                option_c='C',
                option_d='D',
                correct_answer='A',
            )
            for index in range(count)
        ]

    def test_student_can_create_own_challenge(self):
        challenge = get_or_create_student_challenge(self.student, self.course, self.batch)

        self.assertEqual(challenge.student, self.student)
        self.assertEqual(challenge.course, self.course)
        self.assertEqual(challenge.batch, self.batch)

    def test_duplicate_challenge_is_prevented(self):
        first = get_or_create_student_challenge(self.student, self.course, self.batch)
        second = get_or_create_student_challenge(self.student, self.course, self.batch)

        self.assertEqual(first.id, second.id)
        self.assertEqual(StudentChallenge.objects.count(), 1)

    def test_only_enrolled_course_batch_can_access_challenge(self):
        with self.assertRaises(ChallengeValidationError):
            get_or_create_student_challenge(self.other_student, self.course, self.batch)

    def test_completed_course_session_is_eligible(self):
        sessions = get_eligible_sessions(self.student, self.course, self.batch)

        self.assertIn(self.completed_session, list(sessions))

    def test_incomplete_course_session_is_not_eligible(self):
        sessions = get_eligible_sessions(self.student, self.course, self.batch)

        self.assertNotIn(self.incomplete_session, list(sessions))

    def test_staff_completed_session_does_not_inflate_student_challenge_eligibility(self):
        staff_only_session = CourseSession.objects.create(
            batch=self.batch,
            session_number=3,
            title='Functions',
            topics='Python functions',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )

        sessions = get_eligible_sessions(self.student, self.course, self.batch)

        self.assertIn(self.completed_session, list(sessions))
        self.assertNotIn(staff_only_session, list(sessions))

    def test_student_session_counts_use_only_current_student_completion(self):
        staff_only_session = CourseSession.objects.create(
            batch=self.batch,
            session_number=3,
            title='Functions',
            topics='Python functions',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )
        Student_Session_Progress.objects.create(
            student=self.other_student,
            session=staff_only_session,
            completed=True,
            student_status='completed',
            staff_completed=True,
        )

        counts = get_student_session_counts(self.student, self.course, self.batch)

        self.assertEqual(counts['completed_sessions'], 1)
        self.assertEqual(counts['total_sessions'], 3)

    def test_student_session_counts_accept_existing_status_and_completion_records(self):
        status_session = CourseSession.objects.create(
            batch=self.batch,
            session_number=3,
            title='Lists',
            topics='List operations',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )
        completion_session = CourseSession.objects.create(
            batch=self.batch,
            session_number=4,
            title='Tuples',
            topics='Tuple operations',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )
        StudentSessionStatus.objects.create(
            student=self.student,
            session=status_session,
            student_status='completed',
            staff_completed=True,
        )
        SessionCompletion.objects.create(
            student=self.student,
            session=completion_session,
            status='completed',
        )

        counts = get_student_session_counts(self.student, self.course, self.batch)

        self.assertEqual(counts['completed_sessions'], 3)
        self.assertEqual(counts['total_sessions'], 4)

    def test_challenge_summary_api_returns_student_specific_session_counts(self):
        CourseSession.objects.create(
            batch=self.batch,
            session_number=3,
            title='Functions',
            topics='Python functions',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/student/challenge/')

        self.assertEqual(response.status_code, 200)
        summary = response.json()['results'][0]
        self.assertEqual(summary['completed_sessions'], 1)
        self.assertEqual(summary['total_sessions'], 3)

    def test_question_from_another_batch_or_course_is_rejected(self):
        other_session = CourseSession.objects.create(
            batch=self.other_batch,
            session_number=1,
            title='Java Basics',
            staff_completed=True,
            completed_by=self.staff,
            completed_date=timezone.now(),
        )
        question = ChallengeQuestionPool.objects.create(
            course=self.other_course,
            batch=self.other_batch,
            source_session=other_session,
            topic_name='Java',
            difficulty='easy',
            question_text='Java question?',
            option_a='A',
            option_b='B',
            option_c='C',
            option_d='D',
            correct_answer='A',
        )

        self.assertFalse(validate_question_eligibility(question, self.student, self.course, self.batch))

    def test_incomplete_session_cannot_seed_manual_question(self):
        with self.assertRaises(ChallengeValidationError):
            create_manual_question_pool_record(
                self.course,
                self.batch,
                self.incomplete_session,
                question_text='Future question?',
                option_a='A',
                option_b='B',
                option_c='C',
                option_d='D',
                correct_answer='A',
            )

    def test_today_questions_remain_identical_after_refresh(self):
        self.create_pool_questions(5)
        first = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        second = get_or_create_today_challenge_day(self.student, self.course, self.batch)

        first_ids = [item.question_id for item in first['questions']]
        second_ids = [item.question_id for item in second['questions']]
        self.assertEqual(first_ids, second_ids)

    @override_settings(
        CHALLENGE_AI_PROVIDER='openai',
        CHALLENGE_AI_MODEL='mock-model',
        CHALLENGE_AI_API_KEY='mock-key',
    )
    @patch('connect.services.challenge_ai.call_ai_question_provider')
    def test_completed_sessions_auto_generate_missing_question_pool(self, mocked_provider):
        mocked_provider.return_value = self.ai_payload(5)
        self.create_pool_questions(4)
        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)

        self.assertEqual(result['state'], 'assigned')
        self.assertEqual(len(result['questions']), 5)
        self.assertGreaterEqual(get_available_questions(self.student, self.course, self.batch).count(), 5)

    def test_no_completed_student_sessions_remains_insufficient(self):
        Student_Session_Progress.objects.filter(student=self.student, session=self.completed_session).delete()
        StudentSessionStatus.objects.filter(student=self.student, session=self.completed_session).delete()
        SessionCompletion.objects.filter(student=self.student, session=self.completed_session).delete()
        self.create_pool_questions(5)
        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)

        self.assertEqual(result['state'], 'insufficient_questions')
        self.assertEqual(StudentChallengeDay.objects.count(), 0)

    def test_correct_answer_is_not_exposed_in_today_api(self):
        self.create_pool_questions(5)
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(
            f'/api/student/challenge/today/?course_id={self.course.id}&batch_id={self.batch.id}'
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertNotIn('correct_answer', str(payload))

    def test_student_cannot_access_another_students_challenge_day(self):
        self.create_pool_questions(5)
        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        self.client.force_authenticate(user=self.other_user)

        response = self.client.post(
            f"/api/student/challenge/day/{result['day'].id}/submit/",
            {'answers': [{'question_id': item.question_id, 'selected_answer': 'A'} for item in result['questions']]},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    def test_same_question_is_not_assigned_twice_in_challenge(self):
        self.create_pool_questions(10)
        first = get_or_create_today_challenge_day(
            self.student,
            self.course,
            self.batch,
            today=date.today(),
        )
        challenge = first['challenge']
        submit_challenge_day(
            self.student,
            first['day'],
            [{'question_id': item.question_id, 'selected_answer': 'A'} for item in first['questions']],
        )
        second = get_or_create_today_challenge_day(
            self.student,
            self.course,
            self.batch,
            today=date.today() + timedelta(days=1),
        )

        first_ids = {item.question_id for item in first['questions']}
        second_ids = {item.question_id for item in second['questions']}
        self.assertEqual(challenge.id, second['challenge'].id)
        self.assertTrue(first_ids.isdisjoint(second_ids))

    def test_completed_day_one_with_new_content_creates_day_two(self):
        self.create_pool_questions(5)
        first = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        day_one = first['day']
        day_one_question_ids = [item.question_id for item in first['questions']]
        submit_challenge_day(
            self.student,
            day_one,
            [{'question_id': item.question_id, 'selected_answer': 'A'} for item in first['questions']],
        )
        day_one.refresh_from_db()
        original_completed_at = day_one.completed_at

        self.incomplete_session.staff_completed = True
        self.incomplete_session.completed_by = self.staff
        self.incomplete_session.completed_date = timezone.now()
        self.incomplete_session.save(update_fields=['staff_completed', 'completed_by', 'completed_date'])
        Student_Session_Progress.objects.create(
            student=self.student,
            session=self.incomplete_session,
            completed=True,
            student_status='completed',
            staff_completed=True,
            staff_completed_at=timezone.now(),
            student_confirmed_at=timezone.now(),
        )
        self.create_pool_questions(5, session=self.incomplete_session)

        second = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        day_two_question_ids = [item.question_id for item in second['questions']]
        refreshed_second = get_or_create_today_challenge_day(self.student, self.course, self.batch)

        day_one.refresh_from_db()
        self.assertEqual(second['state'], 'assigned')
        self.assertEqual(second['day'].day_number, 2)
        self.assertEqual(len(day_two_question_ids), 5)
        self.assertTrue(set(day_one_question_ids).isdisjoint(day_two_question_ids))
        self.assertEqual(
            {item.question.source_session_id for item in second['questions']},
            {self.incomplete_session.id},
        )
        self.assertEqual(original_completed_at, day_one.completed_at)
        self.assertEqual(day_one.status, 'completed')
        self.assertEqual(day_two_question_ids, [item.question_id for item in refreshed_second['questions']])

    def test_legacy_batch_enrollment_without_course_enrollment_is_supported(self):
        StudentBatchEnrollment.objects.filter(student=self.student, batch=self.batch).update(course_enrollment=None)

        challenge = get_or_create_student_challenge(self.student, self.course, self.batch)

        self.assertEqual(challenge.batch, self.batch)

    def test_daily_assignment_falls_back_to_other_eligible_difficulty(self):
        self.create_pool_questions(3, difficulty='medium')
        self.create_pool_questions(2, difficulty='hard')

        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)

        self.assertEqual(result['state'], 'assigned')
        self.assertEqual(len(result['questions']), 5)

    def test_unassigned_question_id_is_rejected_on_submit(self):
        self.create_pool_questions(6)
        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        unassigned_question = ChallengeQuestionPool.objects.exclude(
            id__in=[item.question_id for item in result['questions']]
        ).first()

        with self.assertRaises(ChallengeValidationError):
            submit_challenge_day(
                self.student,
                result['day'],
                [{'question_id': unassigned_question.id, 'selected_answer': 'A'}],
            )

    def test_frontend_score_fields_are_ignored_by_submit_api(self):
        self.create_pool_questions(5)
        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        self.client.force_authenticate(user=self.student_user)

        response = self.client.post(
            f"/api/student/challenge/day/{result['day'].id}/submit/",
            {
                'score': 999,
                'is_correct': True,
                'current_streak': 99,
                'answers': [{'question_id': item.question_id, 'selected_answer': 'B'} for item in result['questions']],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['day']['score'], 0)

    def test_history_api_returns_only_authenticated_student_challenges(self):
        get_or_create_student_challenge(self.student, self.course, self.batch)
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/student/challenge/history/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['results']), 1)

    def test_score_is_calculated_by_backend_and_duplicate_submit_blocked(self):
        self.create_pool_questions(5)
        result = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        day = result['day']
        answers = [
            {'question_id': item.question_id, 'selected_answer': 'A'}
            for item in result['questions']
        ]

        submitted = submit_challenge_day(self.student, day, answers)

        self.assertEqual(submitted.score, 5)
        self.assertEqual(submitted.status, 'completed')
        with self.assertRaises(ChallengeValidationError):
            submit_challenge_day(self.student, day, answers)

    def test_streak_increments_and_missed_day_resets(self):
        self.create_pool_questions(15)
        challenge = get_or_create_student_challenge(self.student, self.course, self.batch)
        challenge.start_date = date.today() - timedelta(days=2)
        challenge.save(update_fields=['start_date'])
        day_one = StudentChallengeDay.objects.create(
            challenge=challenge,
            day_number=1,
            challenge_date=challenge.start_date,
            total_questions=5,
        )
        for index, question in enumerate(get_available_questions(self.student, self.course, self.batch)[:5], start=1):
            StudentChallengeDayQuestion.objects.create(challenge_day=day_one, question=question, question_order=index)
        submit_challenge_day(
            self.student,
            day_one,
            [{'question_id': item.question_id, 'selected_answer': 'A'} for item in day_one.day_questions.all()],
        )

        today_result = get_or_create_today_challenge_day(self.student, self.course, self.batch)
        submit_challenge_day(
            self.student,
            today_result['day'],
            [{'question_id': item.question_id, 'selected_answer': 'A'} for item in today_result['questions']],
        )
        challenge.refresh_from_db()

        self.assertEqual(challenge.current_streak, 1)
        self.assertEqual(challenge.longest_streak, 1)
        self.assertEqual(challenge.completed_days, 2)

    def test_day_fifteen_marks_challenge_completed(self):
        self.create_pool_questions(75)
        challenge = get_or_create_student_challenge(self.student, self.course, self.batch)
        challenge.start_date = date.today() - timedelta(days=14)
        challenge.save(update_fields=['start_date'])

        for day_number in range(1, 15):
            day = StudentChallengeDay.objects.create(
                challenge=challenge,
                day_number=day_number,
                challenge_date=challenge.start_date + timedelta(days=day_number - 1),
                status='completed',
                score=5,
                total_questions=5,
                completed_at=timezone.now(),
            )
            for order, question in enumerate(get_available_questions(self.student, self.course, self.batch).exclude(
                id__in=StudentChallengeDayQuestion.objects.filter(
                    challenge_day__challenge=challenge
                ).values_list('question_id', flat=True)
            )[:5], start=1):
                StudentChallengeDayQuestion.objects.create(
                    challenge_day=day,
                    question=question,
                    question_order=order,
                    selected_answer='A',
                    is_correct=True,
                    marks=1,
                    answered_at=timezone.now(),
                )

        challenge.completed_days = 14
        challenge.save(update_fields=['completed_days'])
        result = get_or_create_today_challenge_day(
            self.student,
            self.course,
            self.batch,
            today=challenge.start_date + timedelta(days=14),
        )
        submit_challenge_day(
            self.student,
            result['day'],
            [{'question_id': item.question_id, 'selected_answer': 'A'} for item in result['questions']],
        )
        challenge.refresh_from_db()

        self.assertEqual(result['day'].day_number, 15)
        self.assertEqual(challenge.completed_days, 15)
        self.assertEqual(challenge.status, 'completed')

    def test_fast_learner_can_complete_all_days_and_gets_one_achievement(self):
        self.create_pool_questions(75)
        today = date.today()
        assigned_question_sets = []

        for expected_day in range(1, 16):
            result = get_or_create_today_challenge_day(
                self.student,
                self.course,
                self.batch,
                today=today,
            )
            self.assertEqual(result['state'], 'assigned')
            self.assertEqual(result['day'].day_number, expected_day)
            self.assertEqual(result['day'].challenge_date, today)
            question_ids = {item.question_id for item in result['questions']}
            self.assertEqual(len(question_ids), 5)
            for previous_ids in assigned_question_sets:
                self.assertTrue(question_ids.isdisjoint(previous_ids))
            assigned_question_sets.append(question_ids)
            submit_challenge_day(
                self.student,
                result['day'],
                [{'question_id': item.question_id, 'selected_answer': 'A'} for item in result['questions']],
            )

        challenge = StudentChallenge.objects.get(student=self.student, course=self.course, batch=self.batch)
        self.assertEqual(challenge.completed_days, 15)
        self.assertEqual(challenge.status, 'completed')
        self.assertEqual(challenge.current_streak, 15)
        self.assertEqual(challenge.days.filter(status='completed').count(), 15)
        self.assertEqual(StudentChallengeDayQuestion.objects.filter(challenge_day__challenge=challenge).count(), 75)

        achievement = StudentChallengeAchievement.objects.get(challenge=challenge)
        self.assertEqual(achievement.student, self.student)
        self.assertEqual(achievement.course, self.course)
        self.assertEqual(achievement.batch, self.batch)
        self.assertEqual(achievement.badge_title, 'Excellent Student')
        self.assertEqual(achievement.calendar_days_taken, 1)

        refresh = get_or_create_today_challenge_day(self.student, self.course, self.batch, today=today)
        self.assertEqual(refresh['state'], 'completed')
        self.assertEqual(StudentChallengeAchievement.objects.filter(challenge=challenge).count(), 1)

    def ai_payload(self, count=5):
        return json.dumps({
            'questions': [
                {
                    'question': f'What is concept {index}?',
                    'options': [f'Option {index}A', f'Option {index}B', f'Option {index}C', f'Option {index}D'],
                    'correct_answer': 'A',
                    'difficulty': 'easy',
                    'explanation': f'Explanation {index}',
                }
                for index in range(1, count + 1)
            ]
        })

    @override_settings(
        CHALLENGE_AI_PROVIDER='openai',
        CHALLENGE_AI_MODEL='mock-model',
        CHALLENGE_AI_API_KEY='mock-key',
    )
    @patch('connect.services.challenge_ai.call_ai_question_provider')
    def test_ai_generation_creates_question_pool_records(self, mocked_provider):
        mocked_provider.return_value = self.ai_payload(5)

        result = generate_questions_for_completed_session(self.completed_session, count=5)

        self.assertEqual(len(result['created']), 5)
        self.assertEqual(ChallengeQuestionPool.objects.count(), 5)
        self.assertEqual(ChallengeQuestionPool.objects.first().ai_model, 'mock-model')

    @patch('connect.services.challenge_ai.call_ai_question_provider')
    def test_incomplete_session_never_calls_ai_provider(self, mocked_provider):
        with self.assertRaises(ChallengeValidationError):
            generate_questions_for_completed_session(self.incomplete_session, count=5)

        mocked_provider.assert_not_called()

    def test_ai_response_requires_strict_json_with_questions(self):
        with self.assertRaises(ChallengeAIError):
            validate_ai_response('not json', self.completed_session)

        with self.assertRaises(ChallengeAIError):
            validate_ai_response(json.dumps({'items': []}), self.completed_session)

    def test_ai_response_requires_four_unique_options_and_valid_answer(self):
        duplicate_options = json.dumps({
            'questions': [{
                'question': 'What is Python?',
                'options': ['Language', 'Language', 'Snake', 'Tool'],
                'correct_answer': 'A',
            }]
        })
        bad_answer = json.dumps({
            'questions': [{
                'question': 'What is Python?',
                'options': ['Language', 'Snake', 'Tool', 'Framework'],
                'correct_answer': 'E',
            }]
        })

        with self.assertRaises(ChallengeAIError):
            validate_ai_response(duplicate_options, self.completed_session)
        with self.assertRaises(ChallengeAIError):
            validate_ai_response(bad_answer, self.completed_session)

    @override_settings(
        CHALLENGE_AI_PROVIDER='openai',
        CHALLENGE_AI_MODEL='mock-model',
        CHALLENGE_AI_API_KEY='mock-key',
    )
    @patch('connect.services.challenge_ai.call_ai_question_provider')
    def test_ai_generation_skips_duplicate_questions(self, mocked_provider):
        mocked_provider.return_value = self.ai_payload(5)

        first = generate_questions_for_completed_session(self.completed_session, count=5)
        second = generate_questions_for_completed_session(self.completed_session, count=5)

        self.assertEqual(len(first['created']), 5)
        self.assertEqual(len(second['created']), 0)
        self.assertEqual(len(second['skipped']), 5)
        self.assertEqual(ChallengeQuestionPool.objects.count(), 5)

    def test_session_content_includes_topics_and_completion_notes(self):
        DailySessionCompletion.objects.create(
            session=self.completed_session,
            faculty=self.staff,
            completion_date=date.today(),
            completed=True,
            notes='Explained variable assignment examples',
            topics_covered='Integers and strings',
        )

        content = extract_session_learning_content(self.completed_session)

        self.assertIn('Variables and types', content)
        self.assertIn('Explained variable assignment examples', content)
        self.assertIn('Integers and strings', content)

    @override_settings(
        CHALLENGE_AI_PROVIDER='openai',
        CHALLENGE_AI_MODEL='mock-model',
        CHALLENGE_AI_API_KEY='mock-key',
    )
    @patch('connect.services.challenge_ai.call_ai_question_provider')
    def test_generate_challenge_questions_api_is_staff_only(self, mocked_provider):
        mocked_provider.return_value = self.ai_payload(5)
        self.client.force_authenticate(user=self.student_user)

        denied = self.client.post(
            '/api/challenge/questions/generate/',
            {'session_id': self.completed_session.id, 'count': 5},
            format='json',
        )

        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(user=self.staff_user)
        allowed = self.client.post(
            '/api/challenge/questions/generate/',
            {'session_id': self.completed_session.id, 'count': 5},
            format='json',
        )

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()['created_count'], 5)
        self.assertNotIn('mock-key', str(allowed.json()))

    def test_material_access_requires_current_or_historical_batch(self):
        current_material = StudyMaterial.objects.create(
            batch=self.batch,
            uploaded_by=self.staff,
            title='Current batch material',
            file='materials/current.pdf',
        )
        old_material = StudyMaterial.objects.create(
            batch=self.other_batch,
            uploaded_by=self.staff,
            title='Other batch material',
            file='materials/other.pdf',
        )
        self.client.force_authenticate(user=self.student_user)
        before = self.client.get('/api/materials/')
        self.assertNotIn(old_material.id, [item['id'] for item in before.json()['results']])
        self.assertEqual(self.client.get(f'/api/materials/{old_material.id}/preview/').status_code, 403)
        ReassignedStudentRecord.objects.create(
            student=self.student,
            previous_trainer=self.staff,
            reassigned_trainer=self.staff,
            source_batch=self.other_batch,
            target_batch=self.batch,
            student_name='Student One',
            student_code='STU001',
            course_name='Python',
            source_batch_number='BAT002',
            target_batch_number='BAT001',
            previous_trainer_name='Mentor One',
            reassigned_trainer_name='Mentor One',
            reassigned_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/materials/')

        self.assertEqual(response.status_code, 200)
        material_ids = {item['id'] for item in response.json()['results']}
        self.assertIn(current_material.id, material_ids)
        self.assertIn(old_material.id, material_ids)

    def test_student_can_preview_an_assigned_material(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                material = StudyMaterial.objects.create(
                    batch=self.batch,
                    uploaded_by=self.staff,
                    title='Student notes',
                    file=SimpleUploadedFile('student-notes.txt', b'Python variables are used to store values.'),
                )
                self.client.force_authenticate(user=self.student_user)

                response = self.client.get(f'/api/materials/{material.id}/preview/')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Python variables are used to store values.', response.content)

    def test_admin_and_staff_quiz_management_are_separate(self):
        admin_user = User.objects.create_superuser(
            username='quiz-admin', email='quiz-admin@example.com', password='pass123'
        )
        admin_quiz = Quiz.objects.create(
            title='Global quiz', quiz_scope='admin_global', audience='both', is_published=True
        )
        staff_quiz = Quiz.objects.create(
            title='Batch quiz', quiz_scope='staff_batch', created_by=self.staff
        )

        self.client.force_authenticate(user=admin_user)
        admin_titles = {item['title'] for item in self.client.get('/api/quiz/').json()['results']}
        self.assertIn(admin_quiz.title, admin_titles)
        self.assertNotIn(staff_quiz.title, admin_titles)

        self.client.force_authenticate(user=self.staff_user)
        staff_titles = {item['title'] for item in self.client.get('/api/quiz/').json()['results']}
        self.assertIn(staff_quiz.title, staff_titles)
        self.assertNotIn(admin_quiz.title, staff_titles)

    def test_uploaded_question_bank_is_not_shown_as_full_practice_quiz(self):
        quiz = Quiz.objects.create(
            title='Skillset practice', quiz_scope='admin_global', audience='both', is_published=True
        )
        question = QuizQuestion.objects.create(
            quiz=quiz, question_number=1, question_text='Choose A',
            option_a='Correct', option_b='Wrong', correct_answer='A', marks=1,
        )
        for user in (None, self.student_user):
            if user:
                self.client.force_authenticate(user=user)
            else:
                self.client.force_authenticate(user=None)
            listing = self.client.get('/api/quiz/practice/')
            self.assertEqual(listing.status_code, 200)
            self.assertNotIn(quiz.id, [item['id'] for item in listing.json()['results']])

    def test_staff_quiz_can_be_assigned_to_multiple_batches(self):
        quiz = Quiz.objects.create(
            title='Multi batch quiz', quiz_scope='staff_batch', created_by=self.staff
        )
        QuizQuestion.objects.create(
            quiz=quiz,
            question_number=1,
            question_text='What is Python?',
            option_a='A language',
            option_b='A database',
            correct_answer='A',
        )
        self.client.force_authenticate(user=self.staff_user)

        response = self.client.post(
            f'/api/quiz/{quiz.id}/assign/',
            {'batch_ids': [self.batch.id, self.other_batch.id], 'batch_schedules': {
                str(batch.id): {'test_date': timezone.localdate().isoformat(), 'start_time': start, 'end_time': end}
                for batch, start, end in [(self.batch, '09:00', '10:00'), (self.other_batch, '14:00', '15:00')]
            }},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        quiz.refresh_from_db()
        self.assertTrue(quiz.is_published)
        self.assertSetEqual(
            set(quiz.assigned_batches.values_list('id', flat=True)),
            {self.batch.id, self.other_batch.id},
        )

    def test_student_sees_only_assigned_staff_quizzes(self):
        global_quiz = Quiz.objects.create(
            title='All students quiz', quiz_scope='admin_global', audience='students', is_published=True
        )
        global_quiz.assigned_batches.add(self.batch)
        assigned_quiz = Quiz.objects.create(
            title='Assigned batch quiz', quiz_scope='staff_batch', created_by=self.staff, is_published=True
        )
        assigned_quiz.assigned_batches.add(self.batch)
        global_question = QuizQuestion.objects.create(
            quiz=global_quiz, question_number=1, question_text='Skillset only?',
            option_a='Yes', option_b='No', correct_answer='A',
        )
        staff_question = QuizQuestion.objects.create(
            quiz=assigned_quiz, question_number=1, question_text='Staff quiz only?',
            option_a='Yes', option_b='No', correct_answer='A',
        )
        hidden_quiz = Quiz.objects.create(
            title='Other batch quiz', quiz_scope='staff_batch', created_by=self.staff, is_published=True
        )
        hidden_quiz.assigned_batches.add(self.other_batch)
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/quiz/student/')

        self.assertEqual(response.status_code, 200)
        titles = {item['title'] for item in response.json()['results']}
        self.assertNotIn(global_quiz.title, titles)
        self.assertIn(assigned_quiz.title, titles)
        self.assertNotIn(hidden_quiz.title, titles)
        legacy_titles = {item['title'] for item in self.client.get('/api/quiz/').json()['results']}
        self.assertNotIn(global_quiz.title, legacy_titles)
        self.assertIn(assigned_quiz.title, legacy_titles)
        self.assertEqual(self.client.post(f'/api/quiz/{global_quiz.id}/take/', {'answers': {}}, format='json').status_code, 404)
        from .skillset_stream import _question_ids
        self.assertIn(global_question.id, _question_ids())
        self.assertNotIn(staff_question.id, _question_ids())


class ParallelCourseWorkflowTests(TransactionTestCase):
    """Regression coverage for multi-batch students and shared course sessions."""

    def setUp(self):
        self.client = APIClient()
        # Keep every fixture independent when the reusable local test database
        # contains data from an interrupted prior run.
        fixture_suffix = uuid4().hex[:8]
        self.trainer_one_user = User.objects.create_user(f'parallel-trainer-1-{fixture_suffix}', password='pass123')
        self.trainer_two_user = User.objects.create_user(f'parallel-trainer-2-{fixture_suffix}', password='pass123')
        self.student_user = User.objects.create_user(f'parallel-student-{fixture_suffix}', password='pass123')
        self.trainer_one = Employee.objects.create(
            user=self.trainer_one_user, staff_id=f'PAR001-{fixture_suffix}', email=f'parallel-one-{fixture_suffix}@example.com',
            first_name='Parallel', last_name='One', mobile_no=9000000001,
            date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft',
            gender='Male', address='Coimbatore',
        )
        self.trainer_two = Employee.objects.create(
            user=self.trainer_two_user, staff_id=f'PAR002-{fixture_suffix}', email=f'parallel-two-{fixture_suffix}@example.com',
            first_name='Parallel', last_name='Two', mobile_no=9000000002,
            date_of_birth=date(1991, 1, 1), designation='mentor', branch='100ft',
            gender='Female', address='Coimbatore',
        )
        self.course = Courses.objects.create(
            course_name='Parallel Python', course_type='software', duration='2 months', fee=1000,
        )
        self.batch_one = Batches.objects.create(
            batch_number=f'PAR-B1-{fixture_suffix}', course_type='software', course_name=self.course,
            faculty=self.trainer_one, start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
            batch_timing='morning', branch='100ft',
        )
        self.batch_two = Batches.objects.create(
            batch_number=f'PAR-B2-{fixture_suffix}', course_type='software', course_name=self.course,
            faculty=self.trainer_two, start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
            batch_timing='evening', branch='100ft',
        )
        self.student = Students.objects.create(
            student_id=f'PAR-STU-{fixture_suffix}', email=f'parallel-student-{fixture_suffix}@example.com', first_name='Parallel',
            last_name='Student', mobile_no='9000000003', date_of_birth=date(2001, 1, 1),
            city='Coimbatore', state='Tamil Nadu', qualification='UG', course='Parallel Python',
            gender='Female', branch='100ft', user=self.student_user,
            assigned_staff=self.trainer_one, assigned_batch=self.batch_one,
        )
        enrollment = StudentCourseEnrollment.objects.create(
            student=self.student, course=self.course, enrolled_by=self.trainer_one_user,
        )
        for batch in (self.batch_one, self.batch_two):
            StudentBatchEnrollment.objects.create(
                student=self.student, batch=batch, course_enrollment=enrollment,
                assigned_by=self.trainer_one_user,
            )

    @patch('connect.api_views._push_batch_students')
    def test_material_pushes_only_when_newly_available(self, push):
        self.client.force_authenticate(user=self.trainer_one_user)
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            direct = self.client.post('/api/materials/upload/', {
                'title': 'Lesson notes', 'batch': self.batch_one.pk,
                'file': SimpleUploadedFile('notes.pdf', b'%PDF-1.4\n', content_type='application/pdf'),
            }, format='multipart')
            self.assertEqual(direct.status_code, 201, direct.data)
            self.assertEqual(push.call_args.args[0], self.batch_one)
            self.assertEqual(push.call_args.args[3], '/materials')

            push.reset_mock()
            uploaded = self.client.post('/api/material-library/upload/', {
                'title': 'Library notes',
                'file': SimpleUploadedFile('library.pdf', b'%PDF-1.4\n', content_type='application/pdf'),
            }, format='multipart')
            self.assertEqual(uploaded.status_code, 201, uploaded.data)
            push.assert_not_called()
            payload = {'material': uploaded.data['id'], 'batch_ids': [self.batch_one.pk]}
            assigned = self.client.post('/api/material-library/assign/', payload, format='json')
            self.assertEqual(assigned.status_code, 200, assigned.data)
            self.assertEqual(push.call_count, 1)
            self.assertEqual(push.call_args.args[0], self.batch_one)
            self.assertEqual(push.call_args.args[3], '/materials')
            self.assertEqual(self.client.post('/api/material-library/assign/', payload, format='json').status_code, 200)
            self.assertEqual(push.call_count, 1)

    def test_shared_daily_challenge_lifecycle(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from unittest.mock import patch

        url = '/api/daily-activity/'
        self.client.force_authenticate(user=self.trainer_one_user)
        created = self.client.post(url, {
            'title': 'Practice', 'category': 'Grammar',
            'file': SimpleUploadedFile('practice.csv', b'Questions,Option A,Option B,Option C,Option D,Correct Answer,Explaination\nChoose a verb,Run,Red,Blue,Ten,A,Run describes an action.'),
        }, format='multipart')
        self.assertEqual(created.status_code, 201, created.data)
        pk = created.data['id']
        self.client.force_authenticate(user=self.trainer_two_user)
        self.assertIn(pk, [c['id'] for c in self.client.get(url).data['challenges']])
        self.client.force_authenticate(user=self.student_user)
        detail = f'{url}{pk}/'
        inbox = url + 'inbox/'
        self.assertIn(pk, self.client.get(inbox).data['unread'])
        self.assertNotIn(pk, self.client.post(inbox, {'ids': [pk]}, format='json').data['unread'])
        self.assertNotIn(pk, self.client.get(inbox).data['unread'])
        self.assertEqual(self.client.get(detail).status_code, 403)
        self.assertEqual(self.client.get(url).data['streak'], 0)
        self.assertEqual(self.client.post(f'{detail}start/', {'duration_minutes': 10}).status_code, 200)
        self.assertEqual(set(self.client.get(detail).data['questions'][0]), {'question', 'options'})
        self.assertEqual(self.client.post(detail, {'answers': [0]}, format='json').status_code, 201)
        self.assertEqual(self.client.post(detail, {'answers': [1]}, format='json').status_code, 409)
        summary = self.client.get(url).data
        self.assertEqual((summary['streak'], summary['completed'], summary['results'][0]['score']), (1, 1, 1))
        self.assertEqual(self.client.get(detail).data['questions'][0]['selected'], 0)
        self.assertEqual(self.client.get(detail).data['questions'][0]['explanation'], 'Run describes an action.')
        from connect.models import DailyActivityChallenge
        first = DailyActivityChallenge.objects.get(pk=pk)
        second = DailyActivityChallenge.objects.create(title='Second challenge', category=first.category, uploader=first.uploader, questions=first.questions)
        self.assertEqual(self.client.post(f'{url}{second.pk}/start/', {'duration_minutes': 15}).status_code, 200)
        self.assertEqual(self.client.post(f'{url}{second.pk}/', {'answers': [1]}, format='json').status_code, 201)
        self.assertEqual(self.client.get(url).data['streak'], 2)
        self.client.force_authenticate(user=self.trainer_two_user)
        self.assertEqual(self.client.delete(detail).status_code, 403)
        self.client.force_authenticate(user=self.trainer_one_user)
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.client.force_authenticate(user=self.student_user)
        remaining = self.client.get(url).data
        self.assertNotIn(pk, [c['id'] for c in remaining['challenges']])
        self.assertIn(second.pk, [c['id'] for c in remaining['challenges']])
        self.assertEqual(remaining['streak'], 2)
        self.assertTrue(self.client.get(detail).data['completed'])
        self.assertEqual(self.client.post(detail, {'answers': [0]}, format='json').status_code, 404)
        later = timezone.localdate() + timedelta(days=30)
        with patch('connect.daily_activity.timezone.localdate', return_value=later):
            summary = self.client.get(url).data
            self.assertEqual(summary['streak'], 0)
            self.assertEqual(summary['history'][0]['days'], 2)

    def test_daily_challenge_duration_and_auto_completion(self):
        from connect.models import DailyActivityAttempt, DailyActivityChallenge, DailyActivityRun
        item = DailyActivityChallenge.objects.create(
            title='Timed practice', category='Aptitude', uploader=self.trainer_one,
            questions=[{'question': 'Choose A', 'options': ['A', 'B', 'C', 'D'], 'correct': 0, 'explanation': 'A is right.'}],
        )
        url = f'/api/daily-activity/{item.pk}/'
        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(self.client.post(url, {'answers': [0]}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url + 'start/', {'duration_minutes': 11}).status_code, 400)
        started = self.client.post(url + 'start/', {'duration_minutes': 10}).data
        self.assertEqual(self.client.post(url + 'start/', {'duration_minutes': 30}).data['deadline'], started['deadline'])
        self.assertEqual(DailyActivityRun.objects.get(student=self.student, challenge=item).duration_minutes, 10)
        self.assertEqual(self.client.patch(url, {'answers': [0]}, format='json').status_code, 200)
        self.assertNotIn('explanation', self.client.get(url).data['questions'][0])
        DailyActivityRun.objects.filter(student=self.student, challenge=item).update(deadline=timezone.now() - timedelta(seconds=1))
        summary = self.client.get('/api/daily-activity/').data
        self.assertEqual(summary['results'][0]['score'], 1)
        self.assertTrue(summary['results'][0]['auto_submitted'])
        self.assertEqual(summary['streak'], 0)
        self.assertEqual(DailyActivityAttempt.objects.filter(student=self.student, challenge=item).count(), 1)
        self.assertEqual(self.client.post(url, {'answers': [0]}, format='json').status_code, 409)
        self.assertEqual(self.client.get(url).data['questions'][0]['explanation'], 'A is right.')

    def test_daily_challenge_retake_keeps_results_without_extra_streak(self):
        from connect.models import DailyActivityAttempt, DailyActivityChallenge, DailyActivityRun
        item = DailyActivityChallenge.objects.create(
            title='Repeat practice', category='Grammar', uploader=self.trainer_one,
            questions=[{'question': 'Choose A', 'options': ['A', 'B', 'C', 'D'], 'correct': 0, 'explanation': 'A is right.'}],
        )
        url = f'/api/daily-activity/{item.pk}/'
        start = url + 'start/'
        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(self.client.post(start, {'duration_minutes': 10}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url, {'answers': [0]}, format='json').status_code, 201)
        first = DailyActivityAttempt.objects.get(student=self.student, challenge=item)
        self.assertEqual(self.client.post(start, {'duration_minutes': 15}, format='json').status_code, 409)
        self.assertEqual(self.client.post(start, {'duration_minutes': 15, 'retake': True}, format='json').status_code, 200)
        active = self.client.get(url).data
        self.assertFalse(active['completed'])
        self.assertEqual(active['attempt_number'], 2)
        self.assertEqual(self.client.get(url, {'attempt_id': first.pk}).data['questions'][0]['selected'], 0)
        self.assertEqual(self.client.post(url, {'answers': [1]}, format='json').status_code, 201)
        results = self.client.get('/api/daily-activity/').data
        self.assertEqual((results['streak'], results['completed']), (1, 1))
        self.assertEqual([result['score'] for result in results['results']], [0, 1])
        self.assertEqual([result['attempt_number'] for result in results['results']], [2, 1])
        self.assertEqual(DailyActivityAttempt.objects.filter(student=self.student, challenge=item).count(), 2)
        self.assertEqual(self.client.get(url, {'attempt_id': first.pk}).data['questions'][0]['selected'], 0)
        self.assertTrue(results['results'][0]['can_retake'])
        self.assertFalse(results['results'][1]['can_retake'])
        self.assertEqual(self.client.post(start, {'duration_minutes': 20, 'retake': True}, format='json').status_code, 200)
        DailyActivityRun.objects.filter(student=self.student, challenge=item).update(deadline=timezone.now() - timedelta(seconds=1))
        after_expiry = self.client.get('/api/daily-activity/').data
        self.assertEqual(after_expiry['streak'], 1)
        self.assertEqual(after_expiry['results'][0]['attempt_number'], 3)
        self.assertTrue(after_expiry['results'][0]['auto_submitted'])

    def test_student_sees_materials_from_every_active_batch(self):
        first = StudyMaterial.objects.create(
            batch=self.batch_one, uploaded_by=self.trainer_one, title='Morning notes', file='materials/morning.pdf',
        )
        second = StudyMaterial.objects.create(
            batch=self.batch_two, uploaded_by=self.trainer_two, title='Evening notes', file='materials/evening.pdf',
        )
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/materials/')

        self.assertEqual(response.status_code, 200)
        material_ids = {item['id'] for item in response.json()['results']}
        self.assertSetEqual(material_ids, {first.id, second.id})

    def test_student_sees_separately_uploaded_quizzes_from_every_parallel_batch(self):
        morning_quiz = Quiz.objects.create(
            title='Morning parallel quiz', quiz_scope='staff_batch',
            created_by=self.trainer_one, is_published=True,
        )
        morning_quiz.assigned_batches.add(self.batch_one)
        evening_quiz = Quiz.objects.create(
            title='Evening parallel quiz', quiz_scope='staff_batch',
            created_by=self.trainer_two, is_published=True,
        )
        evening_quiz.assigned_batches.add(self.batch_two)
        for quiz in (morning_quiz, evening_quiz):
            QuizQuestion.objects.create(
                quiz=quiz,
                question_number=1,
                question_text='Parallel quiz question?',
                option_a='Yes',
                option_b='No',
                correct_answer='A',
            )

        self.client.force_authenticate(user=self.student_user)
        response = self.client.get('/api/quiz/student/')

        self.assertEqual(response.status_code, 200)
        quiz_titles = {item['title'] for item in response.json()['results']}
        self.assertSetEqual(quiz_titles, {morning_quiz.title, evening_quiz.title})

    def test_download_restores_a_missing_legacy_material_file(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                material = StudyMaterial.objects.create(
                    batch=self.batch_one,
                    uploaded_by=self.trainer_one,
                    title='Legacy notes',
                    file=SimpleUploadedFile('legacy-notes.pdf', b'old file content'),
                )
                Path(material.file.path).unlink()
                restored_response = type('LegacyResponse', (), {
                    'raise_for_status': lambda self: None,
                    'iter_content': lambda self, chunk_size: [b'old file content'],
                })()
                self.client.force_authenticate(user=self.student_user)
                with patch('connect.api_views.requests.get', return_value=restored_response):
                    response = self.client.get(f'/api/materials/{material.id}/download/')
                    response_body = b''.join(response.streaming_content)
                    response.close()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response_body, b'old file content')

    def test_students_remain_single_device_but_staff_can_log_in_more_than_once(self):
        first_student_client = APIClient()
        second_student_client = APIClient()
        first = first_student_client.post('/api/auth/login/', {
            'username': self.student.email, 'password': 'pass123', 'user_type': 'student',
        }, format='json')
        second = second_student_client.post('/api/auth/login/', {
            'username': self.student.email, 'password': 'pass123', 'user_type': 'student',
        }, format='json')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)

        first_staff_client = APIClient()
        second_staff_client = APIClient()
        first_staff = first_staff_client.post('/api/auth/login/', {
            'username': self.trainer_one_user.username, 'password': 'pass123', 'user_type': 'employee',
        }, format='json')
        second_staff = second_staff_client.post('/api/auth/login/', {
            'username': self.trainer_one_user.username, 'password': 'pass123', 'user_type': 'employee',
        }, format='json')
        self.assertEqual(first_staff.status_code, 200)
        self.assertEqual(second_staff.status_code, 200)

    def test_completion_and_unmark_are_isolated_to_selected_batch(self):
        for branch in ('100ft', 'hopes'):
            with self.subTest(other_branch=branch):
                self.batch_two.branch = branch
                self.batch_two.save(update_fields=['branch'])
                number = 1 if branch == '100ft' else 2
                first = CourseSession.objects.create(batch=self.batch_one, session_number=number, title='Lesson')
                other = CourseSession.objects.create(batch=self.batch_two, session_number=number, title='Lesson')
                self.client.force_authenticate(user=self.trainer_one_user)
                response = self.client.post(f'/api/sessions/{first.id}/staff-complete/')
                self.assertEqual(response.status_code, 200, response.data)
                first.refresh_from_db()
                other.refresh_from_db()
                self.assertTrue(first.staff_completed)
                self.assertFalse(other.staff_completed)
                self.assertFalse(DailySessionCompletion.objects.filter(session=other).exists())
                self.assertFalse(Student_Session_Progress.objects.filter(session=other, staff_completed=True).exists())
                self.assertEqual(response.data['shared_batch_ids'], [self.batch_one.id])

                # Independently completed peer sessions and confirmations must survive an unmark.
                self.client.force_authenticate(user=self.trainer_two_user)
                self.assertEqual(self.client.post(f'/api/sessions/{other.id}/staff-complete/').status_code, 200)
                confirmed_at = timezone.now()
                Student_Session_Progress.objects.filter(student=self.student, session=other).update(
                    completed=True, completed_date=confirmed_at,
                    student_status='completed', student_confirmed_at=confirmed_at,
                )
                other.refresh_from_db()
                original_date = other.completed_date
                self.client.force_authenticate(user=self.trainer_one_user)
                self.assertEqual(self.client.post(f'/api/sessions/{first.id}/staff-unmark/').status_code, 200)
                first.refresh_from_db()
                other.refresh_from_db()
                self.assertFalse(first.staff_completed)
                self.assertTrue(other.staff_completed)
                self.assertEqual(other.completed_date, original_date)
                progress = Student_Session_Progress.objects.get(student=self.student, session=other)
                self.assertTrue(progress.completed)
                self.assertEqual(progress.student_confirmed_at, confirmed_at)
                self.assertEqual(self.client.post(f'/api/sessions/{other.id}/staff-unmark/').status_code, 403)

    def test_first_installment_accepts_advance_and_full_balance(self):
        from decimal import Decimal
        from .models import FeePaymentRequest
        self.trainer_one.designation = 'counselor'
        self.trainer_one.save(update_fields=['designation'])
        self.client.force_authenticate(user=self.trainer_one_user)
        for amount, remaining in [('800', '200'), ('1000', '0')]:
            with self.subTest(amount=amount):
                fee = FeePayment.objects.create(
                    student=self.student, batch=self.batch_one, total_fee=1000,
                    amount_paid=0, balance=1000, payment_plan='installments',
                    installment_1_amount=500, installment_2_amount=500,
                    installment_1_due_date=timezone.localdate(),
                    installment_2_due_date=timezone.localdate() + timedelta(days=1),
                )
                url = f'/api/fees/{fee.pk}/request/'
                self.assertEqual(self.client.post(url, {'amount': '1001', 'payment_mode': 'cash', 'installment_number': 1}, format='json').status_code, 400)
                response = self.client.post(url, {'amount': amount, 'payment_mode': 'cash', 'installment_number': 1}, format='json')
                self.assertEqual(response.status_code, 200, response.data)
                # Mimic the existing admin approval accounting.
                FeePaymentRequest.objects.filter(fee_payment=fee).update(status='approved', reviewed_at=timezone.now())
                fee.amount_paid = Decimal(amount)
                fee.save()
                result = self.client.get('/api/fees/').data['results']
                row = next(item for item in result if item['id'] == fee.pk)
                self.assertEqual(row['installments'][1]['amount'], float(remaining))
                self.assertEqual(row['next_installment'], 2 if remaining != '0' else None)

    @patch('connect.api_views.send_email_async')
    @patch('connect.api_views.queue_student_push')
    @patch('connect.api_views._queue_user_notification')
    @patch('connect.api_views._fee_bill_pdf_attachment', return_value={})
    @patch('connect.api_views._create_fee_bill_url', return_value='')
    def test_four_installment_approval_and_final_settlement(self, *mocks):
        from decimal import Decimal
        from .models import FeePaymentRequest
        self.trainer_one.designation = 'counselor'
        self.trainer_one.save(update_fields=['designation'])
        admin = User.objects.create_user('four-payment-admin', is_staff=True)
        fee = FeePayment.objects.create(
            student=self.student, batch=self.batch_one, total_fee=30000,
            registration_amount=3000, amount_paid=3000, balance=27000,
            payment_plan='installments', installment_1_amount=9000,
            installment_2_amount=9000, installment_3_amount=9000,
            **{f'installment_{n}_due_date': timezone.localdate() for n in (1, 2, 3)},
        )
        url = f'/api/fees/{fee.pk}/request/'
        self.client.force_authenticate(user=self.trainer_one_user)
        fee.installment_1_due_date = None
        fee.save(update_fields=['installment_1_due_date'])
        missing_date = self.client.post(url, {'amount': 5000, 'payment_mode': 'cash', 'installment_number': 1}, format='json')
        self.assertEqual(missing_date.status_code, 400)
        self.assertFalse(FeePaymentRequest.objects.filter(fee_payment=fee).exists())
        for number, expected, paid in [(1, 9000, 5000), (2, 13000, 12000), (3, 10000, 9000), (4, 1000, 1000)]:
            self.client.force_authenticate(user=self.trainer_one_user)
            row = next(r for r in self.client.get('/api/fees/').data['results'] if r['id'] == fee.pk)
            self.assertEqual(row['next_installment'], number)
            self.assertEqual(row['installments'][number - 1]['amount'], expected)
            chosen_due = timezone.localdate() + timedelta(days=-2 if number == 1 else number + 3)
            due_field = f'installment_{number}_due_date'
            if number > 1:
                self.assertIsNotNone(row['installments'][number - 1]['min_due_date'])
                too_early = self.client.post(url, {'amount': paid, 'payment_mode': 'cash', 'installment_number': number, due_field: str(timezone.localdate())}, format='json')
                self.assertEqual(too_early.status_code, 400)
            invalid = self.client.post(url, {'amount': paid, 'payment_mode': 'cash', 'installment_number': number, due_field: '2027-02-31'}, format='json')
            self.assertEqual(invalid.status_code, 400)
            if number == 4:
                self.assertEqual(self.client.post(url, {'amount': 1000, 'payment_mode': 'cash', 'installment_number': 4}, format='json').status_code, 400)
                self.assertEqual(self.client.post(url, {'amount': 999, 'payment_mode': 'cash', 'installment_number': 4, 'installment_4_due_date': str(timezone.localdate())}, format='json').status_code, 400)
            result = self.client.post(url, {'amount': paid, 'payment_mode': 'cash', 'installment_number': number, due_field: str(chosen_due)}, format='json')
            self.assertEqual(result.status_code, 200, result.data)
            fee.refresh_from_db()
            self.assertEqual(getattr(fee, due_field), chosen_due)
            next_result = self.client.post(url, {'amount': 1, 'payment_mode': 'cash', 'installment_number': number + 1}, format='json')
            self.assertEqual(next_result.status_code, 400)
            request_id = result.data['request_id']
            self.client.force_authenticate(user=admin)
            review = f'/api/fees/payment-requests/{request_id}/process/'
            self.assertEqual(self.client.post(review, {'action': 'approve'}, format='json').status_code, 200)
            self.assertEqual(self.client.post(review, {'action': 'approve'}, format='json').status_code, 400)
        fee.refresh_from_db()
        self.assertEqual(fee.amount_paid, Decimal('30000'))
        self.assertEqual(fee.balance, 0)
        self.assertTrue(fee.is_fully_paid)
        self.assertEqual(fee.installment_4_due_date, timezone.localdate() + timedelta(days=7))
        self.assertEqual(FeePaymentRequest.objects.filter(fee_payment=fee, status='approved').count(), 4)
        self.client.force_authenticate(user=self.trainer_one_user)
        self.assertEqual(self.client.post(url, {'amount': 1, 'payment_mode': 'cash', 'installment_number': 5}, format='json').status_code, 400)

    @patch('connect.api_views.send_email_async')
    @patch('connect.api_views._queue_user_notification')
    def test_custom_three_amounts_propagate_from_enrollment_to_fee_management(self, *mocks):
        from .api_views import _sync_student_course_enrollments
        from .serializers import StudentSerializer
        self.trainer_one.designation = 'counselor'
        self.trainer_one.save(update_fields=['designation'])
        self.client.force_authenticate(user=self.trainer_one_user)
        self.batch_one.batch_code = '10AM-SEP-TEST-TRAINER'
        self.batch_one.save(update_fields=['batch_code'])
        due = str(timezone.localdate())
        _sync_student_course_enrollments(self.student, [self.course.pk], self.trainer_one_user, fee_overrides={str(self.course.pk): {
            'course_fee': '31900', 'eligible_discount': '900', 'registration_amount': '954',
            'payment_plan': 'installments', 'installment_1_amount': '12000',
            'installment_2_amount': '9000', 'installment_3_amount': '9046',
            **{f'installment_{n}_due_date': due for n in (1, 2, 3)},
        }})
        response = self.client.post(f'/api/students/{self.student.student_id}/assign-staff/', {'batch_ids': [self.batch_one.pk]}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        fee = FeePayment.objects.get(student=self.student, batch=self.batch_one)
        self.assertEqual(fee.installment_3_amount, 9046)
        self.assertEqual(str(fee.installment_3_due_date), due)
        self.assertEqual(fee.amount_paid, 954)
        self.assertEqual(fee.balance, 30046)
        row = next(row for row in self.client.get('/api/fees/').data['results'] if row['id'] == fee.pk)
        self.assertEqual(row['batch_code'], '10AM-SEP-TEST-TRAINER')
        self.assertEqual(row['total_fee'], 31000)
        self.assertEqual(row['payable_fee'], 30046)
        self.assertEqual(row['amount_paid'], 954)
        self.assertEqual(row['balance'], 30046)
        self.assertEqual([row['installments'][i]['amount'] for i in range(4)], [12000, 9000, 9046, 0])
        self.assertEqual(StudentSerializer(self.student).data['enrolled_courses'][0]['installment_3_amount'], 9046)

    def test_due_date_saves_before_payment_and_survives_reopening(self):
        from decimal import Decimal
        from .models import FeePaymentRequest
        self.trainer_one.designation = 'counselor'
        self.trainer_one.save(update_fields=['designation'])
        self.client.force_authenticate(user=self.trainer_one_user)
        fee = FeePayment.objects.create(
            student=self.student, batch=self.batch_one, total_fee=30000, amount_paid=0, balance=30000,
            payment_plan='installments', installment_1_amount=10000, installment_2_amount=10000, installment_3_amount=10000,
        )
        url = f'/api/fees/{fee.pk}/installments/1/due-date/'
        due = timezone.localdate() - timedelta(days=2)
        self.assertEqual(self.client.patch(url, {'due_date': str(due)}, format='json').status_code, 200)
        fee.refresh_from_db()
        self.assertEqual(fee.installment_1_due_date, due)
        self.assertEqual((fee.total_fee, fee.amount_paid, fee.balance), (Decimal('30000'), Decimal('0'), Decimal('30000')))
        self.assertFalse(FeePaymentRequest.objects.filter(fee_payment=fee).exists())
        self.assertFalse(FeeTransaction.objects.filter(fee_payment=fee).exists())
        reopened = APIClient()
        reopened.force_authenticate(user=self.trainer_one_user)
        row = next(record for record in reopened.get('/api/fees/').json()['results'] if record['id'] == fee.pk)
        self.assertEqual(row['installments'][0]['due_date'], str(due))
        self.assertEqual(self.client.patch(url, {'due_date': 'invalid'}, format='json').status_code, 400)
        second_url = f'/api/fees/{fee.pk}/installments/2/due-date/'
        self.assertEqual(self.client.patch(second_url, {'due_date': str(due)}, format='json').status_code, 409)
        request = FeePaymentRequest.objects.create(student=self.student, fee_payment=fee, amount=10000, installment_number=1, status='pending')
        self.assertEqual(self.client.patch(url, {'due_date': str(timezone.localdate())}, format='json').status_code, 409)
        request.status = 'approved'
        request.reviewed_at = timezone.now()
        request.save()
        fee.amount_paid = 10000
        fee.save()
        self.assertEqual(self.client.patch(second_url, {'due_date': str(timezone.localdate())}, format='json').status_code, 400)
        next_due = timezone.localdate() + timedelta(days=1)
        self.assertEqual(self.client.patch(second_url, {'due_date': str(next_due)}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url, {'due_date': str(next_due)}, format='json').status_code, 409)
        fee.refresh_from_db()
        self.assertEqual(fee.installment_1_due_date, due)
        self.assertEqual(fee.installment_2_due_date, next_due)
        self.client.force_authenticate(user=self.trainer_two_user)
        self.assertEqual(self.client.patch(second_url, {'due_date': str(next_due)}, format='json').status_code, 403)
        self.client.force_authenticate(user=self.trainer_one_user)
        self.student.branch = 'hopes'
        self.student.save(update_fields=['branch'])
        self.assertEqual(self.client.patch(second_url, {'due_date': str(next_due)}, format='json').status_code, 404)

    def test_student_serializer_includes_saved_fee_plan(self):
        from .serializers import StudentSerializer
        enrollment = StudentCourseEnrollment.objects.get(student=self.student, course=self.course)
        enrollment.registration_amount = 100
        enrollment.actual_fee = 1000
        enrollment.payment_plan = 'installments'
        enrollment.installment_1_amount = 450
        enrollment.installment_2_amount = 450
        enrollment.installment_1_due_date = date(2027, 1, 1)
        enrollment.save()
        row = StudentSerializer(self.student).data['enrolled_courses'][0]
        self.assertEqual(row['registration_amount'], 100)
        self.assertEqual(row['payment_plan'], 'installments')
        self.assertEqual(row['installment_1_due_date'], date(2027, 1, 1))

    def test_two_day_assessment_clocks(self):
        from connect.models import AssessmentClock
        yesterday = timezone.localdate() - timedelta(days=1)
        today = timezone.localdate()
        test = QuizTest.objects.create(title='Timed test', test_type='technical', created_by=self.trainer_one)
        quiz = Quiz.objects.create(title='Timed quiz', quiz_scope='staff_batch', created_by=self.trainer_one)
        QuizQuestion.objects.create(quiz=quiz, question_number=1, question_text='Choose A', option_a='A', option_b='B', correct_answer='A')
        self.client.force_authenticate(user=self.trainer_one_user)
        payload = {'batch_ids':[self.batch_one.pk], 'batch_schedules':{str(self.batch_one.pk):{'test_date':today.isoformat(),'duration_minutes':25}}}
        self.assertEqual(self.client.post('/api/assigned-tests/', {**payload,'test':test.pk}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/assign/', payload, format='json').status_code, 200)
        AssignedTest.objects.filter(test=test).update(test_date=yesterday)
        quiz.refresh_from_db()
        quiz.batch_schedules[str(self.batch_one.pk)]['test_date'] = yesterday.isoformat()
        quiz.save(update_fields=['batch_schedules'])
        self.client.force_authenticate(user=self.student_user)
        for kind, item, submit in [('test', test, f'/api/tests/{test.pk}/take/'), ('quiz', quiz, f'/api/quiz/{quiz.pk}/take/')]:
            url = f'/api/assessments/{kind}/{item.pk}/start/'
            result = self.client.post(url)
            self.assertEqual(result.status_code, 200, result.data)
            self.assertLessEqual(result.data['seconds'], 25*60)
            self.assertEqual(self.client.post(url).data['deadline'], result.data['deadline'])
            AssessmentClock.objects.filter(student=self.student).update(deadline=timezone.now()-timedelta(seconds=1))
            self.assertEqual(self.client.post(url).status_code, 400)
            self.assertIn('expired', self.client.post(submit, {'answers':{}}, format='json').data['error'])
        AssessmentClock.objects.filter(student=self.student).update(deadline=timezone.now()-timedelta(seconds=20))
        self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/take/', {'answers':{}, 'auto_submitted':True}, format='json').status_code, 400)
        AssessmentClock.objects.filter(student=self.student).update(deadline=timezone.now()-timedelta(seconds=1))
        response = self.client.post(f'/api/quiz/{quiz.pk}/take/', {'answers':{}, 'auto_submitted':True}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/take/', {'answers':{}, 'auto_submitted':True}, format='json').status_code, 400)
        prior = yesterday - timedelta(days=1)
        assigned_long_ago = timezone.now() - timedelta(hours=49)
        AssignedTest.objects.filter(test=test).update(test_date=prior, assigned_date=assigned_long_ago)
        quiz.refresh_from_db()
        quiz.batch_schedules[str(self.batch_one.pk)]['test_date'] = prior.isoformat()
        quiz.batch_schedules[str(self.batch_one.pk)]['assigned_at'] = assigned_long_ago.isoformat()
        quiz.save(update_fields=['batch_schedules'])
        for kind,item in [('test',test),('quiz',quiz)]:
            self.assertEqual(self.client.post(f'/api/assessments/{kind}/{item.pk}/start/').status_code, 400)

    def test_assessment_window_expires_48_hours_after_assignment(self):
        from connect.api_views import _two_day_window
        assigned_at = timezone.now()
        start, end = _two_day_window(timezone.localdate(), assigned_at)
        self.assertEqual(start, assigned_at)
        self.assertEqual(end, assigned_at + timedelta(hours=48))
        self.assertLess(assigned_at + timedelta(hours=47, minutes=59), end)
        future_date = timezone.localdate() + timedelta(days=1)
        future_start, future_end = _two_day_window(future_date, assigned_at)
        self.assertEqual(timezone.localtime(future_start).date(), future_date)
        self.assertEqual(future_end - future_start, timedelta(hours=48))

    @patch('connect.api_views._push_batch_students')
    def test_modern_and_legacy_assessments_keep_full_48_hour_availability(self, push):
        assigned_at = timezone.now().replace(hour=18, minute=37, second=0, microsecond=0)
        day = timezone.localtime(assigned_at).date().isoformat()
        for modern in (True, False):
            with self.subTest(modern=modern):
                test = QuizTest.objects.create(title=f'48-hour test {modern}', test_type='technical', created_by=self.trainer_one)
                quiz = Quiz.objects.create(title=f'48-hour quiz {modern}', quiz_scope='staff_batch', created_by=self.trainer_one)
                QuizQuestion.objects.create(quiz=quiz, question_number=1, question_text='Choose A', option_a='A', option_b='B', correct_answer='A')
                schedule = {'test_date': day, **({'duration_minutes': 25} if modern else {'start_time': '09:00', 'end_time': '10:00'})}
                payload = {'batch_ids': [self.batch_one.pk], 'batch_schedules': {str(self.batch_one.pk): schedule}}
                self.client.force_authenticate(user=self.trainer_one_user)
                with patch('connect.api_views.timezone.now', return_value=assigned_at):
                    self.assertEqual(self.client.post('/api/assigned-tests/', {**payload, 'test': test.pk}, format='json').status_code, 200)
                    self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/assign/', payload, format='json').status_code, 200)
                assignment = AssignedTest.objects.get(test=test, batch=self.batch_one)
                quiz.refresh_from_db()
                self.assertEqual(assignment.assigned_date, assigned_at)
                self.assertEqual(quiz.batch_schedules[str(self.batch_one.pk)]['assigned_at'], assigned_at.isoformat())
                self.client.force_authenticate(user=self.student_user)
                for elapsed, test_status, quiz_status in [(timedelta(seconds=1), 'Active', 'available'), (timedelta(hours=47, minutes=59, seconds=59), 'Active', 'available'), (timedelta(hours=48), 'Expired', 'expired')]:
                    with patch('connect.api_views.timezone.now', return_value=assigned_at + elapsed):
                        test_row = next(row for row in self.client.get('/api/student-tests/').data if row['test_id'] == test.pk)
                        quiz_row = next(row for row in self.client.get('/api/quiz/student/').data['results'] if row['id'] == quiz.pk)
                        self.assertEqual(test_row['status'], test_status)
                        self.assertEqual(quiz_row['status'], quiz_status)
                        self.assertEqual(test_row['expires_at'], assigned_at + timedelta(hours=48))
                        self.assertEqual(quiz_row['batch_schedules'][str(self.batch_one.pk)]['expires_at'], assigned_at + timedelta(hours=48))
                        if modern:
                            for kind, item in [('test', test), ('quiz', quiz)]:
                                response = self.client.post(f'/api/assessments/{kind}/{item.pk}/start/')
                                # An existing attempt timer can expire before availability, but a fresh clock cannot.
                                if elapsed < timedelta(minutes=25):
                                    self.assertEqual(response.status_code, 200, response.data)
                                if elapsed >= timedelta(hours=48):
                                    self.assertEqual(response.status_code, 400)
                        if elapsed >= timedelta(hours=48):
                            self.assertEqual(self.client.post(f'/api/tests/{test.pk}/take/', {'answers': {}}, format='json').status_code, 400)
                            self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/take/', {'answers': {}}, format='json').status_code, 400)

    def test_legacy_assessments_can_be_submitted_after_original_short_window(self):
        assigned_at = timezone.now() - timedelta(hours=47, minutes=59)
        day = timezone.localtime(assigned_at).date()
        test = QuizTest.objects.create(title='Legacy technical', test_type='technical', created_by=self.trainer_one)
        assignment = AssignedTest.objects.create(test=test, batch=self.batch_one, test_date=day,
                                                 start_time='09:00', end_time='10:00')
        AssignedTest.objects.filter(pk=assignment.pk).update(assigned_date=assigned_at)
        quiz = Quiz.objects.create(title='Legacy staff quiz', quiz_scope='staff_batch', created_by=self.trainer_one,
                                  is_published=True, batch_schedules={str(self.batch_one.pk): {
                                      'test_date': day.isoformat(), 'start_time': '09:00', 'end_time': '10:00',
                                      'assigned_at': assigned_at.isoformat()}})
        quiz.assigned_batches.add(self.batch_one)
        QuizQuestion.objects.create(quiz=quiz, question_number=1, question_text='Choose A', option_a='A', option_b='B', correct_answer='A')
        self.client.force_authenticate(user=self.student_user)
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(f'/api/tests/{test.pk}/take/', {'submission_file': SimpleUploadedFile('answer.txt', b'Answer')}, format='multipart')
            self.assertEqual(response.status_code, 201, response.data)
        response = self.client.post(f'/api/quiz/{quiz.pk}/take/', {'answers': {}}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    @patch('connect.api_views._push_batch_students')
    def test_reopening_unchanged_assignment_does_not_extend_48_hour_expiry(self, push):
        original = timezone.now() - timedelta(hours=10)
        day = timezone.localdate().isoformat()
        test = QuizTest.objects.create(title='Stable assignment', created_by=self.trainer_one)
        quiz = Quiz.objects.create(title='Stable quiz', quiz_scope='staff_batch', created_by=self.trainer_one)
        QuizQuestion.objects.create(quiz=quiz, question_number=1, question_text='Choose A', option_a='A', option_b='B', correct_answer='A')
        payload = {'batch_ids': [self.batch_one.pk], 'batch_schedules': {str(self.batch_one.pk): {'test_date': day, 'duration_minutes': 25}}}
        self.client.force_authenticate(user=self.trainer_one_user)
        with patch('connect.api_views.timezone.now', return_value=original):
            self.client.post('/api/assigned-tests/', {**payload, 'test': test.pk}, format='json')
            self.client.post(f'/api/quiz/{quiz.pk}/assign/', payload, format='json')
        self.assertEqual(self.client.post('/api/assigned-tests/', {**payload, 'test': test.pk}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/assign/', payload, format='json').status_code, 200)
        quiz.refresh_from_db()
        self.assertEqual(AssignedTest.objects.get(test=test).assigned_date, original)
        self.assertEqual(quiz.batch_schedules[str(self.batch_one.pk)]['assigned_at'], original.isoformat())

    def test_logsheet_sync_keeps_completed_session_identity(self):
        from connect.api_views import sync_missing_sessions_from_logsheet
        completed = CourseSession.objects.create(
            batch=self.batch_one, session_number=1, title='Completed lesson',
            topics='Original topics', staff_completed=True,
        )
        parsed = [
            {'session_number': 1, 'title': 'Changed lesson', 'topics': 'Changed topics'},
            {'session_number': 2, 'title': 'New lesson', 'topics': 'New topics'},
        ]
        with patch('connect.api_views.extract_sessions_from_logsheet', return_value=parsed):
            self.assertEqual(sync_missing_sessions_from_logsheet(self.batch_one), 1)
        completed.refresh_from_db()
        self.assertEqual(completed.session_number, 1)
        self.assertEqual(completed.title, 'Completed lesson')
        self.assertTrue(completed.staff_completed)
        self.assertFalse(CourseSession.objects.get(batch=self.batch_one, session_number=2).staff_completed)

    def test_existing_expired_batch_does_not_block_new_test_and_quiz_assignments(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        tomorrow = timezone.localdate() + timedelta(days=1)
        new_batch = Batches.objects.create(
            batch_number=f'PAR-LATER-{uuid4().hex[:8]}', course_type='software',
            course_name=self.course, faculty=self.trainer_one,
            start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
            batch_timing='morning', branch='100ft',
        )
        test = QuizTest.objects.create(title='Reusable test', test_type='technical', created_by=self.trainer_one)
        quiz = Quiz.objects.create(title='Reusable quiz', quiz_scope='staff_batch', created_by=self.trainer_one)
        QuizQuestion.objects.create(
            quiz=quiz, question_number=1, question_text='Choose A',
            option_a='A', option_b='B', correct_answer='A',
        )
        self.client.force_authenticate(user=self.trainer_one_user)
        first_schedule = {str(self.batch_one.pk): {'test_date': timezone.localdate().isoformat(), 'duration_minutes': 25}}
        first = {'batch_ids': [self.batch_one.pk], 'batch_schedules': first_schedule}
        self.assertEqual(self.client.post('/api/assigned-tests/', {**first, 'test': test.pk}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/assign/', first, format='json').status_code, 200)
        AssignedTest.objects.filter(test=test, batch=self.batch_one).update(test_date=yesterday)
        quiz.refresh_from_db()
        quiz.batch_schedules[str(self.batch_one.pk)]['test_date'] = yesterday.isoformat()
        quiz.save(update_fields=['batch_schedules'])

        missing_new_date = {
            'test': test.pk, 'batch_ids': [self.batch_one.pk, new_batch.pk],
            'batch_schedules': {}, 'replace_assignments': True,
        }
        self.assertEqual(self.client.post('/api/assigned-tests/', missing_new_date, format='json').status_code, 400)

        later = {
            'batch_ids': [self.batch_one.pk, new_batch.pk],
            'batch_schedules': {str(new_batch.pk): {'test_date': tomorrow.isoformat(), 'duration_minutes': 40}},
        }
        test_response = self.client.post('/api/assigned-tests/', {**later, 'test': test.pk, 'replace_assignments': True}, format='json')
        self.assertEqual(test_response.status_code, 200, test_response.data)
        quiz_response = self.client.post(f'/api/quiz/{quiz.pk}/assign/', later, format='json')
        self.assertEqual(quiz_response.status_code, 200, quiz_response.data)
        self.assertEqual(AssignedTest.objects.get(test=test, batch=self.batch_one).test_date, yesterday)
        self.assertEqual(AssignedTest.objects.get(test=test, batch=new_batch).test_date, tomorrow)
        quiz.refresh_from_db()
        self.assertSetEqual(set(quiz.assigned_batches.values_list('id', flat=True)), {self.batch_one.pk, new_batch.pk})
        self.assertEqual(quiz.batch_schedules[str(self.batch_one.pk)]['test_date'], yesterday.isoformat())
        self.assertEqual(quiz.batch_schedules[str(new_batch.pk)]['test_date'], tomorrow.isoformat())

        full_schedules = {
            str(self.batch_one.pk): {'test_date': yesterday.isoformat(), 'duration_minutes': 25},
            str(new_batch.pk): {'test_date': tomorrow.isoformat(), 'duration_minutes': 40},
        }
        full = {'batch_ids': [self.batch_one.pk, new_batch.pk], 'batch_schedules': full_schedules}
        test_response = self.client.post('/api/assigned-tests/', {**full, 'test': test.pk, 'replace_assignments': True}, format='json')
        self.assertEqual(test_response.status_code, 200, test_response.data)
        quiz_response = self.client.post(f'/api/quiz/{quiz.pk}/assign/', full, format='json')
        self.assertEqual(quiz_response.status_code, 200, quiz_response.data)

        missing_new_schedule = {'batch_ids': [self.batch_one.pk, new_batch.pk], 'batch_schedules': {}}
        self.assertEqual(self.client.post('/api/assigned-tests/', {**missing_new_schedule, 'test': test.pk}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/quiz/{quiz.pk}/assign/', missing_new_schedule, format='json').status_code, 200)

    def test_new_quiz_assignment_preserves_legacy_batch_without_schedule(self):
        new_batch = Batches.objects.create(
            batch_number=f'LEGACY-LATER-{uuid4().hex[:8]}', course_type='software',
            course_name=self.course, faculty=self.trainer_one,
            start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
            batch_timing='morning', branch='100ft',
        )
        quiz = Quiz.objects.create(title='Legacy quiz', quiz_scope='staff_batch', created_by=self.trainer_one)
        QuizQuestion.objects.create(
            quiz=quiz, question_number=1, question_text='Choose A',
            option_a='A', option_b='B', correct_answer='A',
        )
        quiz.assigned_batches.add(self.batch_one)
        self.client.force_authenticate(user=self.trainer_one_user)
        response = self.client.post(f'/api/quiz/{quiz.pk}/assign/', {
            'batch_ids': [new_batch.pk],
            'batch_schedules': {str(new_batch.pk): {
                'test_date': (timezone.localdate() + timedelta(days=1)).isoformat(),
                'duration_minutes': 30,
            }},
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        quiz.refresh_from_db()
        self.assertSetEqual(set(quiz.assigned_batches.values_list('id', flat=True)), {self.batch_one.pk, new_batch.pk})
        self.assertNotIn(str(self.batch_one.pk), quiz.batch_schedules)
        self.assertIn(str(new_batch.pk), quiz.batch_schedules)

    def test_staff_can_sync_test_assignments_and_set_a_batch_window(self):
        test = QuizTest.objects.create(
            title='Scheduled technical test', test_type='technical',
            test_date=timezone.localdate(), created_by=self.trainer_one,
        )
        self.client.force_authenticate(user=self.trainer_one_user)

        assigned = self.client.post('/api/assigned-tests/', {
            'test': test.id,
            'batch_ids': [str(self.batch_one.id)],
            'test_date': timezone.localdate().isoformat(),
            'start_time': '10:00',
            'end_time': '11:30',
            'replace_assignments': True,
        }, format='json')

        self.assertEqual(assigned.status_code, 200)
        assignment = AssignedTest.objects.get(test=test, batch=self.batch_one)
        self.assertEqual(assignment.start_time.strftime('%H:%M'), '10:00')
        self.assertEqual(assignment.end_time.strftime('%H:%M'), '11:30')

        removed = self.client.post('/api/assigned-tests/', {
            'test': test.id,
            'batch_ids': [],
            'replace_assignments': True,
        }, format='json')
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(AssignedTest.objects.filter(test=test, batch=self.batch_one).exists())

    def test_opening_fee_list_never_cross_updates_parallel_course_fees(self):
        second_course = Courses.objects.create(
            course_name='Parallel Java', course_type='software', duration='2 months', fee=2200,
        )
        second_batch = Batches.objects.create(
            batch_number='PAR-JAVA', course_type='software', course_name=second_course,
            faculty=self.trainer_two, start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
            batch_timing='evening', branch='100ft',
        )
        java_enrollment = StudentCourseEnrollment.objects.create(
            student=self.student, course=second_course, course_fee=2200, actual_fee=2200,
            enrolled_by=self.trainer_one_user,
        )
        StudentBatchEnrollment.objects.create(
            student=self.student, batch=second_batch, course_enrollment=java_enrollment,
            assigned_by=self.trainer_one_user,
        )
        first_fee = FeePayment.objects.create(student=self.student, batch=self.batch_one, total_fee=1000, amount_paid=0, balance=1000)
        second_fee = FeePayment.objects.create(student=self.student, batch=second_batch, total_fee=2200, amount_paid=0, balance=2200)
        admin = User.objects.create_superuser(f'parallel-admin-{uuid4().hex[:8]}', 'admin@example.com', 'pass123')
        self.client.force_authenticate(user=admin)

        response = self.client.get('/api/fees/')

        self.assertEqual(response.status_code, 200)
        first_fee.refresh_from_db()
        second_fee.refresh_from_db()
        self.assertEqual(first_fee.total_fee, 1000)
        self.assertEqual(second_fee.total_fee, 2200)
class StaffWorkflowRegressionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.current_user = User.objects.create_user('current-trainer', password='pass123')
        self.previous_user = User.objects.create_user('previous-trainer', password='pass123')
        self.student_user = User.objects.create_user('workflow-student', password='pass123')
        self.current_staff = Employee.objects.create(
            user=self.current_user, staff_id='WORK001', email='current@example.com',
            first_name='Current', last_name='Trainer', mobile_no=9000000101,
            date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft',
            gender='Male', address='Coimbatore',
        )
        self.previous_staff = Employee.objects.create(
            user=self.previous_user, staff_id='WORK002', email='previous@example.com',
            first_name='Previous', last_name='Trainer', mobile_no=9000000102,
            date_of_birth=date(1991, 1, 1), designation='mentor', branch='100ft',
            gender='Female', address='Coimbatore',
        )
        self.course = Courses.objects.create(
            course_name='Workflow Course', course_type='software', duration='2 months', fee=1000,
        )
        self.batch = Batches.objects.create(
            batch_number='WORK-B1', course_type='software', course_name=self.course,
            faculty=self.current_staff, start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
            batch_timing='morning', branch='100ft',
        )
        self.student = Students.objects.create(
            student_id='WORK-STU-1', email='workflow@example.com', first_name='Workflow',
            last_name='Student', mobile_no='9000000103', date_of_birth=date(2001, 1, 1),
            city='Coimbatore', state='Tamil Nadu', qualification='UG', course='Workflow Course',
            gender='Female', branch='100ft', user=self.student_user,
            assigned_staff=self.current_staff, assigned_batch=self.batch,
        )

    @patch('connect.api_views.queue_student_push')
    @patch('connect.api_views.extract_sessions_from_logsheet', return_value=[])
    def test_reassigning_same_batch_preserves_student_confirmation(self, _extract, _push):
        session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Lesson')
        confirmed_at = timezone.now() - timedelta(days=3)
        progress = Student_Session_Progress.objects.create(
            student=self.student, session=session, completed=True, completed_date=confirmed_at,
            student_status='completed', student_confirmed_at=confirmed_at,
        )
        self.client.force_authenticate(user=self.current_user)
        response = self.client.post(
            f'/api/students/{self.student.student_id}/assign-staff/',
            {'batch_ids': [self.batch.id]}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        progress.refresh_from_db()
        self.assertTrue(progress.completed)
        self.assertEqual(progress.completed_date, confirmed_at)
        self.assertEqual(progress.student_confirmed_at, confirmed_at)

    @patch('connect.api_views.queue_student_push')
    def test_repeated_staff_completion_preserves_dates_and_student_confirmation(self, _push):
        session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Lesson')
        self.client.force_authenticate(user=self.current_user)
        url = f'/api/sessions/{session.id}/staff-complete/'
        self.assertEqual(self.client.post(url).status_code, 200)
        session.refresh_from_db()
        original_staff_date = session.completed_date
        self.client.force_authenticate(user=self.student_user)
        student_url = '/api/sessions/student-complete/'
        self.assertEqual(self.client.post(student_url, {'session_id': session.id}, format='json').status_code, 200)
        progress = Student_Session_Progress.objects.get(student=self.student, session=session)
        original_student_date = progress.completed_date
        self.client.force_authenticate(user=self.current_user)
        self.assertEqual(self.client.post(url).status_code, 200)
        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(self.client.post(student_url, {'session_id': session.id}, format='json').status_code, 200)
        session.refresh_from_db()
        progress.refresh_from_db()
        self.assertEqual(session.completed_date, original_staff_date)
        self.assertEqual(progress.completed_date, original_student_date)
        self.assertEqual(progress.student_status, 'completed')

    @patch('connect.api_views.queue_student_push')
    @patch('connect.api_views.extract_sessions_from_logsheet')
    def test_reading_logsheet_does_not_extract_or_change_manual_unmark(self, extract, _push):
        session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Lesson')
        self.client.force_authenticate(user=self.current_user)
        self.assertEqual(self.client.post(f'/api/sessions/{session.id}/staff-complete/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/sessions/{session.id}/staff-unmark/').status_code, 200)
        response = self.client.get(f'/api/batches/{self.batch.id}/sessions-logsheet/')
        self.assertEqual(response.status_code, 200)
        extract.assert_not_called()
        session.refresh_from_db()
        progress = Student_Session_Progress.objects.get(student=self.student, session=session)
        self.assertFalse(session.staff_completed)
        self.assertFalse(progress.staff_completed)

    def test_student_quiz_is_blocked_outside_scheduled_window(self):
        quiz = Quiz.objects.create(
            title='Scheduled quiz', batch=self.batch, quiz_scope='staff_batch',
            created_by=self.current_staff, is_published=True,
            start_date=timezone.now() + timedelta(hours=1),
            end_date=timezone.now() + timedelta(hours=2),
        )
        self.client.force_authenticate(user=self.student_user)
        listing = self.client.get('/api/quiz/student/')
        self.assertEqual(next(row for row in listing.data['results'] if row['id'] == quiz.id)['status'], 'upcoming')
        response = self.client.post(f'/api/quiz/{quiz.id}/take/', {'answers': {}}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_quiz_uses_only_the_students_assigned_batch_window(self):
        now = timezone.localtime()
        quiz = Quiz.objects.create(title='Batch timed quiz', batch=self.batch, created_by=self.current_staff, is_published=True,
            batch_schedules={str(self.batch.id): {'test_date': (now + timedelta(days=1)).date().isoformat(), 'start_time': '09:00', 'end_time': '10:00'},
                             '999999': {'test_date': now.date().isoformat(), 'start_time': '00:00', 'end_time': '23:59'}})
        self.client.force_authenticate(user=self.student_user)
        response = self.client.post(f'/api/quiz/{quiz.id}/take/', {'answers': {}}, format='json')
        self.assertEqual(response.status_code, 400)
        listing = self.client.get('/api/quiz/student/')
        row = next(item for item in listing.data['results'] if item['id'] == quiz.id)
        self.assertEqual(row['status'], 'upcoming')
        self.assertEqual(set(row['batch_schedules']), {str(self.batch.id)})

    def test_staff_batch_count_uses_trainer_session_records_only(self):
        session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Session one')
        Student_Session_Progress.objects.create(
            student=self.student, session=session, staff_completed=True, student_status='pending',
        )
        self.client.force_authenticate(user=self.current_user)

        response = self.client.get(f'/api/batches/{self.batch.id}/staff-detail-report/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['summary']['staff_completed_sessions'], 0)
        self.assertEqual(response.data['summary']['student_completed_sessions'], 0)

        session.staff_completed = True
        session.completed_date = timezone.now()
        session.completed_by = self.current_staff
        session.save(update_fields=['staff_completed', 'completed_date', 'completed_by'])
        response = self.client.get(f'/api/batches/{self.batch.id}/staff-detail-report/')
        self.assertEqual(response.data['summary']['staff_completed_sessions'], 1)

    def test_staff_batch_list_backfills_a_display_batch_code(self):
        self.assertFalse(self.batch.batch_code)
        self.client.force_authenticate(user=self.current_user)

        response = self.client.get('/api/batches/')

        self.assertEqual(response.status_code, 200)
        self.batch.refresh_from_db()
        self.assertTrue(self.batch.batch_code)
        row = next(item for item in response.data['results'] if item['id'] == self.batch.id)
        self.assertEqual(row['batch_code'], self.batch.batch_code)
        self.assertNotEqual(row['display_name'], self.batch.batch_number)

    def test_support_and_leave_are_visible_only_to_current_trainer(self):
        StudentSupportRequest.objects.create(student=self.student_user, message='Need help')
        StudentLeaveApplication.objects.create(
            student=self.student, assigned_staff=self.previous_staff, leave_type='casual',
            start_date=date(2026, 2, 1), end_date=date(2026, 2, 1), number_of_days=1,
            reason='Test leave', contact_info='9000000103', status='pending',
        )

        self.client.force_authenticate(user=self.current_user)
        support_response = self.client.get('/api/employee/student-support/')
        leave_response = self.client.get('/api/staff/student-leave/')

        self.assertEqual(support_response.status_code, 200)
        self.assertEqual(len(support_response.data['results']), 1)
        self.assertEqual(leave_response.status_code, 200)
        self.assertEqual(leave_response.data['results'], [])

    def test_material_library_month_summary_includes_uploads_and_assignments(self):
        material = StudyMaterial.objects.create(
            title='Monthly material', file='materials/monthly.pdf', uploaded_by=self.current_staff,
            is_library=True,
        )
        StudyMaterialAssignment.objects.create(
            material=material, batch=self.batch, assigned_by=self.current_staff,
        )
        self.client.force_authenticate(user=self.current_user)
        current_month = timezone.localdate().strftime('%Y-%m')

        response = self.client.get(f'/api/material-library/?month={current_month}')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['summary']['month_upload_count'], 1)
        self.assertEqual(response.data['summary']['month_assignment_count'], 1)
        self.assertEqual(response.data['summary']['overall_upload_count'], 1)
        self.assertEqual(response.data['summary']['overall_assignment_count'], 1)
        self.assertTrue(response.data['results'][0]['assigned_batches'][0]['assigned_at'])

    @patch('connect.api_views.queue_student_push')
    def test_current_trainer_can_resolve_student_support_request(self, push):
        request = StudentSupportRequest.objects.create(student=self.student_user, message='Need help')
        self.client.force_authenticate(user=self.current_user)

        response = self.client.patch(f'/api/employee/student-support/{request.id}/resolve/')

        self.assertEqual(response.status_code, 200)
        request.refresh_from_db()
        self.assertEqual(request.status, 'resolved')
        self.assertEqual(push.call_args.args[0], [self.student_user.id])
        self.assertEqual(push.call_args.args[3], '/support')
        self.assertEqual(self.client.patch(f'/api/employee/student-support/{request.id}/resolve/').status_code, 200)
        self.assertEqual(push.call_count, 1)

    @patch('connect.api_views.queue_student_push')
    def test_staff_doubt_reply_pushes_to_student(self, push):
        session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Lesson')
        progress = Student_Session_Progress.objects.create(student=self.student, session=session)
        self.client.force_authenticate(user=self.current_user)

        response = self.client.post(f'/api/doubts/{progress.id}/reply/', {'reply': 'Review the example.'})

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(push.call_args.args[0], [self.student_user.id])
        self.assertEqual(push.call_args.args[3], '/studentdesk')

    @patch('connect.api_views.queue_student_push')
    def test_admin_support_resolution_pushes_only_on_transition(self, push):
        admin = User.objects.create_superuser(username='support-admin', password='pass123')
        self.client.force_authenticate(user=admin)
        first = StudentSupportRequest.objects.create(student=self.student_user, message='First issue')
        second = StudentSupportRequest.objects.create(student=self.student_user, message='Second issue')

        first_url = f'/api/admin/student-support/{first.id}/update/'
        self.assertEqual(self.client.patch(first_url, {'status': 'resolved'}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(first_url, {'status': 'resolved'}, format='json').status_code, 200)
        second_url = f'/api/admin/support/{second.id}/update/'
        self.assertEqual(self.client.patch(second_url, {'type': 'student', 'status': 'resolved'}, format='json').status_code, 200)

        self.assertEqual(push.call_count, 2)
        for call in push.call_args_list:
            self.assertEqual(call.args[0], [self.student_user.id])
            self.assertEqual(call.args[3], '/support')

    @patch('connect.api_views.queue_student_push')
    def test_leave_decisions_notify_student_once_each(self, push):
        self.client.force_authenticate(user=self.current_user)
        for index, decision in enumerate(('approved', 'rejected'), start=1):
            leave = StudentLeaveApplication.objects.create(
                student=self.student, assigned_staff=self.current_staff, leave_type='casual',
                start_date=date(2026, 2, index), end_date=date(2026, 2, index),
                number_of_days=1, reason='Test leave', contact_info='9000000103',
            )
            url = f'/api/staff/student-leave/{leave.id}/process/'
            self.assertEqual(self.client.patch(url, {'status': decision}, format='json').status_code, 200)
            self.assertEqual(self.client.patch(url, {'status': decision}, format='json').status_code, 200)
        self.assertEqual(push.call_count, 2)
        for call in push.call_args_list:
            self.assertEqual(call.args[0], [self.student_user.id])
            self.assertEqual(call.args[3], '/leavehistory')

    @patch('connect.api_views.queue_student_push')
    @patch('connect.api_views.extract_sessions_from_logsheet', return_value=[])
    def test_new_batch_assignment_pushes_once(self, _extract, push):
        new_batch = Batches.objects.create(
            batch_number='WORK-B2', course_type='software', course_name=self.course,
            faculty=self.current_staff, start_date=self.batch.start_date,
            end_date=self.batch.end_date, batch_timing='evening', branch='100ft',
        )
        self.client.force_authenticate(user=self.current_user)
        url = f'/api/students/{self.student.student_id}/assign-staff/'
        payload = {'batch_ids': [new_batch.id]}

        first = self.client.post(url, payload, format='json')
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(push.call_args.args[0], [self.student_user.id])
        self.assertEqual(push.call_args.args[3], '/home')
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 200)
        self.assertEqual(push.call_count, 1)

    def test_student_completion_does_not_auto_complete_trainer_session(self):
        session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Completed legacy session')
        Student_Session_Progress.objects.create(
            student=self.student,
            session=session,
            staff_completed=False,
            completed=True,
            student_status='completed',
        )
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/sessions/student/')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['results'][0]['staff_completed'])
        self.assertEqual(response.data['results'][0]['student_status'], 'completed')

    def test_staff_completion_displays_pending_without_rewriting_student_rows(self):
        session = CourseSession.objects.create(
            batch=self.batch,
            session_number=1,
            title='Trainer completed lesson',
            staff_completed=True,
            completed_date=timezone.now(),
            completed_by=self.current_staff,
        )
        Student_Session_Progress.objects.create(
            student=self.student,
            session=session,
            staff_completed=False,
            student_status='not_started',
        )
        StudentSessionStatus.objects.create(
            student=self.student,
            session=session,
            staff_completed=False,
            student_status='not_started',
        )
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get('/api/sessions/student/')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['results'][0]['staff_completed'])
        self.assertEqual(response.data['results'][0]['student_status'], 'pending')
        self.assertFalse(Student_Session_Progress.objects.get(student=self.student, session=session).staff_completed)
        self.assertFalse(StudentSessionStatus.objects.get(student=self.student, session=session).staff_completed)

    @patch('connect.api_views.queue_student_push')
    def test_reassignment_keeps_one_student_batch_and_carries_trainer_logsheet(self, push):
        counselor_user = User.objects.create_user('workflow-counselor', password='pass123')
        counselor = Employee.objects.create(
            user=counselor_user, staff_id='WORK003', email='counselor@example.com',
            first_name='Course', last_name='Counselor', mobile_no=9000000104,
            date_of_birth=date(1992, 1, 1), designation='counselor', branch='100ft',
            gender='Female', address='Coimbatore',
        )
        self.batch.faculty = self.previous_staff
        self.batch.save(update_fields=['faculty'])
        target_batch = Batches.objects.create(
            batch_number='WORK-B2', course_type='software', course_name=self.course,
            faculty=self.current_staff, start_date=self.batch.start_date, end_date=self.batch.end_date,
            batch_timing='evening', branch='100ft',
        )
        course_enrollment = StudentCourseEnrollment.objects.create(student=self.student, course=self.course)
        StudentBatchEnrollment.objects.create(
            student=self.student, batch=self.batch, course_enrollment=course_enrollment,
        )
        source_session = CourseSession.objects.create(
            batch=self.batch, session_number=1, title='Transferred lesson', staff_completed=True,
            completed_date=timezone.now(), completed_by=self.previous_staff,
        )
        CourseSession.objects.create(batch=target_batch, session_number=1, title='Transferred lesson')
        Student_Session_Progress.objects.create(
            student=self.student, session=source_session, staff_completed=True,
            staff_completed_at=timezone.now(), student_status='pending',
        )
        completion_request = SessionCompletionRequest.objects.create(
            student=self.student, batch=self.batch, trainer=self.previous_staff, counselor=counselor,
            topics_covered='Transferred lesson', sessions_completed=0, total_sessions=1,
        )

        self.client.force_authenticate(user=self.previous_user)
        pending_students = self.client.get(f'/api/batches/{self.batch.id}/students/?include_reassigned=true')
        self.assertEqual(pending_students.status_code, 200)
        self.assertEqual(pending_students.data[0]['batch_status'], 'active')
        self.assertTrue(pending_students.data[0]['reassignment_pending'])

        self.client.force_authenticate(user=counselor_user)
        response = self.client.post(
            f'/api/counselor/requests/{completion_request.id}/reassign/',
            {
                'target_counselor_id': counselor.id,
                'new_trainer_id': self.current_staff.id,
                'batch_mode': 'existing',
                'batch_id': target_batch.id,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(push.call_args.args[0], [self.student_user.id])
        self.assertEqual(push.call_args.args[3], '/home')
        self.assertFalse(StudentBatchEnrollment.objects.get(student=self.student, batch=self.batch).is_active)
        self.assertTrue(StudentBatchEnrollment.objects.get(student=self.student, batch=target_batch).is_active)
        target_session = CourseSession.objects.get(batch=target_batch, session_number=1)
        self.assertTrue(target_session.staff_completed)
        self.assertEqual(target_session.completed_by, self.previous_staff)

        self.client.force_authenticate(user=self.previous_user)
        active_batches = self.client.get('/api/batches/')
        self.assertIn(self.batch.id, [row['id'] for row in active_batches.data['results']])
        previous_batches = self.client.get('/api/batches/?access=previous')
        self.assertNotIn(self.batch.id, [row['id'] for row in previous_batches.data['results']])
        logsheet = self.client.get(f'/api/batches/{self.batch.id}/sessions-logsheet/')
        self.assertTrue(logsheet.data['can_update_logsheet'])
        historical_students = self.client.get(f'/api/batches/{self.batch.id}/students/?include_reassigned=true')
        self.assertEqual(historical_students.status_code, 200)
        self.assertEqual(historical_students.data[0]['batch_status'], 'reassigned')
        active_students = self.client.get(f'/api/batches/{self.batch.id}/students/')
        self.assertEqual(active_students.data, [])

        self.client.force_authenticate(user=self.student_user)
        from .api_views import _student_current_content_batches
        self.assertEqual({batch.id for batch in _student_current_content_batches(self.student)}, {self.batch.id, target_batch.id})
        batches_response = self.client.get('/api/student/batches/')
        self.assertEqual(batches_response.status_code, 200)
        self.assertEqual([item['id'] for item in batches_response.data['results']], [target_batch.id])
        self.assertEqual(batches_response.data['results'][0]['previous_trainer_completed_sessions'], 1)

        test = QuizTest.objects.create(title='Reassigned assessment', test_type='technical', creation_method='manual', course=self.course, created_by=self.previous_staff)
        assignment = AssignedTest.objects.create(test=test, batch=target_batch)
        result = TestResult.objects.create(student=self.student, test=test, assignment=assignment, score=0, total_questions=0, percentage=0)
        self.client.force_authenticate(user=self.current_user)
        staff_results = self.client.get('/api/staff/test-results/')
        self.assertIn(result.id, [row['id'] for row in staff_results.data])
        marked = self.client.patch(f'/api/staff/test-results/{result.id}/mark/', {'mark': 75, 'max_marks': 100}, format='json')
        self.assertEqual(marked.status_code, 200, marked.data)
        result.refresh_from_db()
        self.assertEqual(result.manual_mark, 75)

    def test_daily_completion_audit_does_not_auto_complete_a_session(self):
        """Activity audit rows must never tick a trainer's logsheet session."""
        session = CourseSession.objects.create(
            batch=self.batch,
            session_number=1,
            title='Audit-only trainer completion',
            staff_completed=False,
        )
        Student_Session_Progress.objects.create(
            student=self.student,
            session=session,
            staff_completed=False,
            student_status='not_started',
        )
        StudentSessionStatus.objects.create(
            student=self.student,
            session=session,
            staff_completed=False,
            student_status='pending',
        )
        completed_at = timezone.now() - timedelta(days=1)
        DailySessionCompletion.objects.create(
            session=session,
            faculty=self.current_staff,
            completion_date=completed_at.date(),
            completed=True,
            completed_at=completed_at,
        )

        self.client.force_authenticate(user=self.student_user)
        response = self.client.get('/api/sessions/student/')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['results'][0]['staff_completed'])
        self.assertEqual(response.data['results'][0]['student_status'], 'not_started')

        # Opening staff batch details and the student's batch list must also
        # remain read-only for trainer completion state.
        self.client.force_authenticate(user=self.current_user)
        staff_response = self.client.get(f'/api/batches/{self.batch.id}/sessions-logsheet/')
        self.assertEqual(staff_response.status_code, 200)
        self.assertFalse(staff_response.data['sessions'][0]['staff_completed'])

        self.client.force_authenticate(user=self.student_user)
        batches_response = self.client.get('/api/student/batches/')
        self.assertEqual(batches_response.status_code, 200)
        session.refresh_from_db()
        self.assertFalse(session.staff_completed)
        self.assertIsNone(session.completed_by)
        self.assertFalse(Student_Session_Progress.objects.get(student=self.student, session=session).staff_completed)
        self.assertFalse(StudentSessionStatus.objects.get(student=self.student, session=session).staff_completed)

    def test_batch_ending_reminder_is_created_once_from_ten_days_before_end(self):
        self.batch.end_date = timezone.localdate() + timedelta(days=10)
        self.batch.save(update_fields=['end_date'])

        first_sent = _send_batch_duration_notifications(
            self.batch, self.current_staff, self.current_user, timezone.localdate()
        )
        second_sent = _send_batch_duration_notifications(
            self.batch, self.current_staff, self.current_user, timezone.localdate()
        )

        self.assertEqual(first_sent, 1)
        self.assertEqual(second_sent, 0)
        self.assertEqual(SessionNotification.objects.filter(
            to_user=self.current_user,
            notification_type='batch_ending_soon',
        ).count(), 1)


class StudentCompletionReportTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.student_user = User.objects.create_user(username='report.student@example.com', password='pass123')
        self.other_user = User.objects.create_user(username='other.student@example.com', password='pass123')
        staff_user = User.objects.create_user(username='report.trainer@example.com', password='pass123')
        self.trainer = Employee.objects.create(
            user=staff_user, staff_id='RPT001', email='report.trainer@example.com',
            first_name='Report', last_name='Trainer', mobile_no='9000000001',
            date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft', gender='Male', address='Coimbatore',
        )
        course = Courses.objects.create(course_name='Report Course', course_type='software', duration='1 month', fee=1200)
        self.batch = Batches.objects.create(
            batch_number='RPT-BATCH', course_type='software', course_name=course, faculty=self.trainer,
            start_date=date(2026, 1, 1), end_date=date(2026, 2, 1), batch_timing='Morning', branch='100ft',
        )
        self.student = Students.objects.create(
            student_id='RPT-STU-1', email='report.student@example.com', first_name='Report', last_name='Student',
            mobile_no='9000000002', date_of_birth=date(2000, 1, 1), city='Coimbatore', state='Tamil Nadu',
            qualification='Graduate', course='Report Course', gender='Female', branch='100ft', user=self.student_user,
        )
        self.completed = CompletedStudent.objects.create(
            original_student_id=str(self.student.id), student_id=self.student.student_id, email=self.student.email,
            first_name=self.student.first_name, last_name=self.student.last_name, mobile_no=self.student.mobile_no,
            date_of_birth=self.student.date_of_birth, city=self.student.city, state=self.student.state,
            qualification=self.student.qualification, course='Report Course', gender=self.student.gender, branch='100ft',
            batch_number=self.batch.batch_number, batch_id=str(self.batch.id), batch_start_date=self.batch.start_date,
            batch_end_date=self.batch.end_date, faculty_name='Report Trainer', course_name='Report Course',
            completed_sessions_count=1, total_sessions_count=1, graduated_from_trainer=self.trainer,
        )
        self.session = CourseSession.objects.create(
            batch=self.batch, session_number=1, title='Report Session', staff_completed=True, completed_date=timezone.now(),
            completed_by=self.trainer,
        )
        Student_Session_Progress.objects.create(
            student=self.student, session=self.session, staff_completed=True, completed=True,
            student_status='completed', staff_completed_at=timezone.now(), student_confirmed_at=timezone.now(),
        )
        self.fee = FeePayment.objects.create(student=self.student, batch=self.batch, total_fee=1200, amount_paid=700, balance=500)
        FeeTransaction.objects.create(fee_payment=self.fee, amount=300, payment_mode='upi', notes='First installment')
        FeeTransaction.objects.create(fee_payment=self.fee, amount=400, payment_mode='cash', notes='Second installment')

    def test_completion_fee_report_includes_registration_discount_schedule_and_dates(self):
        from decimal import Decimal
        from datetime import datetime
        from io import BytesIO
        from PyPDF2 import PdfReader
        from .api_views import _completion_report_payload
        from .models import FeePaymentRequest
        created = timezone.make_aware(datetime(2026, 5, 1, 12))
        Students.objects.filter(pk=self.student.pk).update(created_at=created)
        self.student.refresh_from_db()
        enrollment = StudentCourseEnrollment.objects.create(
            student=self.student, course=self.batch.course_name,
            course_fee=1500, eligible_discount=300, actual_fee=1200,
        )
        StudentBatchEnrollment.objects.create(student=self.student, batch=self.batch, course_enrollment=enrollment)
        self.fee.registration_amount = Decimal('100')
        self.fee.payment_plan = 'installments'
        self.fee.installment_1_amount = Decimal('400')
        self.fee.installment_2_amount = Decimal('400')
        self.fee.installment_3_amount = Decimal('300')
        for number in (1, 2, 3):
            setattr(self.fee, f'installment_{number}_due_date', date(2026, 5, number + 1))
        self.fee.save()
        FeePaymentRequest.objects.create(
            student=self.student, fee_payment=self.fee, amount=600, installment_number=1,
            status='approved', reviewed_at=timezone.make_aware(datetime(2026, 5, 3, 12)),
        )
        report = _completion_report_payload(self.completed, snapshot=False)
        record = report['fees']['records'][0]
        self.assertEqual(record['discount_amount'], 300)
        self.assertEqual(record['course_fee'], 1500)
        self.assertEqual(record['registration_amount'], 100)
        self.assertEqual(record['registration_date'], '01/05/2026')
        self.assertEqual(record['payment_plan_label'], 'Installments')
        self.assertEqual(record['schedule'][0]['due_date'], '02/05/2026')
        self.assertEqual(record['schedule'][0]['payment_dates'], ['03/05/2026'])
        self.assertEqual(record['schedule'][0]['paid_amount'], 600)
        self.assertEqual(record['schedule'][3]['status'], 'reserved')
        self.assertEqual(len(record['transactions']), 2)
        self.client.force_authenticate(user=self.student_user)
        response = self.client.get(f'/api/student/completion-report/download/?report_id={self.completed.pk}')
        self.assertEqual(response.status_code, 200)
        content = '\n'.join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)
        for text in ('Discount Amount', 'Registration Fee', '01/05/2026', 'Payment date', 'Amount paid', 'Notes'):
            self.assertIn(text.casefold(), content.casefold())
        self.assertNotIn('Scheduled', content)
        self.assertNotIn('Payment recorded', content)

    def test_old_completion_snapshot_gains_fee_details_without_rewriting_history(self):
        from copy import deepcopy
        from .api_views import _completion_report_payload
        saved = {'sessions': [{'title': 'Frozen lesson'}], 'fees': {'amount_paid': 123, 'payment_history': []}}
        self.completed.report_snapshot = deepcopy(saved)
        self.completed.save(update_fields=['report_snapshot'])
        report = _completion_report_payload(self.completed)
        self.assertEqual(report['sessions'], saved['sessions'])
        self.assertEqual(report['fees']['amount_paid'], 123)
        self.assertEqual(len(report['fees']['records']), 1)
        self.completed.refresh_from_db()
        self.assertEqual(self.completed.report_snapshot, saved)

    def test_fee_report_does_not_invent_missing_legacy_discount_or_payment_date(self):
        from .api_views import _completion_report_payload
        self.fee.amount_paid = 800
        self.fee.save()
        report = _completion_report_payload(self.completed, snapshot=False)
        record = report['fees']['records'][0]
        self.assertIsNone(record['discount_amount'])
        self.assertIsNone(record['course_fee'])
        legacy = next(payment for payment in report['fees']['payment_history'] if payment['payment_mode'] == 'Recorded Payment')
        self.assertEqual(legacy['paid_at'], '')

    def test_missing_historical_batch_does_not_use_other_fee_records(self):
        from .completion_fees import completion_fee_records
        self.completed.batch_number = 'REMOVED-BATCH'
        self.assertEqual(completion_fee_records(self.student, completed=self.completed), [])

    def test_full_payment_report_lists_one_due_date(self):
        from .completion_fees import completion_fee_records
        self.fee.payment_plan = 'full'
        self.fee.installment_1_amount = 1200
        self.fee.installment_1_due_date = date(2026, 6, 1)
        self.fee.save()
        record = completion_fee_records(self.student, self.batch)[0]
        self.assertEqual(record['payment_plan_label'], 'Full payment')
        self.assertEqual(len(record['schedule']), 1)
        self.assertEqual(record['schedule'][0]['due_date'], '01/06/2026')

    @patch('connect.api_views.queue_student_push')
    def test_certificate_publish_notifies_owner_once(self, push):
        from .models import Employee
        admin = User.objects.create_superuser(username='certificate-admin', password='pass123')
        counselor_user = User.objects.create_user(username='certificate-counselor', password='pass123')
        counselor = Employee.objects.create(
            user=counselor_user, staff_id='CERT-COUNSELOR', email='certificate-counselor@example.com',
            first_name='Certificate', last_name='Counselor', mobile_no='9000000011',
            date_of_birth=date(1990, 1, 1), designation='counselor', branch='100ft',
        )
        self.client.force_authenticate(user=admin)
        url = f'/api/completed-students/{self.completed.id}/certificate/publish/'
        request_url = f'/api/completed-students/{self.completed.id}/certificate/request/'
        checks = {'payments_completed': True, 'sessions_completed': True, 'assessments_completed': True}

        self.client.force_authenticate(user=counselor_user)
        self.assertEqual(self.client.post(request_url, checks, format='json').status_code, 201)
        self.client.force_authenticate(user=admin)
        first = self.client.post(url, checks, format='json')
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(set(push.call_args.args[0]), {self.student_user.id})
        self.assertEqual(push.call_args.args[3], '/course-documents')
        self.assertEqual(push.call_args.args[4], {'mode': 'certificates'})
        self.assertEqual(self.client.post(url, checks, format='json').status_code, 200)
        self.assertEqual(push.call_count, 1)

    def test_student_can_only_access_own_detailed_completion_report(self):
        self.client.force_authenticate(user=self.student_user)
        response = self.client.get('/api/student/completion-report/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['results']), 1)
        report = response.data['results'][0]
        self.assertEqual(report['course_batch']['batch_id'], 'RPT-BATCH')
        self.assertEqual(report['sessions'][0]['title'], 'Report Session')
        self.assertTrue(report['sessions'][0]['trainer_completed'])
        self.assertTrue(report['sessions'][0]['student_completed'])
        self.assertEqual(report['fees']['pending_balance'], 500.0)
        self.assertEqual(len(report['fees']['payment_history']), 2)
        self.assertEqual(report['fees']['payment_history'][0]['balance_after_payment'], 500.0)
        self.assertEqual(report['fees']['payment_history'][1]['balance_after_payment'], 900.0)

        pdf_response = self.client.get(f'/api/student/completion-report/download/?report_id={self.completed.id}')
        self.assertEqual(pdf_response.status_code, 200)
        self.assertEqual(pdf_response['Content-Type'], 'application/pdf')

        self.client.force_authenticate(user=self.other_user)
        other_response = self.client.get('/api/student/completion-report/')
        self.assertEqual(other_response.status_code, 403)

    def test_active_course_report_is_visible_but_has_no_pdf_download(self):
        active_course = Courses.objects.create(course_name='Active Course', course_type='software', duration='1 month', fee=900)
        active_batch = Batches.objects.create(
            batch_number='ACTIVE-RPT-BATCH', course_type='software', course_name=active_course, faculty=self.trainer,
            start_date=date(2026, 3, 1), end_date=date(2026, 4, 1), batch_timing='Morning', branch='100ft',
        )
        StudentBatchEnrollment.objects.create(student=self.student, batch=active_batch, is_active=True)
        CourseSession.objects.create(batch=active_batch, session_number=1, title='Active Session')

        self.client.force_authenticate(user=self.student_user)
        response = self.client.get('/api/student/completion-report/')

        self.assertEqual(response.status_code, 200)
        active_report = next(item for item in response.data['results'] if item['id'] == f'active-{active_batch.id}')
        self.assertFalse(active_report['is_completed'])
        self.assertEqual(active_report['course_batch']['course_name'], 'Active Course')

    def test_technical_test_accepts_answer_file_submission(self):
        StudentBatchEnrollment.objects.create(student=self.student, batch=self.batch, is_active=True)
        test = QuizTest.objects.create(
            title='Technical File Submission', test_type='technical', creation_method='manual',
            course=self.batch.course_name, created_by=self.trainer,
        )
        AssignedTest.objects.create(test=test, batch=self.batch)
        self.client.force_authenticate(user=self.student_user)
        answer = SimpleUploadedFile('answer.py', b'print("done")', content_type='text/x-python')
        response = self.client.post(f'/api/tests/{test.id}/take/', {'submission_file': answer}, format='multipart')

        self.assertEqual(response.status_code, 201)
        self.assertTrue(TestResult.objects.filter(student=self.student, test=test, submission_file__isnull=False).exists())

    def test_reassigned_test_allows_new_attempt_without_deleting_previous_result(self):
        StudentBatchEnrollment.objects.create(student=self.student, batch=self.batch, is_active=True)
        test = QuizTest.objects.create(
            title='Retest', test_type='technical', creation_method='manual',
            course=self.batch.course_name, created_by=self.trainer,
        )
        assignment = AssignedTest.objects.create(test=test, batch=self.batch)
        self.client.force_authenticate(user=self.student_user)
        first = self.client.post(f'/api/tests/{test.id}/take/', {
            'submission_file': SimpleUploadedFile('first.sql', b'select 1;')
        }, format='multipart')
        self.assertEqual(first.status_code, 201, first.data)
        assignment.delete()
        AssignedTest.objects.create(test=test, batch=self.batch)
        available = self.client.get('/api/student-tests/')
        self.assertFalse(next(row for row in available.data if row['test_id'] == test.id)['has_submission'])
        second = self.client.post(f'/api/tests/{test.id}/take/', {
            'submission_file': SimpleUploadedFile('second.sql', b'select 2;')
        }, format='multipart')
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(TestResult.objects.filter(student=self.student, test=test).count(), 2)
        duplicate = self.client.post(f'/api/tests/{test.id}/take/', {
            'submission_file': SimpleUploadedFile('third.sql', b'select 3;')
        }, format='multipart')
        self.assertEqual(duplicate.status_code, 400)

    def test_test_assignment_api_removes_and_reassigns_batch(self):
        test = QuizTest.objects.create(title='Assignment replacement', test_type='technical', course=self.batch.course_name, created_by=self.trainer)
        assignment = AssignedTest.objects.create(test=test, batch=self.batch)
        self.client.force_authenticate(user=self.trainer.user)
        removed = self.client.post('/api/assigned-tests/', {'test': test.id, 'batch_ids': [], 'replace_assignments': True}, format='json')
        self.assertIn(removed.status_code, [200, 201], removed.data)
        self.assertFalse(AssignedTest.objects.filter(test=test, batch=self.batch).exists())
        saved = self.client.post('/api/assigned-tests/', {'test': test.id, 'batch_ids': [self.batch.id], 'replace_assignments': True,
            'batch_schedules': {str(self.batch.id): {'test_date': timezone.localdate().isoformat(), 'start_time': '00:00', 'end_time': '23:59'}}}, format='json')
        self.assertIn(saved.status_code, [200, 201], saved.data)
        self.assertNotEqual(AssignedTest.objects.get(test=test, batch=self.batch).id, assignment.id)
