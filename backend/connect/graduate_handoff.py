from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Batches, CompletedStudent, Employee


def _assigned_trainer(batch, employee_id):
    return bool(batch and employee_id and (
        batch.faculty_id == employee_id or batch.trainer_assignments.filter(trainer_id=employee_id).exists()
    ))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def complete_graduate_handoff(request, student_id):
    trainer = Employee.objects.filter(user=request.user).first()
    if not trainer or str(trainer.designation or '').strip().lower() not in ('mentor', 'trainer'):
        return Response({'error': 'Only a graduating batch trainer can complete this handoff.'}, status=403)
    try:
        graduate = CompletedStudent.objects.select_for_update().get(pk=student_id, completion_type='full')
    except CompletedStudent.DoesNotExist:
        return Response({'error': 'Graduate not found.'}, status=404)
    batch = Batches.objects.filter(pk=int(graduate.batch_id)).first() if str(graduate.batch_id or '').isdigit() else None
    if not batch:
        batch = Batches.objects.filter(batch_number=graduate.batch_number).first()
    owner = graduate.graduated_from_trainer_id
    shared_batch = _assigned_trainer(batch, trainer.id) and (not owner or _assigned_trainer(batch, owner))
    if owner != trainer.id and not shared_batch:
        return Response({'error': 'You can only complete graduates from your own graduating batch.'}, status=403)
    already_ready = (graduate.counselor_handoff_at is not None or not graduate.counselor_handoff_required
                     or graduate.certificate_generated_at is not None)
    if not already_ready:
        if graduate.total_sessions_count <= 0 or graduate.completed_sessions_count != graduate.total_sessions_count:
            return Response({'error': 'The saved graduation record does not confirm all sessions. Please review the report.'}, status=409)
        graduate.counselor_handoff_at = timezone.now()
        graduate.counselor_handoff_by = request.user
        graduate.save(update_fields=['counselor_handoff_at', 'counselor_handoff_by'])
    return Response({
        'success': True, 'message': 'Student is available in counsellor Completed Students.',
        'completed_student_id': graduate.id, 'counselor_handoff_at': graduate.counselor_handoff_at,
        'already_completed': already_ready,
        'counselor_handoff_complete': True,
    })
