import re
from decimal import Decimal, ROUND_HALF_UP

from .models import Courses


def certificate_course_parts(completed, batch=None):
    name = str(completed.course_name or completed.course or '').strip()
    if batch and batch.course_name_id:
        course = batch.course_name
        name = name or course.course_name
    else:
        matches = list(Courses.objects.filter(course_name__iexact=name)[:2]) if name else []
        course = matches[0] if len(matches) == 1 else None
    # Titles remain editable for issued certificates; retain the snapshot if the course is unavailable.
    if course is None and completed.certificate_course_label:
        saved = completed.certificate_course_label
        suffix = f' ({name})'
        if name and saved.endswith(suffix):
            return saved[:-len(suffix)], name
        return '', saved
    title = str(course.title or '').strip() if course else ''
    return title, name or 'Course'


def certificate_course_label(completed, batch=None):
    title, name = certificate_course_parts(completed, batch)
    return f'{title} ({name})' if title else name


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
