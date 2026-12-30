from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from .models import (
    Batches, BatchTrainerAssignment, Courses, CourseSession, Employee, FeePayment,
    StudentAttendance, StudentBatchEnrollment, StudentBatchPause, StudentCourseEnrollment,
    Student_Session_Progress, Students,
)


class StudentPauseTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user('pause-admin', is_staff=True)
        self.staff = []
        for index in (1, 2):
            user = User.objects.create_user(f'pause-mentor-{index}')
            self.staff.append(Employee.objects.create(
                user=user, staff_id=f'PAUSE-M{index}', email=f'pause-{index}@example.com',
                first_name=f'Mentor {index}', mobile_no=f'900000000{index}',
                date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft', gender='Male', address='Test',
            ))
        self.course = Courses.objects.create(course_name='Pause Course', course_type='software', duration='3 months', fee=1000)
        self.batches = [Batches.objects.create(
            batch_number=f'PAUSE-B{index}', batch_code=f'10AM-PAUSE-{index}', course_type='software',
            course_name=self.course, faculty=self.staff[index - 1], start_date=date(2026, 1, 1),
            end_date=date(2027, 1, 1), batch_timing='Morning', branch='100ft',
        ) for index in (1, 2)]
        self.student = Students.objects.create(
            student_id='PAUSE-STUDENT', first_name='Sample', last_name='Student', email='pause-student@example.com',
            mobile_no='9000000003', date_of_birth=date(2000, 1, 1), city='Test', state='Tamil Nadu',
            qualification='UG', course=self.course.course_name, gender='Female', branch='100ft',
            assigned_batch=self.batches[0], assigned_staff=self.staff[0],
        )
        enrollment = StudentCourseEnrollment.objects.create(student=self.student, course=self.course)
        for batch in self.batches:
            StudentBatchEnrollment.objects.create(student=self.student, batch=batch, course_enrollment=enrollment)
        self.client.force_authenticate(self.staff[0].user)

    def url(self, batch=0, action='pause'):
        return f'/api/batches/{self.batches[batch].id}/students/{self.student.id}/{action}/'

    def hold(self):
        return self.client.post(self.url(), {'kind': 'hold', 'reason': 'Personal reasons', 'start_date': '2026-12-29'}, format='json')

    def test_hold_requires_reason_and_date_and_admin_can_view_details(self):
        for payload in [
            {'kind': 'hold', 'start_date': '2026-12-29'},
            {'kind': 'hold', 'reason': 'Reason', 'start_date': 'bad'},
            {'kind': 'other', 'reason': 'Reason', 'start_date': '2026-12-29'},
        ]:
            self.assertEqual(self.client.post(self.url(), payload, format='json').status_code, 400)
        created = self.hold()
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(self.hold().status_code, 409)
        self.client.force_authenticate(self.admin)
        row = self.client.get('/api/admin/student-pauses/?kind=hold').data['results'][0]
        self.assertEqual(row['student_name'], 'Sample Student')
        self.assertEqual(row['batch_name'], '10AM-PAUSE-1')
        self.assertEqual(row['trainer_name'], 'Mentor 1')
        self.assertEqual(row['branch'], '100ft')
        self.assertEqual(str(row['start_date']), '2026-12-29')
        self.assertEqual(row['reason'], 'Personal reasons')

    def test_long_leave_duration_end_date_and_reactivation_history(self):
        for duration in (0, '-1', '1.5', 3651):
            response = self.client.post(self.url(), {'kind': 'long_leave', 'start_date': '2026-12-29', 'duration_days': duration}, format='json')
            self.assertEqual(response.status_code, 400)
        created = self.client.post(self.url(), {'kind': 'long_leave', 'start_date': '2026-12-29', 'duration_days': 30}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(str(created.data['end_date']), '2027-01-27')
        record = StudentBatchPause.objects.get(pk=created.data['id'])
        self.assertEqual(self.client.post(self.url(action='reactivate'), {'pause_id': record.id + 1}, format='json').status_code, 409)
        response = self.client.post(self.url(action='reactivate'), {'pause_id': record.id}, format='json')
        self.assertEqual(response.status_code, 200)
        record.refresh_from_db()
        self.assertIsNone(record.active_key)
        self.assertIsNotNone(record.reactivated_at)
        self.assertEqual(record.duration_days, 30)
        self.assertEqual(record.start_date, date(2026, 12, 29))
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get('/api/admin/student-pauses/?kind=long_leave').data['results'], [])
        self.assertEqual(len(self.client.get('/api/admin/student-pauses/?kind=long_leave&include_reactivated=1').data['results']), 1)

    def test_unhold_allows_new_episode_without_overwriting_history(self):
        first = self.hold().data
        self.assertEqual(self.client.post(self.url(action='reactivate'), {'pause_id': first['id']}, format='json').status_code, 200)
        second = self.hold()
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(second.data['id'], first['id'])
        self.assertEqual(StudentBatchPause.objects.count(), 2)
        self.assertEqual(StudentBatchPause.objects.filter(reactivated_at__isnull=True).count(), 1)

    def test_only_current_batch_trainers_can_change_status(self):
        self.client.force_authenticate(self.staff[1].user)
        self.assertEqual(self.hold().status_code, 403)
        self.assertEqual(self.client.get('/api/admin/student-pauses/').status_code, 403)
        self.assertEqual(self.client.get(f'/api/batches/{self.batches[0].pk}/student-pauses/').status_code, 403)
        BatchTrainerAssignment.objects.create(batch=self.batches[0], trainer=self.staff[1])
        self.assertEqual(self.hold().status_code, 201)

    def test_status_is_isolated_per_batch(self):
        self.assertEqual(self.hold().status_code, 201)
        one = self.client.get(f'/api/batches/{self.batches[0].pk}/student-pauses/').data['results']
        self.assertEqual(len(one), 1)
        self.client.force_authenticate(self.staff[1].user)
        self.assertEqual(self.client.get(f'/api/batches/{self.batches[1].pk}/student-pauses/').data['results'], [])
        self.assertEqual(self.client.post(self.url(batch=1), {'kind': 'long_leave', 'start_date': '2026-12-29', 'duration_days': 2}, format='json').status_code, 201)
        self.assertEqual(StudentBatchPause.objects.filter(reactivated_at__isnull=True).count(), 2)

    def test_hold_and_reactivation_do_not_reset_existing_student_records(self):
        batch = self.batches[0]
        session = CourseSession.objects.create(batch=batch, session_number=1, title='Saved session', staff_completed=True)
        progress = Student_Session_Progress.objects.create(student=self.student, session=session, completed=True, student_status='completed')
        attendance = StudentAttendance.objects.create(student=self.student, batch=batch, staff=self.staff[0], session=session, status='Present')
        fee = FeePayment.objects.create(student=self.student, batch=batch, total_fee=1000, amount_paid=500, balance=500)
        before = list(StudentBatchEnrollment.objects.filter(student=self.student).values('id', 'is_active', 'assigned_at'))
        created = self.hold().data
        self.assertEqual(self.client.post(self.url(action='reactivate'), {'pause_id': created['id']}, format='json').status_code, 200)
        progress.refresh_from_db(); session.refresh_from_db(); attendance.refresh_from_db(); fee.refresh_from_db()
        self.assertTrue(progress.completed)
        self.assertTrue(session.staff_completed)
        self.assertEqual(attendance.status, 'Present')
        self.assertEqual((fee.total_fee, fee.amount_paid, fee.balance), (Decimal('1000'), Decimal('500'), Decimal('500')))
        self.assertEqual(before, list(StudentBatchEnrollment.objects.filter(student=self.student).values('id', 'is_active', 'assigned_at')))

    def test_database_prevents_two_active_episodes_for_same_pair(self):
        created = self.hold().data
        record = StudentBatchPause.objects.get(pk=created['id'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudentBatchPause.objects.create(student=self.student, batch=self.batches[0], kind='long_leave', start_date=date(2026, 12, 29), active_key=record.active_key)

    def test_student_outside_batch_cannot_be_held(self):
        StudentBatchEnrollment.objects.filter(student=self.student, batch=self.batches[0]).update(is_active=False)
        self.student.assigned_batch = self.batches[1]
        self.student.save(update_fields=['assigned_batch'])
        self.assertEqual(self.hold().status_code, 409)

    def test_admin_filters_and_history_are_separate(self):
        self.hold()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get('/api/admin/student-pauses/?kind=long_leave').data['results'], [])
        self.assertEqual(len(self.client.get('/api/admin/student-pauses/?search=PAUSE-STUDENT').data['results']), 1)
        self.assertEqual(len(self.client.get('/api/admin/student-pauses/?search=Sample%20Student').data['results']), 1)
        self.assertEqual(len(self.client.get('/api/admin/student-pauses/?search=Mentor%201').data['results']), 1)
        self.assertEqual(self.client.get('/api/admin/student-pauses/?search=not-present').data['results'], [])
        self.assertEqual(self.client.get('/api/admin/student-pauses/?kind=invalid').status_code, 400)
