from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.utils import timezone

from .api_views import _course_enrollment_fee_defaults
from .fee_schedule import payment_schedule, minimum_installment_due_date


class FourInstallmentTests(SimpleTestCase):
    def test_first_due_date_has_no_previous_payment_restriction(self):
        self.assertIsNone(minimum_installment_due_date(self.fee(), 1, []))

    def test_next_date_must_follow_previous_due_and_recorded_payment(self):
        fee = self.fee()
        approved = [SimpleNamespace(installment_number=1, reviewed_at=timezone.make_aware(datetime(2027, 1, 5, 12)))]
        self.assertEqual(minimum_installment_due_date(fee, 2, approved), date(2027, 1, 6))
        fee.installment_1_due_date = date(2027, 1, 10)
        self.assertEqual(minimum_installment_due_date(fee, 2, approved), date(2027, 1, 11))

    def fee(self, third='100', balance='300'):
        return SimpleNamespace(
            payment_plan='installments', balance=Decimal(balance),
            installment_1_amount=Decimal('100'), installment_2_amount=Decimal('100'),
            installment_3_amount=Decimal(third) if third is not None else None,
            **{f'installment_{n}_due_date': date(2027, 1, n) for n in range(1, 5)},
        )

    def test_new_schedule_has_three_planned_and_fourth_reserved(self):
        rows, available, final = payment_schedule(self.fee(), {})
        self.assertEqual([r['amount'] for r in rows], [100, 100, 100, 0])
        self.assertEqual((available, final), (1, 4))

    def test_underpayment_carries_into_next_installment(self):
        rows, available, _ = payment_schedule(self.fee(balance='250'), {1: Decimal('50')})
        self.assertEqual([r['amount'] for r in rows], [50, 150, 100, 0])
        self.assertEqual(available, 2)

    def test_advance_payment_reduces_next_installment(self):
        rows, available, _ = payment_schedule(self.fee(balance='150'), {1: Decimal('150')})
        self.assertEqual([r['amount'] for r in rows], [150, 50, 100, 0])
        self.assertEqual(available, 2)

    def test_pending_approval_locks_next_payment(self):
        rows, available, _ = payment_schedule(self.fee(), {}, pending=True)
        self.assertIsNone(available)
        self.assertEqual(rows[0]['status'], 'pending')
        self.assertEqual(rows[1]['status'], 'locked')

    def test_fourth_uses_remaining_balance_only_after_three_approvals(self):
        rows, available, final = payment_schedule(self.fee(balance='60'), {1: Decimal('80'), 2: Decimal('80'), 3: Decimal('80')})
        self.assertEqual((available, final, rows[3]['amount']), (4, 4, 60))

    def test_full_payment_early_closes_schedule(self):
        _, available, _ = payment_schedule(self.fee(balance='0'), {1: Decimal('300')})
        self.assertIsNone(available)

    def test_old_three_payment_contract_preserved(self):
        rows, available, final = payment_schedule(self.fee(third=None, balance='20'), {1: Decimal('80'), 2: Decimal('100')})
        self.assertEqual((len(rows), available, final, rows[2]['amount']), (3, 3, 3, 20))

    def test_saved_custom_split_and_due_dates_are_retained(self):
        course = SimpleNamespace(id=1, fee=Decimal('31900'), course_name='Test')
        today = str(timezone.localdate())
        override = {
            'payment_plan': 'installments', 'eligible_discount': '900', 'registration_amount': '954',
            'installment_1_amount': '12000', 'installment_2_amount': '9000', 'installment_3_amount': '9046',
            **{f'installment_{n}_due_date': today for n in (1, 2, 3)},
        }
        saved = _course_enrollment_fee_defaults(course, {'1': override})
        self.assertEqual([saved[f'installment_{n}_amount'] for n in (1, 2, 3)], [Decimal('12000'), Decimal('9000'), Decimal('9046')])
        self.assertEqual(str(saved['installment_3_due_date']), today)
        override['installment_1_amount'] = '12000.50'
        override['installment_3_amount'] = '9045.50'
        with self.assertRaisesMessage(ValueError, 'whole rupee'):
            _course_enrollment_fee_defaults(course, {'1': override})
        override['installment_1_amount'] = '12000'
        override['installment_3_amount'] = '9000'
        with self.assertRaisesMessage(ValueError, 'must total the balance'):
            _course_enrollment_fee_defaults(course, {'1': override})

    def test_invalid_third_date_is_rejected(self):
        course = SimpleNamespace(id=1, fee=Decimal('30000'), course_name='Test')
        override = {'payment_plan': 'installments', **{f'installment_{n}_amount': '10000' for n in (1, 2, 3)},
                    'installment_1_due_date': '2099-01-01', 'installment_2_due_date': '2099-02-01', 'installment_3_due_date': '2099-01-01'}
        with self.assertRaisesMessage(ValueError, 'third installment due date'):
            _course_enrollment_fee_defaults(course, {'1': override})
