from .models import Batches, Courses


def resolve_certificate_course(completed, batch=None):
    """Return only a persisted link, a recorded batch, or one exact course match."""
    if getattr(completed, 'certificate_course_id', None):
        return completed.certificate_course, 'linked'
    batch_number = str(getattr(completed, 'batch_number', '') or '').strip()
    if batch and batch_number and str(getattr(batch, 'batch_number', '')).strip().casefold() != batch_number.casefold():
        batch = None
    if batch is None:
        batch_id = str(getattr(completed, 'batch_id', '') or '')
        if batch_id.isdigit():
            batch = Batches.objects.filter(pk=int(batch_id)).select_related('course_name').first()
            if batch and batch_number and str(batch.batch_number).strip().casefold() != batch_number.casefold():
                batch = None
        if batch is None and batch_number:
            matches = list(Batches.objects.filter(batch_number=batch_number).select_related('course_name')[:2])
            batch = matches[0] if len(matches) == 1 else None
    if batch and batch.course_name_id:
        return batch.course_name, 'batch'
    name = str(getattr(completed, 'course_name', '') or getattr(completed, 'course', '') or '').strip()
    matches = list(Courses.objects.filter(course_name__iexact=name)[:2]) if name else []
    if len(matches) == 1:
        return matches[0], 'exact_name'
    return None, 'ambiguous' if matches else 'unresolved'
