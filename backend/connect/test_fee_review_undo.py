from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Batches, CompletedStudent, Courses, Employee, FeePayment, FeePaymentRequest, FeePaymentReviewEvent, FeeTransaction, Students


class FeeReviewUndoTests(TestCase):
    def setUp(self):
        mail = patch('connect.api_views.send_email_async')
        mail.start()
        self.addCleanup(mail.stop)
        push = patch('connect.api_views.queue_student_push')
        push.start()
        self.addCleanup(push.stop)
        self.admin = User.objects.create_user('undo-admin', is_staff=True)
        self.normal = User.objects.create_user('undo-student')
        trainer = Employee.objects.create(
            user=self.normal, staff_id='UNDO-M1', first_name='Undo', last_name='Mentor', email='undo@example.com',
            mobile_no='9000000001', date_of_birth=date(1990, 1, 1), designation='mentor', branch='100ft', gender='Male', address='Test',
        )
        course = Courses.objects.create(course_name='Undo Course', course_type='software', duration='3 months', fee=10000)
        self.batch = Batches.objects.create(batch_number='UNDO-B1', course_type='software', course_name=course, faculty=trainer,
                                            start_date=date(2026, 1, 1), end_date=date(2027, 1, 1), batch_timing='morning', branch='100ft')
        self.student = Students.objects.create(student_id='UNDO-STU1', first_name='Undo', last_name='Student', email='undo-student@example.com',
                                               mobile_no='9000000002', date_of_birth=date(2000, 1, 1), city='Test', state='Tamil Nadu',
                                               qualification='UG', course=course.course_name, gender='Female', branch='100ft')
        today = timezone.localdate()
        self.fee = FeePayment.objects.create(student=self.student, batch=self.batch, total_fee=10000, amount_paid=1000, balance=9000,
                                             registration_amount=1000, payment_plan='installments', installment_1_amount=3000,
                                             installment_2_amount=3000, installment_3_amount=3000,
                                             installment_1_due_date=today, installment_2_due_date=today + timedelta(days=5), installment_3_due_date=today + timedelta(days=10))
        self.registration = FeeTransaction.objects.create(fee_payment=self.fee, amount=1000, notes='Registration payment at enrollment')
        self.request = FeePaymentRequest.objects.create(student=self.student, fee_payment=self.fee, amount=3000, installment_number=1, notes='UNIQUE-PAYMENT-1')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def review(self, action, request=None):
        return self.client.post(f'/api/fees/payment-requests/{(request or self.request).pk}/process/', {'action': action}, format='json')

    def undo(self, request=None):
        return self.client.post(f'/api/fees/payment-requests/{(request or self.request).pk}/undo/')

    def approve(self, request=None):
        response = self.review('approve', request)
        self.assertEqual(response.status_code, 200, response.data)

    def test_approved_undo_reverses_amount_without_deleting_history(self):
        self.approve()
        transaction = self.request.recorded_transactions.get()
        self.assertEqual(self.undo().status_code, 200)
        self.fee.refresh_from_db(); self.request.refresh_from_db(); transaction.refresh_from_db(); self.registration.refresh_from_db()
        self.assertEqual((self.fee.amount_paid, self.fee.balance), (Decimal('1000'), Decimal('9000')))
        self.assertFalse(self.fee.is_fully_paid)
        self.assertEqual(self.request.status, 'pending')
        self.assertIsNone(self.request.reviewed_at)
        self.assertIsNone(self.request.reviewed_by)
        self.assertIsNotNone(transaction.voided_at)
        self.assertEqual(transaction.voided_by, self.admin)
        self.assertIsNone(self.registration.voided_at)
        self.assertEqual(FeeTransaction.objects.filter(fee_payment=self.fee).count(), 2)
        audit = self.request.review_events.get(action='undo_approval')
        self.assertIsNotNone(audit.previous_reviewed_at)
        self.assertEqual(audit.previous_reviewed_by, self.admin)
        self.assertEqual(self.undo().status_code, 409)
        self.fee.refresh_from_db()
        self.assertEqual(self.fee.amount_paid, 1000)

    def test_reapproval_records_once_and_preserves_old_voided_transaction(self):
        self.approve()
        self.assertEqual(self.undo().status_code, 200)
        self.approve()
        self.fee.refresh_from_db()
        self.assertEqual((self.fee.amount_paid, self.fee.balance), (Decimal('4000'), Decimal('6000')))
        self.assertEqual(self.request.recorded_transactions.count(), 2)
        self.assertEqual(self.request.recorded_transactions.filter(voided_at__isnull=True).count(), 1)
        self.assertEqual(self.review('approve').status_code, 400)
        self.assertEqual(self.request.review_events.count(), 3)

    def test_rejected_undo_only_changes_review_status(self):
        self.assertEqual(self.review('reject').status_code, 200)
        before = self.fee.amount_paid
        self.assertEqual(self.undo().status_code, 200)
        self.fee.refresh_from_db(); self.request.refresh_from_db()
        self.assertEqual(self.fee.amount_paid, before)
        self.assertEqual(self.request.status, 'pending')
        self.assertEqual(FeeTransaction.objects.filter(fee_payment=self.fee).count(), 1)
        self.assertTrue(FeePaymentReviewEvent.objects.filter(payment_request=self.request, action='undo_rejection').exists())

    def test_non_admin_cannot_undo_or_read_admin_requests(self):
        self.approve()
        self.client.force_authenticate(self.normal)
        self.assertEqual(self.undo().status_code, 403)
        self.assertEqual(self.client.get('/api/fees/payment-requests/').status_code, 403)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, 'approved')

    def test_later_approval_and_other_pending_request_block_undo(self):
        self.approve()
        second = FeePaymentRequest.objects.create(student=self.student, fee_payment=self.fee, amount=3000, installment_number=2, notes='SECOND')
        self.assertEqual(self.undo().status_code, 409)
        self.approve(second)
        self.assertEqual(self.undo().status_code, 409)
        self.assertEqual(self.undo(second).status_code, 200)
        self.assertEqual(self.undo().status_code, 409)
        self.assertEqual(self.review('reject', second).status_code, 200)
        self.assertEqual(self.undo().status_code, 200)

    def test_unique_historical_transaction_can_be_linked_at_undo(self):
        self.approve()
        transaction = self.request.recorded_transactions.get()
        FeeTransaction.objects.filter(pk=transaction.pk).update(payment_request=None)
        self.assertEqual(self.undo().status_code, 200)
        transaction.refresh_from_db()
        self.assertEqual(transaction.payment_request_id, self.request.id)
        self.assertIsNotNone(transaction.voided_at)

    def test_ambiguous_historical_transaction_is_not_guessed(self):
        self.approve()
        transaction = self.request.recorded_transactions.get()
        FeeTransaction.objects.filter(pk=transaction.pk).update(payment_request=None)
        FeeTransaction.objects.create(fee_payment=self.fee, amount=3000, notes=self.request.notes, payment_mode='cash', collected_by=self.admin)
        self.assertEqual(self.undo().status_code, 409)
        self.fee.refresh_from_db()
        self.assertEqual(self.fee.amount_paid, 4000)
        self.assertFalse(FeeTransaction.objects.filter(voided_at__isnull=False).exists())

    def test_unverifiable_history_is_left_unchanged(self):
        self.approve()
        transaction = self.request.recorded_transactions.get()
        FeeTransaction.objects.filter(pk=transaction.pk).update(payment_request=None, paid_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.undo().status_code, 409)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, 'approved')

    def test_rejected_request_cannot_reopen_settled_installment(self):
        self.approve()
        old = FeePaymentRequest.objects.create(student=self.student, fee_payment=self.fee, amount=3000, installment_number=1, status='rejected')
        self.assertEqual(self.undo(old).status_code, 409)

    def test_pending_request_cannot_be_undone(self):
        self.assertEqual(self.undo().status_code, 409)
        self.assertFalse(FeePaymentReviewEvent.objects.exists())

    def test_undo_updates_financial_report_without_rewriting_academic_snapshot(self):
        from .api_views import _completion_report_payload
        self.approve()
        completed = CompletedStudent.objects.create(original_student_id=str(self.student.id), student_id=self.student.student_id,
            first_name=self.student.first_name, date_of_birth=self.student.date_of_birth, batch_id=str(self.batch.pk),
            batch_number=self.batch.batch_number, batch_start_date=self.batch.start_date, batch_end_date=self.batch.end_date,
            course_name=self.batch.course_name.course_name)
        original = _completion_report_payload(completed)
        self.assertEqual(original['fees']['amount_paid'], 4000)
        completed.refresh_from_db()
        self.assertEqual(self.undo().status_code, 200)
        updated = _completion_report_payload(completed)
        self.assertEqual(updated['fees']['amount_paid'], 1000)
        self.assertEqual([item['amount'] for item in updated['fees']['payment_history']], [1000])
        self.assertEqual(updated['sessions'], original['sessions'])
        completed.refresh_from_db()
        self.assertEqual(completed.report_snapshot, original)
