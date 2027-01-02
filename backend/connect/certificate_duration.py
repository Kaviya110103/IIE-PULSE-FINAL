import re
from decimal import Decimal, ROUND_HALF_UP

from .certificate_courses import resolve_certificate_course


def _certificate_course(completed, batch=None):
    return resolve_certificate_course(completed, batch)[0]


def certificate_course_parts(completed, batch=None):
    name = str(completed.course_name or completed.course or '').strip()
    course = _certificate_course(completed, batch)
    if course:
        name = name or course.course_name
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
    course = _certificate_course(completed, batch)
    snapshot = getattr(completed, 'report_snapshot', None) or {}
    stored = snapshot.get('course_batch', {}).get('course_duration') if isinstance(snapshot, dict) else None
    duration = getattr(completed, 'certificate_course_duration', '') or stored or (course.duration if course else '')
    configured = getattr(course, 'total_hours', None)
    # Course hours are deliberately live for both newly issued and existing certificates.
    if configured is not None:
        hours = Decimal(configured)
        if not hours.is_finite() or hours <= 0 or hours > 99999999 or hours != hours.to_integral_value():
            raise ValueError('Set a positive whole number for the course Total Hours.')
        return duration, hours
    if duration:
        return duration, duration_to_hours(duration)
    # A deleted historical course may have only its originally verified hour total left.
    saved = getattr(completed, 'certificate_total_hours', None)
    if saved is not None and Decimal('0') < saved <= Decimal('99999999.99'):
        return '', saved
    if course is None:
        raise ValueError('This historical certificate is not linked to a unique course. Ask an administrator to verify its course mapping; setting hours on a different course will not resolve it.')
    raise ValueError('The original course duration is unavailable. Set Total Hours on the linked course before viewing this certificate.')
