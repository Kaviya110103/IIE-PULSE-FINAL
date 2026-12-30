from datetime import datetime
from decimal import Decimal

from django.utils import timezone

from .fee_schedule import payment_schedule
from .models import FeePayment, StudentBatchEnrollment, StudentCourseEnrollment


def display_date(value):
    if not value:
        return ''
    if isinstance(value, datetime) and timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime('%d/%m/%Y')


def completion_fee_records(student, batch=None, completed=None):
    if student is None:
        return []
    fees = FeePayment.objects.filter(student=student).select_related('batch', 'batch__course_name').prefetch_related('transactions', 'requests')
    if batch:
        fees = fees.filter(batch=batch)
    elif completed and completed.batch_number:
        # Never attach a different/current course's fees to a historical report.
        fees = fees.filter(batch__batch_number=completed.batch_number)
    else:
        return []

    records = []
    for fee in fees.order_by('created_at', 'id'):
        assignment = StudentBatchEnrollment.objects.filter(student=student, batch=fee.batch).select_related('course_enrollment').order_by('-is_active', 'id').first()
        enrollment = assignment.course_enrollment if assignment else None
        if enrollment is None and fee.batch.course_name_id:
            enrollment = StudentCourseEnrollment.objects.filter(student=student, course_id=fee.batch.course_name_id).first()
        requests = list(fee.requests.all())
        approved = {request.installment_number: request.amount for request in requests if request.status == 'approved' and request.installment_number is not None}
        schedule, _, final = payment_schedule(fee, approved, any(request.status == 'pending' for request in requests))
        for row in schedule:
            matches = [request for request in requests if request.status == 'approved' and request.installment_number == row['number']]
            row['label'] = 'Full payment' if fee.payment_plan == 'full' else f"Installment {row['number']}"
            row['due_date'] = display_date(row['due_date'])
            row['planned_amount'] = float(getattr(fee, f"installment_{row['number']}_amount", None) or 0)
            row['paid_amount'] = float(sum((request.amount for request in matches), Decimal('0')))
            row['payment_dates'] = [display_date(request.reviewed_at) for request in matches if request.reviewed_at]
            if fee.payment_plan == 'installments' and row['number'] == final and row['status'] == 'locked' and row['amount'] == 0:
                row['status'] = 'reserved'
        records.append({
            'fee_id': fee.id,
            'course_name': fee.batch.course_name.course_name if fee.batch.course_name else '',
            'batch_code': fee.batch.batch_code or fee.batch.batch_number,
            'course_fee': float(enrollment.course_fee) if enrollment and enrollment.course_fee is not None else None,
            'discount_amount': float(enrollment.eligible_discount) if enrollment else None,
            'actual_fee': float(fee.total_fee),
            'registration_amount': float(fee.registration_amount),
            'registration_date': display_date(student.created_at) if fee.registration_amount > 0 else '',
            'payable_fee': float(max(fee.total_fee - fee.registration_amount, Decimal('0'))),
            'amount_paid': float(fee.amount_paid),
            'balance': float(fee.balance),
            'payment_plan': fee.payment_plan,
            'payment_plan_label': {'full': 'Full payment', 'installments': 'Installments'}.get(fee.payment_plan, 'Not recorded'),
            'final_installment': final,
            'schedule': schedule,
            'transactions': [{
                'amount': float(tx.amount), 'payment_date': display_date(tx.paid_at),
                'payment_mode': tx.payment_mode.replace('_', ' ').title(), 'notes': tx.notes or '',
            } for tx in sorted(fee.transactions.all(), key=lambda tx: (tx.paid_at, tx.id)) if tx.voided_at is None],
        })
    return records
