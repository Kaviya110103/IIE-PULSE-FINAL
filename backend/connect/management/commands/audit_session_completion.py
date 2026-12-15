from django.core.management.base import BaseCommand
from django.db.models import Count, Q

from connect.models import CourseSession, DailySessionCompletion, StudentSessionStatus, Student_Session_Progress


class Command(BaseCommand):
    help = 'Read-only audit of session completion inconsistencies; never changes records.'

    def add_arguments(self, parser):
        parser.add_argument('--batch-id', type=int, help='Limit the audit to one batch')

    def handle(self, *args, **options):
        sessions = CourseSession.objects.order_by('batch_id', 'session_number', 'id')
        if options['batch_id']:
            sessions = sessions.filter(batch_id=options['batch_id'])

        duplicates = sessions.values('batch_id', 'session_number').annotate(count=Count('id')).filter(count__gt=1)
        for row in duplicates:
            self.stdout.write(
                f"DUPLICATE batch={row['batch_id']} number={row['session_number']} count={row['count']}"
            )

        for session in sessions.iterator():
            issues = []
            if session.staff_completed and not session.completed_date:
                issues.append('staff completed without date')
            if not session.staff_completed and session.completed_date:
                issues.append('staff incomplete with date')

            progress = Student_Session_Progress.objects.filter(session=session)
            statuses = StudentSessionStatus.objects.filter(session=session)
            confirmed = progress.filter(Q(completed=True) | Q(student_status='completed')).count()
            confirmed += statuses.filter(student_status='completed').count()
            if not session.staff_completed and confirmed:
                issues.append(f'{confirmed} student confirmation row(s) without trainer completion')

            stale = progress.exclude(staff_completed=session.staff_completed).count()
            stale += statuses.exclude(staff_completed=session.staff_completed).count()
            if stale:
                issues.append(f'{stale} student trainer-status row(s) disagree')

            if issues:
                first_audit = DailySessionCompletion.objects.filter(
                    session=session, completed=True
                ).order_by('completed_at').values_list('completed_at', flat=True).first()
                self.stdout.write(
                    f'SESSION id={session.id} batch={session.batch_id} number={session.session_number} '
                    f'staff_completed={session.staff_completed} completed_date={session.completed_date} '
                    f'first_positive_audit={first_audit} issues={"; ".join(issues)}'
                )
