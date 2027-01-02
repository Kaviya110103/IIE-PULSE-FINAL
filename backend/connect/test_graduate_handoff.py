from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    Batches, BatchTrainerAssignment, CertificateGenerationRequest, CompletedStudent, Courses,
    CourseSession, Employee, FeePayment, StudentAttendance, StudentBatchEnrollment,
    StudentCourseEnrollment, Student_Session_Progress, Students,
)
from .student_counts import completed_students_for_branch


class GraduateHandoffTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user('handoff-admin', is_staff=True)
        self.trainer = self.employee('owner', 'mentor')
        self.other = self.employee('other', 'mentor')
        self.counselor = self.employee('counselor', 'counselor')
        self.student_user = User.objects.create_user('handoff-student')
        self.course = Courses.objects.create(course_name='Handoff Course', course_type='software', duration='3 months', total_hours=120, fee=1000)
        self.batch = Batches.objects.create(batch_number='HANDOFF-B1', course_name=self.course, course_type='software',
                                           faculty=self.trainer, start_date=date(2026, 1, 1), end_date=date(2026, 3, 1),
                                           batch_timing='Morning', branch='100ft')
        self.student = Students.objects.create(student_id='HANDOFF-STU1', first_name='Handoff', last_name='Student',
                                              email='handoff-student@example.com', date_of_birth=date(2000, 1, 1),
                                              mobile_no='9000000000', gender='Female', city='Test', state='Tamil Nadu',
                                              qualification='Graduate', course=self.course.course_name, branch='100ft',
                                              assigned_batch=self.batch, assigned_staff=self.trainer, user=self.student_user)
        self.enrollment = StudentCourseEnrollment.objects.create(student=self.student, course=self.course)
        StudentBatchEnrollment.objects.create(student=self.student, batch=self.batch, course_enrollment=self.enrollment)
        self.session = CourseSession.objects.create(batch=self.batch, session_number=1, title='Completed session', staff_completed=True, completed_date=timezone.now())
        self.progress = Student_Session_Progress.objects.create(student=self.student, session=self.session,
                                                              staff_completed=True, completed=True, student_status='completed')
        self.attendance = StudentAttendance.objects.create(student=self.student, batch=self.batch, staff=self.trainer,
                                                          session=self.session, date=date(2026, 1, 2), status='present')
        self.fee = FeePayment.objects.create(student=self.student, batch=self.batch, total_fee=1000, amount_paid=100, balance=900)
        self.client.force_authenticate(self.trainer.user)
        response = self.client.post(f'/api/students/{self.student.pk}/complete/', {'batch_id': self.batch.pk}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.graduate = CompletedStudent.objects.get(pk=response.data['completed_student_id'])
        self.url = f'/api/completed-students/{self.graduate.pk}/complete/'
        self.request_url = f'/api/completed-students/{self.graduate.pk}/certificate/request/'
        self.publish_url = f'/api/completed-students/{self.graduate.pk}/certificate/publish/'
        self.checks = {'payments_completed': True, 'sessions_completed': True, 'assessments_completed': True}

    def employee(self, name, role, branch='100ft'):
        user = User.objects.create_user(f'handoff-{name}')
        return Employee.objects.create(user=user, staff_id=f'HANDOFF-{name}', first_name=name, email=f'handoff-{name}@example.com',
                                       mobile_no='9000000001', date_of_birth=date(1990, 1, 1), designation=role, branch=branch,
                                       gender='Male', address='Test')

    def listed(self, user):
        self.client.force_authenticate(user)
        response = self.client.get('/api/completed-students/')
        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data.get('results', []) if isinstance(response.data, dict) else response.data
        return [row['id'] for row in rows]

    def complete_handoff(self, trainer=None):
        self.client.force_authenticate((trainer or self.trainer).user)
        return self.client.post(self.url, {}, format='json')

    def test_pending_graduate_stays_staff_only_until_complete(self):
        self.assertEqual(self.graduate.certificate_course_id, self.course.pk)
        self.assertTrue(self.graduate.counselor_handoff_required)
        self.assertIsNone(self.graduate.counselor_handoff_at)
        self.assertIn(self.graduate.pk, self.listed(self.trainer.user))
        self.assertNotIn(self.graduate.pk, self.listed(self.counselor.user))
        self.assertNotIn(self.graduate.pk, self.listed(self.admin))
        self.assertFalse(completed_students_for_branch('100ft').filter(pk=self.graduate.pk).exists())
        response = self.complete_handoff()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn(self.graduate.pk, self.listed(self.trainer.user))
        self.assertIn(self.graduate.pk, self.listed(self.counselor.user))
        self.assertIn(self.graduate.pk, self.listed(self.admin))
        self.assertTrue(completed_students_for_branch('100ft').filter(pk=self.graduate.pk).exists())

    def test_handoff_is_idempotent_and_preserves_all_history(self):
        snapshot = self.graduate.report_snapshot
        date_completed = self.graduate.completion_date
        self.student.refresh_from_db()
        assignments = (self.student.assigned_batch_id, self.student.assigned_staff_id, self.student.course)
        first = self.complete_handoff()
        second = self.complete_handoff()
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertFalse(first.data['already_completed'])
        self.assertTrue(second.data['already_completed'])
        self.assertEqual(first.data['counselor_handoff_at'], second.data['counselor_handoff_at'])
        self.graduate.refresh_from_db()
        self.assertEqual(self.graduate.counselor_handoff_by, self.trainer.user)
        self.assertEqual(self.graduate.completion_date, date_completed)
        self.assertEqual(self.graduate.report_snapshot, snapshot)
        self.assertIsNone(self.graduate.certificate_generated_at)
        self.assertEqual(CompletedStudent.objects.count(), 1)
        self.assertFalse(CertificateGenerationRequest.objects.exists())
        self.progress.refresh_from_db()
        self.assertTrue(self.progress.completed)
        self.attendance.refresh_from_db()
        self.assertEqual(self.attendance.status, 'present')
        self.fee.refresh_from_db()
        self.assertEqual((self.fee.amount_paid, self.fee.balance), (100, 900))
        self.student.refresh_from_db()
        self.assertEqual((self.student.assigned_batch_id, self.student.assigned_staff_id, self.student.course), assignments)

    def test_unrelated_staff_counselor_student_and_anonymous_cannot_handoff(self):
        for user in (self.other.user, self.counselor.user, self.student_user, self.admin):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 401)
        self.graduate.refresh_from_db()
        self.assertIsNone(self.graduate.counselor_handoff_at)

    def test_parallel_batch_trainer_can_complete_handoff(self):
        BatchTrainerAssignment.objects.create(batch=self.batch, trainer=self.other)
        self.assertEqual(self.complete_handoff(self.other).status_code, 200)
        self.graduate.refresh_from_db()
        self.assertEqual(self.graduate.counselor_handoff_by, self.other.user)

    def test_renamed_course_does_not_create_duplicate_graduation(self):
        self.course.course_name = 'Renamed Handoff Course'
        self.course.save(update_fields=['course_name'])
        self.restore_active_assignment()
        self.client.force_authenticate(self.trainer.user)
        response = self.client.post(f'/api/students/{self.student.pk}/complete/', {'batch_id': self.batch.pk}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['completed_student_id'], self.graduate.pk)
        self.assertEqual(CompletedStudent.objects.count(), 1)

    def restore_active_assignment(self):
        self.student.assigned_batch = self.batch
        self.student.assigned_staff = self.trainer
        self.student.save(update_fields=['assigned_batch', 'assigned_staff'])
        StudentCourseEnrollment.objects.filter(pk=self.enrollment.pk).update(is_active=True)
        StudentBatchEnrollment.objects.filter(student=self.student, batch=self.batch).update(is_active=True)

    def test_counselor_complete_existing_graduate_reconciles_active_assignment(self):
        from .student_counts import active_students_queryset
        self.restore_active_assignment()
        original_date = self.graduate.completion_date
        original_snapshot = self.graduate.report_snapshot
        self.client.force_authenticate(self.counselor.user)
        response = self.client.post(f'/api/students/{self.student.pk}/mark-completed/', {'batch_id': self.batch.pk}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.graduate.refresh_from_db()
        self.assertEqual(self.graduate.completion_date, original_date)
        self.assertEqual(self.graduate.report_snapshot, original_snapshot)
        self.assertEqual(self.graduate.counselor_handoff_by, self.counselor.user)
        self.assertIsNotNone(self.graduate.counselor_handoff_at)
        self.assertIn(self.graduate.pk, self.listed(self.counselor.user))
        self.assertFalse(active_students_queryset().filter(pk=self.student.pk).exists())
        self.assertEqual(CompletedStudent.objects.count(), 1)
        self.assertFalse(CertificateGenerationRequest.objects.exists())
        self.progress.refresh_from_db()
        self.assertTrue(self.progress.completed)
        self.assertTrue(StudentAttendance.objects.filter(pk=self.attendance.pk).exists())

    def test_counselor_complete_new_student_enters_certificate_workflow(self):
        self.graduate.delete()
        self.restore_active_assignment()
        self.client.force_authenticate(self.counselor.user)
        response = self.client.post(f'/api/students/{self.student.pk}/mark-completed/', {'batch_id': self.batch.pk}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        graduate = CompletedStudent.objects.get(pk=response.data['completed_student_id'])
        self.assertFalse(graduate.counselor_handoff_required)
        self.assertIn(graduate.pk, self.listed(self.counselor.user))
        self.assertIsNone(graduate.certificate_generated_at)
        response = self.client.post(f'/api/completed-students/{graduate.pk}/certificate/request/', self.checks, format='json')
        self.assertEqual(response.status_code, 201, response.data)

    def test_counselor_complete_does_not_bypass_branch_or_session_checks(self):
        self.restore_active_assignment()
        outsider = self.employee('outside-counselor', 'counselor', 'hopes')
        self.client.force_authenticate(outsider.user)
        url = f'/api/students/{self.student.pk}/mark-completed/'
        self.assertEqual(self.client.post(url, {'batch_id': self.batch.pk}, format='json').status_code, 403)
        self.graduate.delete()
        self.progress.completed = False
        self.progress.save(update_fields=['completed'])
        self.client.force_authenticate(self.counselor.user)
        self.assertEqual(self.client.post(url, {'batch_id': self.batch.pk}, format='json').status_code, 400)
        self.assertFalse(CompletedStudent.objects.exists())

    def test_certificate_flow_waits_for_handoff_then_works_as_usual(self):
        self.client.force_authenticate(self.counselor.user)
        self.assertEqual(self.client.post(self.request_url, self.checks, format='json').status_code, 409)
        self.assertFalse(CertificateGenerationRequest.objects.exists())
        self.assertEqual(self.complete_handoff().status_code, 200)
        self.client.force_authenticate(self.counselor.user)
        self.assertEqual(self.client.post(self.request_url, self.checks, format='json').status_code, 201)
        self.graduate.refresh_from_db()
        self.assertIsNone(self.graduate.certificate_generated_at)
        self.client.force_authenticate(self.admin)
        with patch('connect.api_views.queue_student_push'):
            response = self.client.post(self.publish_url, {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.graduate.refresh_from_db()
        self.assertIsNotNone(self.graduate.certificate_generated_at)
        self.assertEqual(self.graduate.certificate_total_hours, 120)

    def test_publish_cannot_bypass_handoff(self):
        CertificateGenerationRequest.objects.create(completed_student=self.graduate, counselor=self.counselor, **self.checks)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(self.publish_url, {}, format='json').status_code, 409)
        self.assertEqual(self.complete_handoff().status_code, 200)

    def test_legacy_records_remain_visible_without_fake_handoff_dates(self):
        self.graduate.counselor_handoff_required = False
        self.graduate.save(update_fields=['counselor_handoff_required'])
        self.assertIn(self.graduate.pk, self.listed(self.counselor.user))
        response = self.complete_handoff()
        self.assertTrue(response.data['already_completed'])
        self.graduate.refresh_from_db()
        self.assertIsNone(self.graduate.counselor_handoff_at)

    def test_already_issued_record_remains_visible(self):
        issued = timezone.now()
        self.graduate.certificate_generated_at = issued
        self.graduate.save(update_fields=['certificate_generated_at'])
        self.assertIn(self.graduate.pk, self.listed(self.counselor.user))
        self.assertTrue(self.complete_handoff().data['already_completed'])
        self.graduate.refresh_from_db()
        self.assertEqual(self.graduate.certificate_generated_at, issued)

    def test_handoff_does_not_recheck_mutable_live_sessions(self):
        self.session.staff_completed = False
        self.session.save(update_fields=['staff_completed'])
        self.assertEqual(self.complete_handoff().status_code, 200)

    def test_invalid_graduation_record_cannot_be_handed_off(self):
        self.graduate.completed_sessions_count = 0
        self.graduate.save(update_fields=['completed_sessions_count'])
        self.assertEqual(self.complete_handoff().status_code, 409)

    def test_handoff_keeps_other_branch_counselor_out(self):
        other_branch = self.employee('other-branch', 'counselor', 'hopes')
        self.assertEqual(self.complete_handoff().status_code, 200)
        self.assertNotIn(self.graduate.pk, self.listed(other_branch.user))
