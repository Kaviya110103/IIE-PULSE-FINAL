from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Batches, Employee, ReassignedStudentRecord, StudentBatchPause, Students
from .permissions import is_admin_user
from .student_counts import active_students_for_batch


def batch_actor(user, batch, write=False):
    employee = Employee.objects.filter(user=user).first()
    if is_admin_user(user):
        return True, employee
    current = employee and (batch.faculty_id == employee.id or batch.trainer_assignments.filter(trainer=employee).exists())
    previous = not write and employee and ReassignedStudentRecord.objects.filter(source_batch=batch, previous_trainer=employee).exists()
    return bool(current or previous), employee


def pause_data(record):
    return {
        'id': record.id, 'student_id': record.student_id, 'student_code': record.student.student_id,
        'student_name': f'{record.student.first_name} {record.student.last_name or ""}'.strip(),
        'batch_id': record.batch_id, 'batch_name': record.batch.batch_code or record.batch.batch_number,
        'course_name': record.batch.course_name.course_name if record.batch.course_name else '',
        'trainer_name': f'{record.trainer.first_name} {record.trainer.last_name or ""}'.strip() if record.trainer else '',
        'branch': record.batch.branch, 'kind': record.kind, 'reason': record.reason,
        'start_date': record.start_date, 'duration_days': record.duration_days, 'end_date': record.end_date,
        'created_at': record.created_at, 'reactivated_at': record.reactivated_at,
        'is_active': record.reactivated_at is None,
        'is_scheduled': record.reactivated_at is None and record.start_date > timezone.localdate(),
    }


def related_pauses():
    return StudentBatchPause.objects.select_related('student', 'batch', 'batch__course_name', 'trainer')


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def batch_student_pauses(request, batch_id):
    batch = get_object_or_404(Batches, pk=batch_id)
    allowed, _ = batch_actor(request.user, batch)
    if not allowed:
        return Response({'error': 'You do not have access to this batch.'}, status=403)
    records = related_pauses().filter(batch=batch, reactivated_at__isnull=True)
    return Response({'results': [pause_data(record) for record in records]})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def create_student_pause(request, batch_id, student_id):
    batch = get_object_or_404(Batches, pk=batch_id)
    allowed, employee = batch_actor(request.user, batch, write=True)
    if not allowed:
        return Response({'error': 'Only the current batch trainers can change this status.'}, status=403)
    student = get_object_or_404(Students.objects.select_for_update(), pk=student_id)
    if not active_students_for_batch(batch).filter(pk=student.pk).exists():
        return Response({'error': 'This student is not currently assigned to this batch.'}, status=409)
    if StudentBatchPause.objects.filter(active_key=f'{student.id}:{batch.id}').exists():
        return Response({'error': 'Reactivate the existing Hold or Long Leave before creating another.'}, status=409)
    kind = request.data.get('kind')
    if kind not in ('hold', 'long_leave'):
        return Response({'error': 'Choose Hold or Long Leave.'}, status=400)
    reason = str(request.data.get('reason') or '').strip()
    if (kind == 'hold' and not reason) or len(reason) > 2000:
        return Response({'error': 'Enter a hold reason (maximum 2,000 characters).'}, status=400)
    try:
        start = parse_date(str(request.data.get('start_date') or ''))
    except (TypeError, ValueError):
        start = None
    if not start:
        return Response({'error': 'Choose a valid start date.'}, status=400)
    duration = None
    end = None
    if kind == 'long_leave':
        raw = str(request.data.get('duration_days') or '')
        if not raw.isdigit() or not 1 <= int(raw) <= 3650:
            return Response({'error': 'Enter a duration between 1 and 3,650 days.'}, status=400)
        duration = int(raw)
        try:
            end = start + timedelta(days=duration - 1)
        except OverflowError:
            return Response({'error': 'The leave end date is out of range.'}, status=400)
    record = StudentBatchPause.objects.create(
        student=student, batch=batch, kind=kind, reason=reason, start_date=start,
        duration_days=duration, end_date=end, trainer=employee or batch.faculty,
        created_by=request.user, active_key=f'{student.id}:{batch.id}',
    )
    return Response(pause_data(record), status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def reactivate_student_pause(request, batch_id, student_id):
    batch = get_object_or_404(Batches, pk=batch_id)
    allowed, _ = batch_actor(request.user, batch, write=True)
    if not allowed:
        return Response({'error': 'Only the current batch trainers can reactivate this student.'}, status=403)
    get_object_or_404(Students.objects.select_for_update(), pk=student_id)
    record = related_pauses().filter(active_key=f'{student_id}:{batch_id}').first()
    if not record or str(request.data.get('pause_id')) != str(record.id):
        return Response({'error': 'This status has changed. Refresh the student list.'}, status=409)
    record.reactivated_at = timezone.now()
    record.reactivated_by = request.user
    record.active_key = None
    record.save(update_fields=['reactivated_at', 'reactivated_by', 'active_key'])
    return Response(pause_data(record))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_student_pauses(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)
    kind = request.query_params.get('kind', 'hold')
    if kind not in ('hold', 'long_leave'):
        return Response({'error': 'Invalid status filter.'}, status=400)
    records = related_pauses().filter(kind=kind)
    if request.query_params.get('include_reactivated') != '1':
        records = records.filter(reactivated_at__isnull=True)
    search = str(request.query_params.get('search') or '').strip()
    for term in search.split():
        records = records.filter(Q(student__first_name__icontains=term) | Q(student__last_name__icontains=term) |
                                 Q(student__student_id__icontains=term) | Q(batch__batch_code__icontains=term) |
                                 Q(batch__batch_number__icontains=term) | Q(batch__branch__icontains=term) |
                                 Q(trainer__first_name__icontains=term) | Q(trainer__last_name__icontains=term) |
                                 Q(batch__course_name__course_name__icontains=term))
    return Response({'results': [pause_data(record) for record in records]})
