from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Batches, CertificateGenerationRequest, CertificateIncompletion, CompletedStudent, Courses, Employee, SessionCompletionRequest, Students


class CertificateIncompletionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user('admin', is_staff=True)
        self.counselor = self.employee('one')
        self.other = self.employee('two')
        self.student = Students.objects.create(student_id='ST1', email='student@example.com', first_name='Student', date_of_birth=date(2000, 1, 1), branch='100ft', enrollment_counselor=self.counselor)
        self.completed = CompletedStudent.objects.create(original_student_id=str(self.student.pk), student_id='ST1', email=self.student.email, first_name='Student', date_of_birth=date(2000, 1, 1), branch='100ft', batch_number='B1', batch_id='1', batch_start_date=date(2026, 1, 1), batch_end_date=date(2026, 2, 1), course_name='Python')
        self.url = '/api/certificate-incompletion/'
        self.publish_url = f'/api/completed-students/{self.completed.pk}/certificate/publish/'
        self.request_url = f'/api/completed-students/{self.completed.pk}/certificate/request/'
        self.checks = dict(payments_completed=True, sessions_completed=True, assessments_completed=True)
        Courses.objects.create(course_name='Python', course_type='Software', duration='3 months', fee=100)

    def request_certificate(self):
        self.client.force_authenticate(self.counselor.user)
        return self.client.post(self.request_url, self.checks, format='json')

    def employee(self, name, designation='counselor'):
        user = User.objects.create_user(name)
        return Employee.objects.create(user=user, staff_id=name, email=f'{name}@example.com', first_name=name, mobile_no=1234567890, date_of_birth=date(1990, 1, 1), designation=designation, branch='100ft')

    def create_report(self, **extra):
        self.client.force_authenticate(self.admin)
        return self.client.post(self.url, {'completed_student_id': self.completed.pk, 'comment': ' Check fees ', **extra}, format='json')

    def test_report_reply_and_publish(self):
        response = self.create_report()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['status'], 'open')
        report = CertificateIncompletion.objects.get()
        self.assertEqual(report.comment, 'Check fees')
        self.assertEqual(report.counselor, self.counselor)
        self.assertIsNotNone(report.reported_at)
        self.assertEqual(self.client.post(self.publish_url, self.checks, format='json').status_code, 400)
        reply_url = f'{self.url}{report.pk}/reply/'
        self.assertEqual(self.client.post(reply_url, {'reply': 'Done'}, format='json').status_code, 403)
        self.client.force_authenticate(self.other.user)
        self.assertEqual(self.client.get(self.url).data, [])
        self.assertEqual(self.client.post(reply_url, {'reply': 'Done'}, format='json').status_code, 404)
        self.client.force_authenticate(self.counselor.user)
        self.assertEqual(len(self.client.get(self.url).data), 1)
        self.assertEqual(self.client.post(reply_url, {'reply': '  '}, format='json').status_code, 400)
        response = self.client.post(reply_url, {'reply': ' Fees verified '}, format='json')
        self.assertEqual(response.data['status'], 'replied')
        report.refresh_from_db()
        self.assertEqual(report.reply, 'Fees verified')
        self.assertIsNotNone(report.replied_at)
        self.assertEqual(self.client.post(reply_url, {'reply': 'Overwrite'}, format='json').status_code, 400)
        self.client.force_authenticate(self.admin)
        for key in self.checks:
            self.assertEqual(self.client.post(self.publish_url, {**self.checks, key: False}, format='json').status_code, 400)
        self.request_certificate()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.publish_url, self.checks, format='json').status_code, 200)
        item = self.client.get(self.url).data[0]
        self.assertEqual(item['status'], 'resolved')
        self.assertIsNotNone(item['certificate_generated_at'])
        self.assertEqual(self.create_report().status_code, 400)

    def test_no_report_allows_publication(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.publish_url, self.checks, format='json').status_code, 400)
        self.assertEqual(self.request_certificate().status_code, 201)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.publish_url, {}, format='json').status_code, 200)

    def test_admin_cannot_bypass_missing_counselor_checks(self):
        self.request_certificate()
        CertificateGenerationRequest.objects.update(payments_completed=False)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.publish_url, self.checks, format='json').status_code, 400)

    def test_certificate_request_requires_counselor_checks_and_is_idempotent(self):
        self.client.force_authenticate(self.counselor.user)
        self.assertEqual(self.client.post(self.request_url, {}, format='json').status_code, 400)
        first = self.client.post(self.request_url, self.checks, format='json')
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(CertificateGenerationRequest.objects.count(), 1)
        second = self.client.post(self.request_url, self.checks, format='json')
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(CertificateGenerationRequest.objects.count(), 1)
        self.client.force_authenticate(self.admin)
        completed = self.client.get('/api/completed-students/').data['results'][0]
        self.assertEqual(completed['certificate_request']['id'], first.data['certificate_request']['id'])
        self.assertEqual(self.client.post(self.publish_url, self.checks, format='json').status_code, 200)
        self.assertIsNotNone(CertificateGenerationRequest.objects.get().processed_at)

    def test_every_report_must_be_answered(self):
        self.create_report()
        self.create_report()
        report = CertificateIncompletion.objects.first()
        report.reply = 'Done'
        report.replied_at = timezone.now()
        report.save()
        self.request_certificate()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.publish_url, self.checks, format='json').status_code, 400)

    def test_issued_certificate_can_be_requested_without_resetting_issue_date(self):
        issued_at = timezone.now()
        self.completed.certificate_generated_at = issued_at
        self.completed.save(update_fields=['certificate_generated_at'])
        self.assertEqual(self.request_certificate().status_code, 201)
        certificate_request = CertificateGenerationRequest.objects.get()
        self.assertIsNone(certificate_request.processed_at)
        self.client.force_authenticate(self.admin)
        response = self.client.post(self.publish_url, self.checks, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.completed.refresh_from_db()
        certificate_request.refresh_from_db()
        self.assertEqual(self.completed.certificate_generated_at, issued_at)
        self.assertIsNotNone(certificate_request.processed_at)

    def test_role_and_input_validation(self):
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
        for user in (self.counselor.user, self.employee('trainer', 'trainer').user, User.objects.create_user('student')):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        for extra in ({'comment': ' '}, {'completed_student_id': 'bad'}, {'completed_student_id': -1}):
            self.assertEqual(self.create_report(**extra).status_code, 400)
        self.assertEqual(self.create_report(completed_student_id=999999).status_code, 404)
        self.completed.completion_type = 'partial'
        self.completed.save()
        self.assertEqual(self.create_report().status_code, 404)

    def test_legacy_candidates_and_selection(self):
        self.student.enrollment_counselor = None
        self.student.save()
        response = self.create_report()
        self.assertEqual(response.status_code, 400)
        self.assertEqual({item['id'] for item in response.data['counselor_candidates']}, {self.counselor.pk, self.other.pk})
        self.assertEqual(self.create_report(counselor_id=999999).status_code, 400)
        self.assertEqual(self.create_report(counselor_id=self.other.pk).status_code, 201)
        self.other.branch = 'other'
        self.other.save()
        self.assertEqual(self.create_report().status_code, 201)
        self.counselor.branch = 'other'
        self.counselor.save()
        self.assertEqual(self.create_report().data['counselor_candidates'], [])

    def test_explicit_owner_cannot_be_overridden(self):
        self.assertEqual(self.create_report(counselor_id=self.other.pk).status_code, 400)

    def test_existing_completion_request_resolves_owner(self):
        self.student.enrollment_counselor = None
        self.student.save()
        course = Courses.objects.get(course_name='Python')
        batch = Batches.objects.create(batch_number='B1', course_name=course, faculty=self.other, start_date=date(2026, 1, 1), end_date=date(2026, 2, 1))
        SessionCompletionRequest.objects.create(student=self.student, batch=batch, trainer=self.other, counselor=self.counselor, topics_covered='All')
        self.assertEqual(self.create_report().status_code, 201)
        self.assertEqual(CertificateIncompletion.objects.get().counselor, self.counselor)

    def test_issued_report_rejects_reply(self):
        report_id = self.create_report().data['id']
        self.completed.certificate_generated_at = timezone.now()
        self.completed.save()
        self.client.force_authenticate(self.counselor.user)
        self.assertEqual(self.client.post(f'{self.url}{report_id}/reply/', {'reply': 'Done'}, format='json').status_code, 400)
        self.assertEqual(CertificateIncompletion.objects.get().reply, '')
