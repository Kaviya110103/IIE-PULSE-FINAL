from decimal import Decimal
from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_date


def validated_installment_due_date(value, minimum=None):
    try:
        due = parse_date(str(value or ''))
    except (TypeError, ValueError):
        due = None
    if not due:
        raise ValueError('Choose a valid due date.')
    if minimum and due < minimum:
        raise ValueError(f'Due date must be on or after {minimum.strftime("%d/%m/%Y")}.')
    return due


def minimum_installment_due_date(fee, number, approved_requests):
    dates = []
    for request in approved_requests:
        if request.installment_number is None or request.installment_number >= number:
            continue
        due = getattr(fee, f'installment_{request.installment_number}_due_date', None)
        if due:
            dates.append(due)
        if request.reviewed_at:
            paid_date = timezone.localdate(request.reviewed_at) if timezone.is_aware(request.reviewed_at) else request.reviewed_at.date()
            dates.append(paid_date)
    return max(dates) + timedelta(days=1) if dates else None


def payment_schedule(fee, approved, pending=False):
    if fee.payment_plan == 'full':
        numbers = [1]
        amounts = [fee.balance]
        final_number = 1
    elif fee.payment_plan == 'installments':
        # Null preserves the old two-planned-installment contract on existing records.
        final_number = 4 if fee.installment_3_amount is not None else 3
        numbers = list(range(1, final_number + 1))
        amounts = []
        carry = Decimal('0')
        for number in numbers[:-1]:
            due = max((getattr(fee, f'installment_{number}_amount') or Decimal('0')) + carry, Decimal('0'))
            amounts.append(approved.get(number, min(due, fee.balance)))
            carry = due - approved[number] if number in approved else Decimal('0')
        amounts.append(fee.balance if all(n in approved or amounts[n - 1] == 0 for n in numbers[:-1]) else Decimal('0'))
    else:
        return [], None, None

    candidate = next((n for n in numbers if n not in approved and amounts[n - 1] > 0), None)
    next_number = candidate if not pending and fee.balance > 0 else None
    rows = [{
        'number': n,
        'amount': float(approved.get(n, amounts[n - 1])),
        'due_date': getattr(fee, f'installment_{n}_due_date'),
        'status': 'approved' if n in approved else 'pending' if pending and n == candidate else 'available' if n == next_number else 'locked',
    } for n in numbers]
    return rows, next_number, final_number
