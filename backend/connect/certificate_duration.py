import re
from decimal import Decimal, ROUND_HALF_UP

from .models import Courses


def duration_to_hours(duration):
    """Use 8 hours/week and 4 weeks/month, independent of batch timing."""
    match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*(months?|weeks?|days?)\s*', str(duration or ''), re.I)
    if not match:
        raise ValueError('Set a valid course duration such as 3 months or 4 weeks before issuing this certificate.')
    amount = Decimal(match[1])
    unit = match[2].lower()
    weeks = amount * 4 if unit.startswith('month') else amount if unit.startswith('week') else amount / 7
    hours = (weeks * 8).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if hours <= 0 or hours > Decimal('99999999.99'):
        raise ValueError('Course duration must produce a positive, valid certificate hour total.')
    return hours


def certificate_duration(completed, batch=None):
    if completed.certificate_total_hours is not None:
        if completed.certificate_total_hours <= 0:
            raise ValueError('The saved certificate hour total is invalid.')
        return completed.certificate_course_duration, completed.certificate_total_hours

    snapshot = completed.report_snapshot or {}
    stored = snapshot.get('course_batch', {}).get('course_duration') if isinstance(snapshot, dict) else None
    if stored:
        return stored, duration_to_hours(stored)

    if batch and batch.course_name_id:
        course = batch.course_name
    else:
        # Match the completed course, not the student's current course/batch.
        name = str(completed.course_name or completed.course or '').strip()
        courses = list(Courses.objects.filter(course_name__iexact=name)[:2]) if name else []
        if len(courses) != 1:
            raise ValueError('The original course cannot be uniquely identified for this certificate.')
        course = courses[0]
    return course.duration, duration_to_hours(course.duration)
