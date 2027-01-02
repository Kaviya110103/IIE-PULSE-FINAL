import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from connect.certificate_courses import resolve_certificate_course
from connect.models import CompletedStudent, Courses


class Command(BaseCommand):
    help = 'Preview historical certificate course links; writes require --apply and --backup-confirmed.'

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument('--auto', action='store_true', help='Only link uniquely resolvable records; report all unresolved records.')
        mode.add_argument('--completed-id', type=int, action='append', help='An explicitly reviewed graduate record ID; may be repeated.')
        parser.add_argument('--course-id', type=int)
        parser.add_argument('--expect-course-name', help='Required historical name guard for an explicit mapping.')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--backup-confirmed', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        if options['apply'] and not options['backup_confirmed']:
            raise CommandError('Take and verify a complete database backup first, then pass --backup-confirmed.')
        if options['auto'] and (options['course_id'] or options['expect_course_name']):
            raise CommandError('--course-id and --expect-course-name are only for explicit mappings.')
        if options['completed_id'] and (not options['course_id'] or not options['expect_course_name']):
            raise CommandError('Explicit mappings require --course-id and --expect-course-name.')
        target = None
        if options['course_id']:
            target = Courses.objects.filter(pk=options['course_id']).first()
            if not target:
                raise CommandError('Target course does not exist.')
        qs = CompletedStudent.objects.filter(completion_type='full').order_by('pk')
        if options['completed_id']:
            qs = qs.filter(pk__in=options['completed_id'])
        if options['apply']:
            qs = qs.select_for_update()
        records = list(qs)
        if options['completed_id'] and {row.pk for row in records} != set(options['completed_id']):
            raise CommandError('One or more reviewed full-completion records do not exist; nothing changed.')
        plan, changes = [], []
        for completed in records:
            resolved, source = resolve_certificate_course(completed)
            course = target or resolved
            status = 'already_linked' if completed.certificate_course_id else 'ready' if course else source
            if target:
                name = str(completed.course_name or completed.course or '').strip()
                if name != options['expect_course_name'].strip():
                    status = 'name_conflict'
                elif resolved and resolved.pk != target.pk:
                    status = 'course_conflict'
            plan.append({
                'completed_id': completed.pk, 'student_id': completed.student_id,
                'historical_course': completed.course_name or completed.course,
                'course_id': course.pk if course else None, 'course_name': course.course_name if course else None,
                'configured_hours': course.total_hours if course else None,
                'source': 'explicit_review' if target else source, 'status': status,
            })
            if status == 'ready':
                changes.append((completed.pk, course.pk))
        report = {'mode': 'apply' if options['apply'] else 'preview', 'records': plan, 'ready': len(changes), 'changed': 0}
        if any(row['status'].endswith('_conflict') for row in plan):
            self.stdout.write(json.dumps(report, indent=2))
            raise CommandError('Conflicting evidence found; no mappings were changed.')
        if options['apply']:
            for completed_id, course_id in changes:
                report['changed'] += CompletedStudent.objects.filter(pk=completed_id, certificate_course__isnull=True).update(certificate_course_id=course_id)
        self.stdout.write(json.dumps(report, indent=2))
