from datetime import date
from types import SimpleNamespace
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .certificate_duration import certificate_course_label
from .models import Courses, CompletedStudent


class CourseTitleTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = override_settings(MEDIA_ROOT=directory.name)
        media.enable()
        self.addCleanup(media.disable)
        self.client = APIClient()
        self.admin = User.objects.create_user('title-admin', is_staff=True)
        self.counselor = User.objects.create_user('title-counselor')

    def test_title_create_list_edit_and_clear(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post('/api/courses/', {
            'title': 'Hardware & Networking', 'course_name': 'A+ and N+',
            'course_type': 'hardware', 'duration': '3 months',
            'fee': 100, 'course_logsheet': SimpleUploadedFile('title-logsheet.pdf', b'%PDF-1.4', content_type='application/pdf'),
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        course_id = response.data['id']
        self.client.force_authenticate(self.counselor)
        response = self.client.get(f'/api/courses/{course_id}/')
        self.assertEqual(response.data['title'], 'Hardware & Networking')
        response = self.client.patch(f'/api/courses/{course_id}/', {'title': 'Networking'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['title'], 'Networking')
        response = self.client.patch(f'/api/courses/{course_id}/', {'title': ''}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['title'], '')
        self.assertEqual(response.data['course_name'], 'A+ and N+')

    def test_title_optional_for_existing_and_new_courses(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post('/api/courses/', {
            'course_name': 'Python', 'course_type': 'software', 'duration': '2 months',
            'fee': 100, 'course_logsheet': SimpleUploadedFile('plain-logsheet.pdf', b'%PDF-1.4', content_type='application/pdf'),
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['title'], '')

    def test_issued_certificate_uses_current_title_without_rewriting_snapshot(self):
        course = Courses.objects.create(course_name='A+ and N+', title='Hardware & Networking', duration='3 months', course_type='hardware', fee=100)
        completed = CompletedStudent.objects.create(
            original_student_id='1', student_id='TITLE-1', first_name='Test',
            date_of_birth=date(2000, 1, 1), batch_start_date=date(2026, 1, 1),
            batch_end_date=date(2026, 3, 1), course_name=course.course_name,
        )
        self.assertEqual(certificate_course_label(completed), 'Hardware & Networking (A+ and N+)')
        completed.certificate_course_label = certificate_course_label(completed)
        completed.save(update_fields=['certificate_course_label'])
        course.title = 'Changed title'
        course.save(update_fields=['title'])
        completed.refresh_from_db()
        self.assertEqual(certificate_course_label(completed), 'Changed title (A+ and N+)')
        self.assertEqual(completed.certificate_course_label, 'Hardware & Networking (A+ and N+)')
        course.title = ''
        course.save(update_fields=['title'])
        self.assertEqual(certificate_course_label(completed), 'A+ and N+')
        course.delete()
        self.assertEqual(certificate_course_label(completed), 'Hardware & Networking (A+ and N+)')

    def test_unmatched_historical_course_without_snapshot_uses_original_name(self):
        completed = SimpleNamespace(certificate_course_label=None, course_name='Historical course', course='')
        self.assertEqual(certificate_course_label(completed), 'Historical course')
