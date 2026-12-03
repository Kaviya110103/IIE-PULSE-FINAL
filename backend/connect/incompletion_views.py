from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import CertificateIncompletion, CompletedStudent, Employee, Students
from .permissions import is_admin_user


class ReportInput(serializers.Serializer):
    completed_student_id = serializers.IntegerField(min_value=1)
    comment = serializers.CharField(trim_whitespace=True, allow_blank=False)
    counselor_id = serializers.IntegerField(min_value=1, required=False)


class ReplyInput(serializers.Serializer):
    reply = serializers.CharField(trim_whitespace=True, allow_blank=False)


def report_data(report):
    student = report.completed_student
    return {
        'id': report.pk, 'completed_student_id': student.pk,
        'student_name': student.full_name.strip(), 'student_id': student.student_id,
        'course_name': student.course_name, 'comment': report.comment,
        'reply': report.reply, 'reported_at': report.reported_at,
        'replied_at': report.replied_at,
        'counselor_name': f'{report.counselor.first_name} {report.counselor.last_name or ""}'.strip(),
        'certificate_generated_at': student.certificate_generated_at,
        'status': 'resolved' if student.certificate_generated_at else ('replied' if report.replied_at else 'open'),
    }


def counselor_candidates(completed):
    # Prefer the stable student ID; numeric legacy IDs may otherwise collide.
    student = Students.objects.filter(student_id=completed.student_id).first()
    if student is None:
        query = Q(student_id=completed.original_student_id)
        if str(completed.original_student_id).isdigit():
            query |= Q(pk=int(completed.original_student_id))
        matches = list(Students.objects.filter(query)[:2])
        student = matches[0] if len(matches) == 1 else None
    counselors = Employee.objects.filter(designation__iexact='counselor', user__is_active=True)
    if student:
        if student.enrollment_counselor_id:
            return counselors.filter(pk=student.enrollment_counselor_id)
        requests = student.completion_requests.all()
        batch_requests = requests.filter(batch__batch_number=completed.batch_number)
        if batch_requests.exists():
            requests = batch_requests
        associated = counselors.filter(pk__in=requests.values('counselor_id'))
        if associated.exists():
            return associated
        if student.assigned_staff_id and counselors.filter(pk=student.assigned_staff_id).exists():
            return counselors.filter(pk=student.assigned_staff_id)
    branch = student.branch if student else completed.branch
    return counselors.filter(branch__iexact=branch) if branch else counselors.none()


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def certificate_incompletion(request):
    admin = is_admin_user(request.user)
    counselor = Employee.objects.filter(user=request.user, designation__iexact='counselor').first()
    if not admin and (request.method == 'POST' or counselor is None):
        return Response({'error': 'Admin access required.' if request.method == 'POST' else 'Admin or counselor access required.'}, status=403)
    if request.method == 'GET':
        reports = CertificateIncompletion.objects.select_related('completed_student', 'counselor')
        if not admin:
            reports = reports.filter(counselor=counselor)
        return Response([report_data(report) for report in reports])
    data = ReportInput(data=request.data)
    data.is_valid(raise_exception=True)
    with transaction.atomic():
        completed = get_object_or_404(CompletedStudent.objects.select_for_update(), pk=data.validated_data['completed_student_id'], completion_type='full')
        if completed.certificate_generated_at:
            return Response({'error': 'Certificate has already been issued.'}, status=400)
        candidates = list(counselor_candidates(completed))
        selected = data.validated_data.get('counselor_id')
        recipient = next((item for item in candidates if item.pk == selected), None) if selected else (candidates[0] if len(candidates) == 1 else None)
        if recipient is None:
            return Response({
                'error': 'Select a counselor from the available candidates.' if candidates else 'No counselor association is available for this student.',
                'counselor_candidates': [{'id': item.pk, 'name': f'{item.first_name} {item.last_name or ""}'.strip()} for item in candidates],
            }, status=400)
        report = CertificateIncompletion.objects.create(completed_student=completed, counselor=recipient, reported_by=request.user, comment=data.validated_data['comment'])
        return Response(report_data(report), status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def reply_certificate_incompletion(request, pk):
    counselor = Employee.objects.filter(user=request.user, designation__iexact='counselor').first()
    if counselor is None:
        return Response({'error': 'Assigned counselor access required.'}, status=403)
    data = ReplyInput(data=request.data)
    data.is_valid(raise_exception=True)
    with transaction.atomic():
        report_ref = get_object_or_404(CertificateIncompletion, pk=pk, counselor=counselor)
        completed = CompletedStudent.objects.select_for_update().get(pk=report_ref.completed_student_id)
        if completed.certificate_generated_at:
            return Response({'error': 'Certificate has already been issued.'}, status=400)
        report = get_object_or_404(CertificateIncompletion.objects.select_for_update(), pk=pk, counselor=counselor)
        if report.replied_at:
            return Response({'error': 'This report has already been answered.'}, status=400)
        report.reply = data.validated_data['reply']
        report.replied_at = timezone.now()
        report.save(update_fields=['reply', 'replied_at'])
        return Response(report_data(report))
