from datetime import date
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from .api_views import public_user_student_match
from .models import Batches, Courses, Employee, PublicUser, Students


class PublicPromotionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.counselor_user = User.objects.create_user('counselor', password='secret')
        self.counselor = Employee.objects.create(
            user=self.counselor_user, staff_id='C1', email='c@example.com',
            first_name='Counselor', mobile_no=9876543210,
            date_of_birth=date(1990, 1, 1), designation='counselor', branch='100ft',
        )
        self.course = Courses.objects.create(course_name='Python', course_type='software', duration='1 month', fee=1000)
        self.public = PublicUser.objects.create(
            username='registrant', email='learner@example.com', name='Learner',
            mobile='9876543211', branch='100ft', password=make_password('public-secret'),
        )
        self.payload = {
            'public_user_id': self.public.pk, 'student_id': 'IIE-100FT-STU900',
            'first_name': 'Learner', 'email': self.public.email,
            'mobile_no': self.public.mobile, 'date_of_birth': '2000-01-01',
            'city': 'Coimbatore', 'state': 'Tamil Nadu', 'qualification': 'Graduate',
            'branch': '100ft', 'course_ids': [self.course.pk],
        }

    def login_public(self, **extra):
        return self.client.post('/api/public-users/login/', {
            'username': self.public.username, 'password': 'public-secret',
            'device_id': 'test-device', **extra,
        }, format='json')

    def enroll(self):
        self.client.force_authenticate(self.counselor_user)
        with patch('connect.api_views.send_email_async'):
            result = self.client.post('/api/students/create/', self.payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.client.force_authenticate(user=None)
        self.public.refresh_from_db()
        return self.public.enrolled_student

    def test_promoted_public_password_gets_student_tokens_and_assigned_details(self):
        student = self.enroll()
        self.assertEqual(student.enrollment_counselor, self.counselor)
        batch = Batches.objects.create(
            batch_number='B1', course_name=self.course, faculty=self.counselor,
            start_date=date(2026, 1, 1), end_date=date(2027, 1, 1), branch='100ft',
        )
        student.assigned_batch = batch
        student.assigned_staff = self.counselor
        student.save()
        login = self.login_public()
        self.assertEqual(login.status_code, 200, login.data)
        self.assertEqual(login.data['data']['user_type'], 'student')
        self.assertEqual(login.data['data']['student_pk'], student.pk)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + login.data['data']['access'])
        dashboard = self.client.get('/api/dashboard/student/')
        self.assertEqual(dashboard.status_code, 200, dashboard.data)
        details = dashboard.data['student']
        self.assertEqual(details['assigned_batch'], batch.pk)
        self.assertEqual(details['assigned_staff'], self.counselor.pk)
        self.assertEqual(details['course_ids'], [self.course.pk])
        # Student credentials do not grant counselor enrollment privileges.
        self.assertEqual(self.client.post('/api/students/create/', self.payload, format='json').status_code, 403)

    def test_signed_existing_session_upgrades_after_enrollment(self):
        session = self.login_public().data['data']['public_session']
        student = self.enroll()
        result = self.login_public(password='', public_session=session)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['data']['student_pk'], student.pk)

    def test_unsigned_tampered_and_wrong_account_sessions_cannot_upgrade(self):
        session = self.login_public().data['data']['public_session']
        self.enroll()
        for token in ['', session + 'tampered']:
            self.assertEqual(self.login_public(password='', public_session=token).status_code, 401)
        other = PublicUser.objects.create(username='other', password=make_password('other'))
        self.assertEqual(self.login_public(username=other.username, password='', public_session=session).status_code, 401)

    def test_matching_email_alone_does_not_promote(self):
        self.payload.pop('public_user_id')
        self.enroll()
        self.assertIsNone(public_user_student_match(self.public))
        result = self.login_public()
        self.assertNotIn('access', result.data['data'])
        self.assertNotIn('student_pk', result.data['data'])

    def test_inactive_and_conflicting_student_sessions_stay_blocked(self):
        student = self.enroll()
        student.user.is_active = False
        student.user.save()
        self.assertEqual(self.login_public().status_code, 403)
        student.user.is_active = True
        student.user.save()
        self.assertEqual(self.login_public().status_code, 200)
        self.assertEqual(self.login_public(device_id='other-device').status_code, 409)

    def test_foreign_branch_and_duplicate_promotion_are_rejected(self):
        self.public.branch = 'hopes'
        self.public.save()
        self.client.force_authenticate(self.counselor_user)
        result = self.client.post('/api/students/create/', self.payload, format='json')
        self.assertEqual(result.status_code, 403)
        self.assertFalse(Students.objects.exists())
        self.public.branch = '100ft'
        self.public.save()
        self.enroll()
        self.client.force_authenticate(self.counselor_user)
        result = self.client.post('/api/students/create/', self.payload, format='json')
        self.assertEqual(result.status_code, 409)

    def test_failed_enrollment_rolls_back_student_and_link(self):
        self.client.force_authenticate(self.counselor_user)
        with patch('connect.api_views._sync_student_course_enrollments', side_effect=ValueError('test failure')):
            result = self.client.post('/api/students/create/', self.payload, format='json')
        self.assertEqual(result.status_code, 400)
        self.assertFalse(Students.objects.exists())
        self.assertFalse(User.objects.filter(username=self.public.email).exists())
        self.public.refresh_from_db()
        self.assertIsNone(self.public.enrolled_student_id)
