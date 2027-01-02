import json
from datetime import date
from io import StringIO
from decimal import Decimal

import fitz
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .certificate_duration import certificate_duration
from .models import Batches, CompletedStudent, Courses, Employee


class CertificateCourseLinkTests(TestCase):
    def setUp(self):
        self.course = Courses.objects.create(course_name='A+N+ - CCNA', course_type='hardware', duration='3 months', total_hours=110, fee=1000)
        self.completed = CompletedStudent.objects.create(
            original_student_id='legacy-student', student_id='LEGACY-1', first_name='Ravi', last_name='Ravi',
            date_of_birth=date(2000, 1, 1), batch_start_date=date(2026, 1, 1), batch_end_date=date(2026, 3, 1),
            course_name='A+N+ - CCNA', course='A+N+ - CCNA', batch_id='999999', batch_number='DELETED-BATCH',
            certificate_generated_at=timezone.now(), report_snapshot={'sessions': [{'completed': True}]},
        )
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user('certificate-link-admin', is_staff=True))

    def make_batch(self, course):
        trainer = Employee.objects.create(
            user=User.objects.create_user('certificate-link-trainer'), staff_id='LINK-TRAINER',
            first_name='Trainer', email='link-trainer@example.com', date_of_birth=date(1990, 1, 1),
            designation='mentor', branch='100ft', mobile_no='9000000000', gender='Male', address='Test',
        )
        return Batches.objects.create(batch_number='OTHER-BATCH', course_name=course, course_type='hardware', faculty=trainer,
                                      start_date=date(2026, 1, 1), end_date=date(2026, 3, 1))

    def run_mapping(self, *args):
        output = StringIO()
        call_command('link_certificate_courses', *args, stdout=output)
        return json.loads(output.getvalue())

    def explicit_args(self):
        return ('--completed-id', str(self.completed.pk), '--course-id', str(self.course.pk),
                '--expect-course-name', 'A+N+ - CCNA')

    def test_explicit_review_repairs_renamed_course_and_opens_issued_pdf(self):
        before = CompletedStudent.objects.values().get(pk=self.completed.pk)
        self.course.course_name = 'A+,N+ & CCNA (200-301)'
        self.course.save(update_fields=['course_name'])
        response = self.client.get(f'/api/completed-students/{self.completed.pk}/certificate/')
        self.assertEqual(response.status_code, 409)
        self.assertIn('course mapping', response.data['error'])
        preview = self.run_mapping(*self.explicit_args())
        self.assertEqual(preview['records'][0]['configured_hours'], 110)
        self.assertEqual(preview['ready'], 1)
        self.completed.refresh_from_db()
        self.assertIsNone(self.completed.certificate_course_id)
        applied = self.run_mapping(*self.explicit_args(), '--apply', '--backup-confirmed')
        self.assertEqual(applied['changed'], 1)
        after = CompletedStudent.objects.values().get(pk=self.completed.pk)
        self.assertEqual(after.pop('certificate_course_id'), self.course.pk)
        before.pop('certificate_course_id')
        self.assertEqual(before, after)
        response = self.client.get(f'/api/completed-students/{self.completed.pk}/certificate/')
        self.assertEqual(response.status_code, 200)
        with fitz.open(stream=response.content, filetype='pdf') as pdf:
            self.assertTrue(pdf[0].search_for('110 Hours'))
        repeated = self.run_mapping(*self.explicit_args(), '--apply', '--backup-confirmed')
        self.assertEqual(repeated['changed'], 0)

    def test_course_rename_api_pins_legacy_identity_before_changing_name(self):
        original_date = self.completed.certificate_generated_at
        response = self.client.patch(f'/api/courses/{self.course.pk}/', {'course_name': 'Renamed networking'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.completed.refresh_from_db()
        self.assertEqual(self.completed.certificate_course_id, self.course.pk)
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('110'))
        self.assertEqual(self.completed.certificate_generated_at, original_date)
        self.assertEqual(self.completed.course_name, 'A+N+ - CCNA')
        self.assertEqual(self.completed.report_snapshot, {'sessions': [{'completed': True}]})

    def test_linked_course_wins_over_changed_batch_and_hours_stay_live(self):
        self.completed.certificate_course = self.course
        self.completed.save(update_fields=['certificate_course'])
        other = Courses.objects.create(course_name='Unrelated course', course_type='hardware', duration='6 months', total_hours=200, fee=1000)
        batch = self.make_batch(other)
        self.assertEqual(certificate_duration(self.completed, batch)[1], Decimal('110'))
        self.course.course_name = 'A renamed course'
        self.course.total_hours = 160
        self.course.save(update_fields=['course_name', 'total_hours'])
        self.completed.refresh_from_db()
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('160'))
        self.course.total_hours = None
        self.course.save(update_fields=['total_hours'])
        self.completed.refresh_from_db()
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('96'))

    def test_batch_evidence_can_link_a_renamed_course_before_batch_deletion(self):
        batch = self.make_batch(self.course)
        self.completed.batch_id = str(batch.pk)
        self.completed.batch_number = batch.batch_number
        self.completed.save(update_fields=['batch_id', 'batch_number'])
        self.course.course_name = 'Renamed after completion'
        self.course.save(update_fields=['course_name'])
        report = self.run_mapping('--auto', '--apply', '--backup-confirmed')
        self.assertEqual(report['changed'], 1)
        self.assertEqual(report['records'][0]['source'], 'batch')
        batch.delete()
        self.completed.refresh_from_db()
        self.assertEqual(certificate_duration(self.completed)[1], Decimal('110'))

    def test_stale_reused_batch_id_does_not_link_an_unrelated_course(self):
        unrelated = Courses.objects.create(course_name='Another course', course_type='hardware', duration='3 months', total_hours=200, fee=1000)
        batch = self.make_batch(unrelated)
        self.completed.batch_id = str(batch.pk)
        self.completed.save(update_fields=['batch_id'])
        self.assertEqual(certificate_duration(self.completed, batch)[1], Decimal('110'))
        report = self.run_mapping('--auto')
        self.assertEqual(report['records'][0]['course_id'], self.course.pk)
        self.assertEqual(report['records'][0]['source'], 'exact_name')

    def test_auto_preview_and_apply_skip_unknown_courses_without_guessing(self):
        unresolved = CompletedStudent.objects.get(pk=self.completed.pk)
        unresolved.pk = None
        unresolved.course_name = 'Unknown renamed course'
        unresolved.course = 'Unknown renamed course'
        unresolved.save()
        report = self.run_mapping('--auto')
        self.assertEqual(report['ready'], 1)
        self.assertEqual(report['changed'], 0)
        self.assertEqual(report['records'][1]['status'], 'unresolved')
        report = self.run_mapping('--auto', '--apply', '--backup-confirmed')
        self.assertEqual(report['changed'], 1)
        unresolved.refresh_from_db()
        self.assertIsNone(unresolved.certificate_course_id)
        self.assertEqual(self.run_mapping('--auto', '--apply', '--backup-confirmed')['changed'], 0)

    def test_apply_requires_backup_acknowledgement(self):
        with self.assertRaises(CommandError):
            self.run_mapping(*self.explicit_args(), '--apply')
        self.completed.refresh_from_db()
        self.assertIsNone(self.completed.certificate_course_id)

    def test_explicit_mapping_rejects_wrong_name_missing_id_and_conflicting_course(self):
        for args in (
            ('--completed-id', str(self.completed.pk), '--course-id', str(self.course.pk), '--expect-course-name', 'Wrong name'),
            ('--completed-id', '999998', '--course-id', str(self.course.pk), '--expect-course-name', 'A+N+ - CCNA'),
        ):
            with self.subTest(args=args), self.assertRaises(CommandError):
                self.run_mapping(*args, '--apply', '--backup-confirmed')
        other = Courses.objects.create(course_name='Not CCNA', course_type='hardware', duration='3 months', total_hours=200, fee=1000)
        with self.assertRaises(CommandError):
            self.run_mapping('--completed-id', str(self.completed.pk), '--course-id', str(other.pk),
                             '--expect-course-name', 'A+N+ - CCNA', '--apply', '--backup-confirmed')
        self.completed.refresh_from_db()
        self.assertIsNone(self.completed.certificate_course_id)

    def test_existing_link_is_never_replaced_and_course_deletion_preserves_graduate(self):
        other = Courses.objects.create(course_name='Already linked', course_type='hardware', duration='3 months', total_hours=140, fee=1000)
        self.completed.certificate_course = other
        self.completed.certificate_course_duration = '3 months'
        self.completed.save(update_fields=['certificate_course', 'certificate_course_duration'])
        with self.assertRaises(CommandError):
            self.run_mapping(*self.explicit_args(), '--apply', '--backup-confirmed')
        self.completed.refresh_from_db()
        self.assertEqual(self.completed.certificate_course_id, other.pk)
        other.delete()
        self.completed.refresh_from_db()
        self.assertIsNone(self.completed.certificate_course_id)
        self.assertTrue(CompletedStudent.objects.filter(pk=self.completed.pk).exists())

    def test_mapping_field_cannot_be_changed_through_general_serializer(self):
        from .serializers import CompletedStudentSerializer
        serializer = CompletedStudentSerializer(self.completed, data={'certificate_course': self.course.pk}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        self.completed.refresh_from_db()
        self.assertIsNone(self.completed.certificate_course_id)
