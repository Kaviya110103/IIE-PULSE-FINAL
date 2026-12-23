from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from .certificate_duration import certificate_duration, duration_to_hours


class CertificateDurationTests(SimpleTestCase):
    def test_month_week_and_day_formulas(self):
        for duration, expected in [('1 month', 32), ('2 months', 64), ('3 months', 96), ('6 months', 192), ('4 weeks', 32), ('1 week', 8), ('14 days', 16), ('10 days', '11.43'), ('1.5 MONTHS', 48)]:
            with self.subTest(duration=duration):
                self.assertEqual(duration_to_hours(duration), Decimal(expected))

    def test_missing_or_ambiguous_formats_are_rejected(self):
        for value in (None, '', '3', '0 months', '-1 months', '2 to 3 months', 'unknown'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                duration_to_hours(value)

    def test_issued_hours_do_not_change_when_course_changes(self):
        completed = SimpleNamespace(certificate_total_hours=Decimal('120'), certificate_course_duration='2 months')
        batch = SimpleNamespace(course_name_id=1, course_name=SimpleNamespace(duration='6 months'))
        self.assertEqual(certificate_duration(completed, batch), ('2 months', Decimal('120')))

    def test_saved_historical_duration_does_not_need_live_batch(self):
        completed = SimpleNamespace(certificate_total_hours=None, report_snapshot={'course_batch': {'course_duration': '3 months'}})
        self.assertEqual(certificate_duration(completed), ('3 months', Decimal('96')))

    def test_course_duration_not_batch_timing_controls_hours(self):
        completed = SimpleNamespace(certificate_total_hours=None, report_snapshot=None)
        batch = SimpleNamespace(course_name_id=1, course_name=SimpleNamespace(duration='2 months'), batch_timing=None)
        self.assertEqual(certificate_duration(completed, batch), ('2 months', Decimal('64')))
