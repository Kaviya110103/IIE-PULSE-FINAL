from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .fee_schedule import payment_schedule, minimum_installment_due_date, validated_installment_due_date
from .models import FeePayment, FeePaymentRequest, FeePaymentReviewEvent, FeeTransaction
from .permissions import is_admin_user


def linked_approval_transaction(request):
    linked = list(request.recorded_transactions.filter(voided_at__isnull=True).select_for_update()[:2])
    if linked:
        if len(linked) != 1:
            raise ValueError('Multiple payment transactions are linked. Manual review is required.')
        return linked[0]
    # Old approvals had no request FK. Link only a unique, reciprocal match to the original audit fields.
    if not request.reviewed_at or not request.reviewed_by_id:
        raise ValueError('The original approval transaction cannot be verified. Manual review is required.')
    window = timedelta(seconds=10)
    matches = list(FeeTransaction.objects.select_for_update().filter(
        fee_payment_id=request.fee_payment_id, payment_request__isnull=True, voided_at__isnull=True,
        amount=request.amount, payment_mode=request.payment_mode, collected_by_id=request.reviewed_by_id,
        notes=request.notes or 'Student payment request approved',
        paid_at__gte=request.reviewed_at - window, paid_at__lte=request.reviewed_at + window,
    )[:2])
    if len(matches) != 1:
        raise ValueError('The original approval transaction cannot be uniquely verified. Manual review is required.')
    match = matches[0]
    reciprocal = FeePaymentRequest.objects.filter(
        fee_payment_id=request.fee_payment_id, status='approved', amount=match.amount,
        payment_mode=match.payment_mode, reviewed_by_id=match.collected_by_id,
        notes=request.notes, reviewed_at__gte=match.paid_at - window, reviewed_at__lte=match.paid_at + window,
    ).count()
    if reciprocal != 1:
        raise ValueError('The historical payment match is ambiguous. Manual review is required.')
    return match


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def undo_fee_payment_review(request, request_id):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)
    try:
        payment_request = FeePaymentRequest.objects.select_for_update().get(pk=request_id)
    except FeePaymentRequest.DoesNotExist:
        return Response({'error': 'Payment request not found.'}, status=404)
    if payment_request.status not in ('approved', 'rejected'):
        return Response({'error': 'Only an approved or rejected request can be undone.'}, status=409)
    fee = FeePayment.objects.select_for_update().get(pk=payment_request.fee_payment_id)
    if fee.requests.filter(status='pending').exclude(pk=payment_request.pk).exists():
        return Response({'error': 'Resolve the other Pending request for this fee before undoing this review.'}, status=409)
    other_approved = fee.requests.filter(status='approved').exclude(pk=payment_request.pk)
    number = payment_request.installment_number
    if number and other_approved.filter(installment_number__gte=number).exists():
        return Response({'error': 'Undo later installment approvals first.'}, status=409)
    original_status = payment_request.status
    recorded_transaction = None
    if original_status == 'approved':
        try:
            recorded_transaction = linked_approval_transaction(payment_request)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=409)
        if recorded_transaction.fee_payment_id != fee.id or recorded_transaction.amount != payment_request.amount or recorded_transaction.payment_mode != payment_request.payment_mode:
            return Response({'error': 'The approval transaction does not match this request. Manual review is required.'}, status=409)
        if payment_request.amount <= 0 or fee.amount_paid - payment_request.amount < fee.registration_amount:
            return Response({'error': 'The paid total cannot be safely reversed. Manual review is required.'}, status=409)
        fee.amount_paid -= payment_request.amount
        fee.balance = fee.total_fee - fee.amount_paid
    if payment_request.amount <= 0 or payment_request.amount > fee.balance:
        return Response({'error': 'This request no longer fits the outstanding balance and cannot return to Pending.'}, status=409)
    if fee.payment_plan != 'legacy':
        approved_requests = list(other_approved)
        approved = {item.installment_number: item.amount for item in approved_requests if item.installment_number is not None}
        _, next_number, _ = payment_schedule(fee, approved)
        if number != next_number:
            return Response({'error': 'This installment is not the next available payment. Review earlier installments first.'}, status=409)
        try:
            validated_installment_due_date(getattr(fee, f'installment_{number}_due_date'), minimum_installment_due_date(fee, number, approved_requests))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=409)
    if recorded_transaction:
        recorded_transaction.payment_request = payment_request
        recorded_transaction.voided_at = timezone.now()
        recorded_transaction.voided_by = request.user
        recorded_transaction.save(update_fields=['payment_request', 'voided_at', 'voided_by'])
        fee.save(update_fields=['amount_paid', 'balance', 'is_fully_paid', 'updated_at'])
    FeePaymentReviewEvent.objects.create(
        payment_request=payment_request, actor=request.user,
        action='undo_approval' if original_status == 'approved' else 'undo_rejection',
        from_status=original_status, to_status='pending', amount=payment_request.amount,
        transaction=recorded_transaction, previous_reviewed_at=payment_request.reviewed_at,
        previous_reviewed_by=payment_request.reviewed_by,
    )
    payment_request.status = 'pending'
    payment_request.reviewed_at = None
    payment_request.reviewed_by = None
    payment_request.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
    return Response({'success': True, 'message': 'Review undone. Payment request moved to Pending.', 'new_balance': float(fee.balance)})
