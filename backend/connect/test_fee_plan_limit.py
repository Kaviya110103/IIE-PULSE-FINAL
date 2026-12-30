from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.utils import timezone

from .api_views import _course_enrollment_fee_defaults


class FeePlanLimitTests(SimpleTestCase):
    def fee_defaults(self, fee, plan='installments', discount='0', registration='0'):
        course = SimpleNamespace(id=1, course_name='Test course', fee=Decimal(fee))
        remaining = Decimal(fee) - Decimal(discount) - Decimal(registration)
        return _course_enrollment_fee_defaults(course, {'1': {
            'payment_plan': plan,
            'eligible_discount': discount,
            'registration_amount': registration,
            'installment_1_amount': str(remaining),
            'installment_1_due_date': str(timezone.localdate()),
            'installment_2_due_date': str(timezone.localdate()),
        }})

    def test_installments_rejected_at_and_below_limit(self):
        for fee in ('0', '10000', '18899.99', '18900'):
            with self.subTest(fee=fee), self.assertRaisesMessage(ValueError, 'above 18,900'):
                self.fee_defaults(fee)

    def test_full_payment_allowed_at_and_below_limit(self):
        for fee in ('0', '10000', '18900'):
            with self.subTest(fee=fee):
                result = self.fee_defaults(fee, plan='full')
                self.assertEqual(result['installment_1_amount'], Decimal(fee))
                self.assertIsNone(result['installment_2_amount'])
                self.assertIsNone(result['installment_2_due_date'])

    def test_installments_allowed_above_limit(self):
        result = self.fee_defaults('18900.01')
        self.assertEqual(result['installment_1_amount'], Decimal('9450.00'))
        self.assertEqual(result['installment_2_amount'], Decimal('9450.01'))

    def test_limit_uses_course_fee_before_discount_and_registration(self):
        result = self.fee_defaults('20000', discount='2000', registration='5000')
        self.assertEqual(result['installment_1_amount'], Decimal('6500'))
        self.assertEqual(result['installment_2_amount'], Decimal('6500'))

    def test_full_payment_still_optional_above_limit(self):
        self.assertEqual(self.fee_defaults('20000', plan='full')['payment_plan'], 'full')

    def test_legacy_details_without_new_plan_are_not_changed(self):
        course = SimpleNamespace(id=1, course_name='Existing course', fee=Decimal('10000'))
        result = _course_enrollment_fee_defaults(course)
        self.assertNotIn('payment_plan', result)
