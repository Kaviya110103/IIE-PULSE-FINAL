from datetime import date
from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest.mock import patch

import fitz
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory

from .api_views import _completion_certificate_response
from .certificate_duration import certificate_duration
from .models import CertificateGenerationRequest, Courses, CompletedStudent, Employee


class CourseTotalHoursTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = override_settings(MEDIA_ROOT=directory.name)
        media.enable()
        self.addCleanup(media.disable)
        self.client = APIClient()
        self.admin = User.objects.create_user('hours-admin', is_staff=True)
        self.counselor = User.objects.create_user('hours-counselor')
        self.course = Courses.objects.create(course_name='Networking', title='HWR', duration='3 months', course_type='hardware', fee=1000)
        self.snapshot = {'course_batch': {'course_duration': '3 months'}, 'sessions': {'completed': 8}}
        self.completed = CompletedStudent.objects.create(
            original_student_id='hours-student', student_id='HOURS-STU001', first_name='Hours Student',
            date_of_birth=date(2000, 1, 1), batch_start_date=date(2026, 1, 1),
            batch_end_date=date(2026, 3, 1), course_name=self.course.course_name,
            certificate_course_duration='3 months', certificate_total_hours=96,
            certificate_generated_at=timezone.now(), report_snapshot=self.snapshot,
        )

    def test_add_course_hours_and_optional_legacy_creation(self):
        self.client.force_authenticate(self.admin)
        for value in (None, 120, 160, 200):
            with self.subTest(hours=value):
                payload = {'course_name': f'Course {value}', 'course_type': 'software', 'duration': '6 months',
                           'fee': 1000, 'course_logsheet': SimpleUploadedFile(f'course-{value}.pdf', b'%PDF-1.4', content_type='application/pdf')}
                if value is not None:
                    payload['total_hours'] = value
                response = self.client.post('/api/courses/', payload, format='multipart')
                self.assertEqual(response.status_code, 201, response.data)
                self.assertEqual(response.data['total_hours'], value)
                self.assertEqual(Courses.objects.get(pk=response.data['id']).total_hours, value)

    def test_admin_and_counselor_can_edit_list_and_clear_hours(self):
        for user in (self.admin, self.counselor):
            self.client.force_authenticate(user)
            response = self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': 160}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['total_hours'], 160)
            rows = self.client.get('/api/courses/').data
            rows = rows.get('results', []) if isinstance(rows, dict) else rows
            self.assertEqual(next(row for row in rows if row['id'] == self.course.pk)['total_hours'], 160)
            response = self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': ''}, format='multipart')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertIsNone(response.data['total_hours'])

    def test_invalid_hours_rejected_without_changing_existing_value(self):
        self.course.total_hours = 120
        self.course.save(update_fields=['total_hours'])
        self.client.force_authenticate(self.admin)
        for value in (0, -1, '1.25', 100000000, True, 'not-a-number'):
            with self.subTest(hours=value):
                response = self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': value}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('total_hours', response.data)
                self.course.refresh_from_db()
                self.assertEqual(self.course.total_hours, 120)

    def test_other_course_edits_preserve_hours_and_do_not_resync_sessions(self):
        self.course.total_hours = 120
        self.course.save(update_fields=['total_hours'])
        self.client.force_authenticate(self.admin)
        with patch('connect.api_views.sync_missing_sessions_from_logsheet') as sync:
            response = self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': 200}, format='json')
            self.assertEqual(response.status_code, 200)
            response = self.client.patch(f'/api/courses/{self.course.pk}/', {'title': 'Updated title'}, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data['total_hours'], 200)
            sync.assert_not_called()

    def test_updated_course_hours_apply_to_existing_certificate_without_rewriting_history(self):
        original_date = self.completed.certificate_generated_at
        self.client.force_authenticate(self.admin)
        for hours in (120, 160, 200):
            response = self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': hours}, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(certificate_duration(self.completed), ('3 months', Decimal(hours)))
            pdf = _completion_certificate_response(Request(APIRequestFactory().get('/')), self.completed)
            self.assertEqual(pdf.status_code, 200)
            with fitz.open(stream=pdf.content, filetype='pdf') as document:
                self.assertTrue(document[0].search_for(f'{hours} Hours'))
            self.completed.refresh_from_db()
            self.assertEqual(self.completed.certificate_total_hours, Decimal('96'))
            self.assertEqual(self.completed.certificate_generated_at, original_date)
            self.assertEqual(self.completed.report_snapshot, self.snapshot)

    def test_null_hours_calculate_weekly_even_when_old_hours_were_saved(self):
        self.completed.certificate_total_hours = 180
        self.completed.save(update_fields=['certificate_total_hours'])
        self.assertEqual(certificate_duration(self.completed), ('3 months', Decimal('96')))

    def test_clearing_override_restores_weekly_fallback(self):
        self.client.force_authenticate(self.admin)
        self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': 200}, format='json')
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('200'))
        self.client.patch(f'/api/courses/{self.course.pk}/', {'total_hours': None}, format='json')
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('96'))

    def test_deleted_course_uses_historical_duration(self):
        self.course.delete()
        self.assertEqual(certificate_duration(self.completed), ('3 months', Decimal('96')))

    def test_unrelated_course_hours_do_not_affect_certificate(self):
        Courses.objects.create(course_name='Other course', total_hours=200, duration='6 months', course_type='software', fee=1000)
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('96'))

    def publish_new_certificate(self, hours):
        self.course.total_hours = hours
        self.course.save(update_fields=['total_hours'])
        self.completed.certificate_generated_at = None
        self.completed.certificate_total_hours = None
        self.completed.certificate_course_duration = ''
        self.completed.save(update_fields=['certificate_generated_at', 'certificate_total_hours', 'certificate_course_duration'])
        counselor = Employee.objects.create(user=self.counselor, staff_id='HOURS-COUNSELOR', first_name='Counselor',
                                            email='hours-counselor@example.com', mobile_no=9000000000,
                                            date_of_birth=date(1990, 1, 1), designation='counselor', branch='100ft')
        CertificateGenerationRequest.objects.create(completed_student=self.completed, counselor=counselor,
                                                   payments_completed=True, sessions_completed=True, assessments_completed=True)
        self.client.force_authenticate(self.admin)
        with patch('connect.api_views.queue_student_push'):
            response = self.client.post(f'/api/completed-students/{self.completed.pk}/certificate/publish/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.completed.refresh_from_db()
        self.assertIsNotNone(self.completed.certificate_generated_at)
        return self.completed.certificate_total_hours

    def test_new_publication_uses_configured_hours(self):
        self.assertEqual(self.publish_new_certificate(160), Decimal('160'))

    def test_new_publication_without_hours_uses_weekly_fallback(self):
        self.assertEqual(self.publish_new_certificate(None), Decimal('96'))
