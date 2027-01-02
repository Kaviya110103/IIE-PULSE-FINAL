import csv
import io
import json
import re
import calendar
import mimetypes
import zipfile
import xml.etree.ElementTree as ET
import uuid
import base64
from pathlib import Path
from html import escape
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.db.models import Q, Count, Prefetch, Sum
from django.db.models.functions import Lower, Trim
from django.db import DatabaseError, IntegrityError, OperationalError
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated, AllowAny, IsAdminUser
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from connect.permissions import is_admin_user, is_staff_employee
from connect.student_counts import (
    active_students_for_batch,
    active_students_for_branch,
    active_students_for_staff,
    active_students_queryset,
    assigned_students_for_branch,
    branch_values as count_branch_values,
    canonical_branch_count_rows,
    completed_students_for_branch,
    completed_students_for_staff,
    completed_students_queryset,
    counselor_ready_completed_students,
)
from connect.push import EXPO_TOKEN_RE, queue_all_public_push, queue_public_push, queue_student_push
# Add this import at the top with your other imports
from django.contrib.auth.decorators import login_required
from datetime import datetime, timedelta
import PyPDF2
from django.db import transaction  # Add this at the top of your views.py
from django.core import signing
from django.utils.crypto import salted_hmac
from django.core.cache import cache, caches
from django.conf import settings
from django.core.files.base import ContentFile
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.core.mail import EmailMultiAlternatives
import os
import random
import logging
import threading
import requests
import shutil
import subprocess
import tempfile
from decimal import Decimal, InvalidOperation, ROUND_DOWN

# Logger for exception capture
logger = logging.getLogger(__name__)


def get_portal_url(request=None):
    configured_url = getattr(settings, 'APP_PORTAL_URL', '').rstrip('/')
    if configured_url:
        return configured_url
    if request is not None:
        return request.build_absolute_uri('/').rstrip('/')
    return ''

# -- BREVO EMAIL HELPER -------------------------------------------------------
def send_brevo_email(to_email, subject, html_content, text_content="", attachments=None):
    api_key = os.getenv('BREVO_API_KEY', getattr(settings, 'BREVO_API_KEY', ''))
    from_email = os.getenv('DEFAULT_FROM_EMAIL', getattr(settings, 'DEFAULT_FROM_EMAIL', ''))
    from_name = 'IIE Pulse'

    if not api_key:
        raise RuntimeError('BREVO_API_KEY is not configured')
    if not from_email:
        raise RuntimeError('DEFAULT_FROM_EMAIL is not configured')

    recipients = to_email if isinstance(to_email, list) else [to_email]
    payload = {
        'sender': {'email': from_email, 'name': from_name},
        'to': [{'email': email} for email in recipients if email],
        'subject': subject,
        'htmlContent': html_content,
    }
    if text_content:
        payload['textContent'] = text_content
    if attachments:
        payload['attachment'] = [
            {
                'name': item['filename'],
                'content': base64.b64encode(item['content']).decode('ascii'),
            }
            for item in attachments
            if item.get('filename') and item.get('content')
        ]

    response = requests.post(
        'https://api.brevo.com/v3/smtp/email',
        headers={
            'accept': 'application/json',
            'api-key': api_key,
            'content-type': 'application/json',
        },
        json=payload,
        timeout=20,
    )

    if response.status_code >= 400:
        logger.error(
            'Brevo email failed status=%s response=%s',
            response.status_code,
            response.text,
        )
        response.raise_for_status()

    print(f"Brevo email sent to {recipients}: {subject}")
    logger.info('Brevo email sent to %s subject=%s', recipients, subject)
    return response.json() if response.content else {}


def send_smtp_email(to_email, subject, html_content, text_content="", attachments=None):
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '')
    host_user = getattr(settings, 'EMAIL_HOST_USER', '')
    host_password = getattr(settings, 'EMAIL_HOST_PASSWORD', '')

    if not from_email:
        raise RuntimeError('DEFAULT_FROM_EMAIL is not configured')
    if not host_user:
        raise RuntimeError('EMAIL_HOST_USER is not configured')
    if not host_password:
        raise RuntimeError('EMAIL_HOST_PASSWORD is not configured')

    recipients = to_email if isinstance(to_email, list) else [to_email]
    recipients = [email for email in recipients if email]
    if not recipients:
        raise RuntimeError('Email recipient is required')

    msg = EmailMultiAlternatives(subject, text_content or '', from_email, recipients)
    if html_content:
        msg.attach_alternative(html_content, 'text/html')
    for item in attachments or []:
        if item.get('filename') and item.get('content'):
            msg.attach(item['filename'], item['content'], item.get('mimetype', 'application/octet-stream'))
    sent_count = msg.send(fail_silently=False)
    logger.info('SMTP email sent to %s subject=%s count=%s', recipients, subject, sent_count)
    return {'sent': sent_count}


def send_configured_email(to_email, subject, html_content, text_content="", attachments=None):
    api_key = os.getenv('BREVO_API_KEY', getattr(settings, 'BREVO_API_KEY', ''))
    if api_key:
        return send_brevo_email(to_email, subject, html_content, text_content, attachments=attachments)
    return send_smtp_email(to_email, subject, html_content, text_content, attachments=attachments)


def send_email_async(subject, message, recipient_list, attachments=None, html_content=None):
    """
    Send email asynchronously through the configured email provider. Errors are
    logged but do not fail the caller.
    """
    from_email = os.getenv('DEFAULT_FROM_EMAIL', getattr(settings, 'DEFAULT_FROM_EMAIL', ''))
    if not from_email:
        raise RuntimeError('DEFAULT_FROM_EMAIL is not configured')

    def send_in_thread():
        try:
            send_configured_email(
                to_email=recipient_list,
                subject=subject,
                html_content=html_content or f"<pre style=\"font-family: Arial, sans-serif; white-space: pre-wrap;\">{escape(message)}</pre>",
                text_content=message,
                attachments=attachments,
            )
        except Exception as e:
            print(f"Email error: {e}")
            logger.exception("Failed to send Brevo email to %s", recipient_list)

    thread = threading.Thread(target=send_in_thread, daemon=True)
    thread.start()


from .models import (
    Courses, Employee, Batches, Students, BatchTrainerAssignment, StudentCourseEnrollment, StudentBatchEnrollment,
    StudentAttendance, StudyMaterial, StudyMaterialAssignment, QuizTest, Question, AssignedTest, UserActivity,
    StudentLoginRatingEvent,
    StaffLeaveRequest, StudentLeaveApplication, SupportRequest, StudentSupportRequest,
    CourseSession, DailySessionCompletion, StudentSessionStatus, Student_Session_Progress, DoubtResponse, SessionNotification,
    Announcement, CounselorAnnouncement, CounselorLeaveRequest, CounselorSupportRequest,
    Quiz, QuizQuestion, QuizAttempt, QuizAnswer,
    CompletedStudent, CertificateGenerationRequest, ReassignedStudentRecord, SessionCompletionRequest, TestResult, FeePayment, FeeTransaction, FeePaymentRequest,
    GalleryItem, AwardItem, CourseOffer, CourseOfferInterest, VlogItem, NewsItem, CalendarEvent, Referral,
    PublicUser, PublicUserActivity, PublicPracticeResult,
    StudentChallenge, StudentChallengeDay,
)
from .serializers import (
    CourseSerializer, EmployeeSerializer,
    BatchSerializer, StudentSerializer,
    AttendanceSerializer, StudyMaterialSerializer, TestSerializer,
    QuestionSerializer, AssignedTestSerializer, StaffLeaveRequestSerializer,
    StudentLeaveApplicationSerializer, SupportRequestSerializer,
    StudentSupportRequestSerializer, CourseSessionSerializer,
    AnnouncementSerializer, CounselorLeaveRequestSerializer,
    CounselorSupportRequestSerializer, QuizSerializer, QuizQuestionSerializer,
    QuizAttemptSerializer, CompletedStudentSerializer,
    SessionCompletionRequestSerializer, LoginSerializer,
    GalleryItemSerializer, AwardItemSerializer, CourseOfferSerializer, VlogItemSerializer, NewsItemSerializer,
    CalendarEventSerializer, ReferralSerializer, CounselorAnnouncementSerializer, strip_unsupported_mysql_chars,
    StudentChallengeSummarySerializer, StudentChallengeDaySerializer,
    StudentChallengeHistorySerializer, StudentChallengeSubmitSerializer,
)
from .services.challenge_service import (
    ChallengeValidationError,
    get_or_create_session_challenge_day,
    get_or_create_today_challenge_day,
    get_or_create_student_challenge,
    get_student_challenge_sessions,
    get_student_course_batch_pairs,
    submit_challenge_day,
)
from .services.challenge_ai import ChallengeAIError, generate_questions_for_completed_session


def get_tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token)}


MSG91_WIDGET_BASE_URL = 'https://control.msg91.com/api/v5/widget'
OTP_SEND_COOLDOWN_SECONDS = 60
OTP_SEND_LIMIT_PER_HOUR = 5
OTP_VERIFY_LIMIT = 5
OTP_REQUEST_TTL_SECONDS = 10 * 60
OTP_VERIFY_TTL_SECONDS = 15 * 60
OTP_HOUR_SECONDS = 60 * 60


def get_client_ip(request):
    forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', 'unknown')


def normalize_indian_mobile(value):
    digits = re.sub(r'\D+', '', str(value or ''))
    if len(digits) == 10:
        return f'91{digits}'
    if len(digits) == 12 and digits.startswith('91'):
        return digits
    return ''


def display_mobile(normalized_mobile):
    if normalized_mobile and len(normalized_mobile) == 12 and normalized_mobile.startswith('91'):
        return normalized_mobile[2:]
    return normalized_mobile or ''


def cache_counter(key, timeout):
    value = cache.get(key)
    if value is None:
        cache.set(key, 1, timeout=timeout)
        return 1
    try:
        value = int(value) + 1
    except (TypeError, ValueError):
        value = 1
    cache.set(key, value, timeout=timeout)
    return value


def check_msg91_config():
    widget_id = getattr(settings, 'MSG91_WIDGET_ID', '').strip()
    auth_token = getattr(settings, 'MSG91_AUTH_TOKEN', '').strip()
    if not widget_id or not auth_token:
        return None, None, Response(
            {'error': 'OTP login is temporarily unavailable. Please contact support.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return widget_id, auth_token, None


def find_active_student_by_mobile(normalized_mobile):
    matched_students = []
    for student in Students.objects.select_related('user').filter(user__isnull=False):
        if normalize_indian_mobile(student.mobile_no) == normalized_mobile:
            matched_students.append(student)

    if not matched_students:
        return None, Response({'error': 'No active student account found for this mobile number.'}, status=404)

    if len(matched_students) > 1:
        return None, Response(
            {'error': 'Multiple student accounts use this mobile number. Please contact support.'},
            status=409,
        )

    student = matched_students[0]
    if not student.user or not student.user.is_active:
        return None, Response({'error': 'This student account is inactive. Please contact support.'}, status=403)

    return student, None


def build_student_login_payload(user, student, device_id=''):
    record_user_login(user, 'student', student=student, device_id=device_id)
    return {
        **get_tokens_for_user(user),
        'user_type': 'student',
        'student_id': student.student_id,
        'student_pk': student.id,
        'name': f"{student.first_name} {student.last_name or ''}".strip(),
    }


def msg91_post(endpoint, payload, timeout=15):
    response = requests.post(
        f'{MSG91_WIDGET_BASE_URL}{endpoint}',
        json=payload,
        headers={'Content-Type': 'application/json'},
        timeout=timeout,
    )
    response.raise_for_status()
    try:
        return response.json()
    except ValueError:
        return {}


def redact_msg91_debug_value(value, secrets=None):
    text = str(value or '')
    for secret in secrets or []:
        if secret:
            text = text.replace(str(secret), '[REDACTED]')
    text = re.sub(r'\b91(\d{2})\d{6}(\d{2})\b', r'91\1******\2', text)
    text = re.sub(r'\b(\d{2})\d{6}(\d{2})\b', r'\1******\2', text)
    return text


def msg91_verify_access_token(auth_token, access_token, timeout=15):
    response = requests.post(
        f'{MSG91_WIDGET_BASE_URL}/verifyAccessToken',
        data={'authkey': auth_token, 'access-token': access_token},
        timeout=timeout,
    )
    response.raise_for_status()
    try:
        return response.json()
    except ValueError:
        return {}


def extract_nested_value(data, names):
    if isinstance(data, dict):
        for key, value in data.items():
            if str(key).lower().replace('_', '').replace('-', '') in names and value:
                return value
        for value in data.values():
            found = extract_nested_value(value, names)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = extract_nested_value(item, names)
            if found:
                return found
    return None


def extract_msg91_req_id(data):
    return extract_nested_value(data, {'reqid', 'requestid'})


def extract_msg91_access_token(data):
    token = extract_nested_value(data, {'accesstoken', 'access_token', 'token', 'jwttoken'})
    if token:
        return str(token)
    message = data.get('message') if isinstance(data, dict) else None
    if isinstance(message, str) and len(message) > 20 and '.' in message:
        return message
    return None


def extract_msg91_verified_mobile(data):
    value = extract_nested_value(data, {'identifier', 'mobile', 'mobileno', 'phonenumber', 'phone', 'number'})
    return normalize_indian_mobile(value)


ACTIVITY_TIMEOUT = timedelta(minutes=5)
SINGLE_DEVICE_LOGIN_MESSAGE = (
    'You are already logged in on another device. Please logout from that device and login again.'
)


def close_stale_activity_sessions(qs=None):
    now = timezone.now()
    cutoff = now - ACTIVITY_TIMEOUT
    stale_qs = qs or UserActivity.objects.all()
    stale_qs = stale_qs.filter(
        logout_time__isnull=True,
        last_seen__lt=cutoff,
    )

    for activity_id, last_seen in stale_qs.values_list('id', 'last_seen'):
        logout_at = last_seen + ACTIVITY_TIMEOUT if last_seen else cutoff
        UserActivity.objects.filter(id=activity_id, logout_time__isnull=True).update(
            logout_time=logout_at,
            last_seen=logout_at,
        )


def _request_device_id(request):
    return str(request.data.get('device_id') or request.headers.get('X-IIE-Device-ID') or '').strip()[:120]


def has_active_user_session(user, device_id=''):
    try:
        close_stale_activity_sessions(UserActivity.objects.filter(user=user))
        sessions = UserActivity.objects.filter(
            user=user,
            logout_time__isnull=True,
        )
        # Older activity rows predate device IDs. Treat those as a same-device
        # relogin so the new client can take ownership cleanly.
        return sessions.exclude(device_id=device_id).exclude(device_id='').exists() if device_id else sessions.exists()
    except Exception:
        logger.exception("Failed to check active user session for user_id=%s", getattr(user, 'id', None))
        return False


def single_device_login_conflict_response(user, device_id=''):
    if has_active_user_session(user, device_id):
        return Response({'error': SINGLE_DEVICE_LOGIN_MESSAGE}, status=409)
    return None


def record_user_login(user, user_type, employee=None, student=None, device_id=''):
    now = timezone.now()
    try:
        close_stale_activity_sessions(UserActivity.objects.filter(user=user))
        active_sessions = UserActivity.objects.filter(
            user=user,
            logout_time__isnull=True,
        )
        if user_type == 'student' and device_id:
            active_sessions.filter(Q(device_id=device_id) | Q(device_id='')).update(logout_time=now, last_seen=now)
        elif active_sessions.exists():
            logger.warning("Blocked duplicate active login activity for user_id=%s", getattr(user, 'id', None))
            return
        UserActivity.objects.create(
            user=user,
            user_type=user_type,
            employee=employee,
            student=student,
            login_time=now,
            last_seen=now,
            device_id=device_id,
        )
        if user_type == 'student' and student:
            record_student_login_rating_event(user, student, 'login', now)
    except Exception:
        logger.exception("Failed to record user login for user_id=%s", getattr(user, 'id', None))


def record_student_login_rating_event(user, student, event_type, occurred_at=None):
    if not user or not student:
        return False
    try:
        StudentLoginRatingEvent.objects.create(
            user=user,
            student=student,
            event_type=event_type,
            occurred_at=occurred_at or timezone.now(),
        )
        return True
    except (DatabaseError, OperationalError):
        logger.warning("Student login rating event table is unavailable. Run migrations.")
        return False
    except Exception:
        logger.exception("Failed to record student login rating event for student_id=%s", getattr(student, 'id', None))
        return False


def record_user_logout(user):
    try:
        activity = UserActivity.objects.filter(
            user=user,
            logout_time__isnull=True,
        ).order_by('-login_time').first()
        if activity:
            now = timezone.now()
            activity.logout_time = now
            activity.last_seen = now
            activity.save(update_fields=['logout_time', 'last_seen'])
    except Exception:
        logger.exception("Failed to record user logout for user_id=%s", getattr(user, 'id', None))


def get_week_start(day=None):
    current_day = day or timezone.localdate()
    return current_day - timedelta(days=current_day.weekday())


def get_local_datetime_range(start_date, days):
    start_dt = timezone.make_aware(datetime.combine(start_date, datetime.min.time()))
    end_dt = timezone.make_aware(datetime.combine(start_date + timedelta(days=days), datetime.min.time()))
    return start_dt, end_dt


def sync_student_login_rating_events_from_activity(student, start_date, week_end):
    try:
        start_dt, end_dt = get_local_datetime_range(start_date, (week_end - start_date).days + 1)
        activity_qs = UserActivity.objects.filter(
            student=student,
            user_type='student',
            login_time__gte=start_dt,
            login_time__lt=end_dt,
        ).values('user_id', 'login_time')

        created = 0
        for item in activity_qs:
            exists = StudentLoginRatingEvent.objects.filter(
                student=student,
                event_type='login',
                occurred_at=item['login_time'],
            ).exists()
            if exists:
                continue
            StudentLoginRatingEvent.objects.create(
                user_id=item['user_id'],
                student=student,
                event_type='login',
                occurred_at=item['login_time'],
            )
            created += 1
        return created
    except (DatabaseError, OperationalError):
        return 0


def build_student_weekly_login_rating(student, week_start=None):
    start_date = week_start or get_week_start()
    rating_days = [start_date + timedelta(days=offset) for offset in range(5)]
    week_end = start_date + timedelta(days=6)
    activity_counts = {day: 0 for day in rating_days}

    try:
        sync_student_login_rating_events_from_activity(student, start_date, week_end)
        start_dt, end_dt = get_local_datetime_range(start_date, 7)
        event_qs = StudentLoginRatingEvent.objects.filter(
            student=student,
            occurred_at__gte=start_dt,
            occurred_at__lt=end_dt,
        ).values('occurred_at')
        for item in event_qs:
            event_day = timezone.localtime(item['occurred_at']).date()
            if event_day in activity_counts:
                activity_counts[event_day] += 1
    except (DatabaseError, OperationalError):
        start_dt, end_dt = get_local_datetime_range(start_date, 7)
        activity_qs = UserActivity.objects.filter(
            student=student,
            user_type='student',
            login_time__gte=start_dt,
            login_time__lt=end_dt,
        ).values('login_time')
        for item in activity_qs:
            login_day = timezone.localtime(item['login_time']).date()
            if login_day in activity_counts:
                activity_counts[login_day] += 1

    days = []
    today = timezone.localdate()
    deducted_stars = 0
    for day in rating_days:
        activity_count = activity_counts.get(day, 0)
        is_applicable_day = day <= today
        deducted = bool(is_applicable_day and activity_count < 2)
        if deducted:
            deducted_stars += 1
        days.append({
            'date': day.isoformat(),
            'day': day.strftime('%a'),
            'login_count': activity_count,
            'activity_count': activity_count,
            'earned': bool(is_applicable_day and not deducted),
            'deducted': deducted,
        })
    stars = max(0, 5 - deducted_stars)

    return {
        'week_start': start_date.isoformat(),
        'week_end': week_end.isoformat(),
        'stars': stars,
        'max_stars': 5,
        'days': days,
    }


def get_current_student_for_request(request):
    try:
        return Students.objects.get(user=request.user)
    except Students.DoesNotExist:
        return None


def prepare_activity_monitoring_queryset(qs):
    close_stale_activity_sessions(qs)
    return qs


def get_active_students_queryset():
    try:
        return active_students_queryset()
    except DatabaseError:
        logger.exception("Database error while querying fully completed students")
        return Students.objects.none()


def apply_activity_date_filters(qs, params):
    date_from = parse_date(params.get('date_from') or '')
    date_to = parse_date(params.get('date_to') or '')
    if date_from:
        start_at = timezone.make_aware(datetime.combine(date_from, datetime.min.time()))
        qs = qs.filter(login_time__gte=start_at)
    if date_to:
        end_at = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
        qs = qs.filter(login_time__lt=end_at)
    return qs


def format_employee_activity(activity):
    employee = activity.employee
    return {
        'id': activity.id,
        'name': f"{employee.first_name} {employee.last_name or ''}".strip() if employee else activity.user.username,
        'email': employee.email if employee else activity.user.email,
        'staff_id': employee.staff_id if employee else '',
        'designation': employee.designation if employee else '',
        'branch': employee.branch if employee else '',
        'login_time': activity.login_time,
        'logout_time': activity.logout_time,
        'last_seen': activity.last_seen,
    }


def format_student_activity(activity):
    student = activity.student
    staff = student.assigned_staff if student else None
    return {
        'id': activity.id,
        'name': f"{student.first_name} {student.last_name or ''}".strip() if student else activity.user.username,
        'email': student.email if student else activity.user.email,
        'student_id': student.student_id if student else '',
        'branch': student.branch if student else '',
        'staff_id': staff.id if staff else None,
        'staff_name': f"{staff.first_name} {staff.last_name or ''}".strip() if staff else '',
        'login_time': activity.login_time,
        'logout_time': activity.logout_time,
        'last_seen': activity.last_seen,
    }


def build_monitoring_pdf_response(title, subtitle, columns, rows, filename):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.graphics.shapes import Circle, Drawing, Rect, String, Wedge
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    def pdf_text(value):
        if value is None or value == '':
            return '-'
        if hasattr(value, 'isoformat'):
            try:
                value = timezone.localtime(value)
            except Exception:
                pass
            return value.strftime('%d %b %Y, %I:%M %p')
        return str(value)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'MonitoringTitle',
        parent=styles['Title'],
        fontName='Helvetica-Bold',
        fontSize=18,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#0f1b2d'),
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        'MonitoringSubtitle',
        parent=styles['Normal'],
        fontSize=9,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#64748b'),
        spaceAfter=12,
    )
    cell_style = ParagraphStyle(
        'MonitoringCell',
        parent=styles['Normal'],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor('#0f172a'),
    )
    header_style = ParagraphStyle(
        'MonitoringHeaderCell',
        parent=cell_style,
        fontName='Helvetica-Bold',
        textColor=colors.white,
    )

    data = [[Paragraph(label, header_style) for label, _ in columns]]
    for row in rows:
        data.append([Paragraph(pdf_text(row.get(key)), cell_style) for _, key in columns])

    if len(data) == 1:
        data.append([Paragraph('No records found', cell_style)] + [''] * (len(columns) - 1))

    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1572e8')),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#d9e2ec')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))

    generated_at = timezone.localtime(timezone.now()).strftime('%d %b %Y, %I:%M %p')
    logo_path = Path(settings.BASE_DIR) / 'connect' / 'assets' / 'IIE.png'
    header_left = ''
    if logo_path.exists():
        header_left = Image(str(logo_path), width=28 * mm, height=18 * mm)

    header = Table(
        [[
            header_left,
            [
                Paragraph(title, title_style),
                Paragraph(f"{subtitle} | Generated: {generated_at} | Records: {len(rows)}", subtitle_style),
            ],
            '',
        ]],
        colWidths=[35 * mm, None, 35 * mm],
    )
    header.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))

    story = [
        header,
        Spacer(1, 4),
        table,
    ]
    doc.build(story)
    buffer.seek(0)

    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def generate_staff_id():
    """Generate unique Staff ID based on highest existing EMP number"""

    staff_ids = Employee.objects.values_list('staff_id', flat=True)

    max_num = 0

    for sid in staff_ids:
        match = re.search(r'EMP(\d+)', str(sid))
        if match:
            max_num = max(max_num, int(match.group(1)))

    return f"EMP{max_num + 1:04d}"

import re

def generate_batch_number(branch):
    """Generate unique branch-specific batch number using highest existing number"""
    branch_prefix_map = {
        '100ft': '100FT',
        'hopes': 'HOPES',
        'kuniyamuthur': 'KUNIYA',
        'kunniyamuthur': 'KUNIYA',
    }

    prefix = branch_prefix_map.get(branch.lower(), 'BAT')

    if prefix == 'BAT':
        pattern = 'BAT'
    else:
        pattern = f'{prefix}-BAT'

    existing_numbers = Batches.objects.filter(
        batch_number__startswith=pattern
    ).values_list('batch_number', flat=True)

    max_num = 0

    for batch_number in existing_numbers:
        match = re.search(r'BAT(\d+)$', str(batch_number))
        if match:
            max_num = max(max_num, int(match.group(1)))

    next_num = max_num + 1

    if prefix == 'BAT':
        return f'BAT{next_num:04d}'

    return f'{prefix}-BAT{next_num:03d}'


def _batch_code_part(value, fallback='Batch', max_length=40):
    cleaned = re.sub(r'[^A-Za-z0-9]+', '', str(value or '').strip())
    return (cleaned or fallback)[:max_length]


def _batch_time_code(batch_timing):
    match = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(AM|PM)', str(batch_timing or ''), re.IGNORECASE)
    if not match:
        return 'TIME'
    hour, minute, suffix = match.groups()
    minute = minute if minute and minute != '00' else ''
    return f"{int(hour)}{minute}{suffix.upper()}"


def _trainer_name_for_code(trainer):
    if not trainer:
        return 'Trainer'
    return f"{trainer.first_name or ''}{trainer.last_name or ''}" or getattr(trainer.user, 'username', '') or 'Trainer'


def generate_batch_code(course, trainer, start_date, batch_timing, exclude_batch_id=None):
    if isinstance(start_date, str):
        try:
            start_date = datetime.strptime(start_date[:10], '%Y-%m-%d').date()
        except ValueError:
            start_date = None
    month = start_date.strftime('%b').upper() if start_date else 'MONTH'
    course_name = getattr(course, 'course_name', None) or str(course or 'Course')
    base = '-'.join([
        _batch_time_code(batch_timing),
        month,
        _batch_code_part(course_name, 'Course'),
        _batch_code_part(_trainer_name_for_code(trainer), 'Trainer'),
    ])
    candidate = base
    suffix = 2
    qs = Batches.objects.all()
    if exclude_batch_id:
        qs = qs.exclude(id=exclude_batch_id)
    while qs.filter(batch_code__iexact=candidate).exists():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def parse_course_duration(duration):
    value = str(duration or '').strip().lower()
    match = re.fullmatch(r'([1-9]\d*)\s*(day|days|month|months)', value)
    if not match:
        raise ValueError('Selected course has missing or invalid duration. Please update the course duration first.')
    return int(match.group(1)), match.group(2)


def add_calendar_months(start, months):
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day)


def calculate_batch_end_date(course, start_date_value):
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', str(start_date_value or '')):
        raise ValueError('Enter a valid batch start date in YYYY-MM-DD format.')
    try:
        start = datetime.strptime(str(start_date_value), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        raise ValueError('Enter a valid batch start date in YYYY-MM-DD format.')

    amount, unit = parse_course_duration(getattr(course, 'duration', ''))
    if unit.startswith('month'):
        return add_calendar_months(start, amount)
    return start + timedelta(days=amount)


def _attendance_day_summary(records):
    by_date = {}
    for record in records:
        if not record.date:
            continue
        day = by_date.setdefault(record.date, {'present': False, 'absent': False})
        status_value = str(record.status or '').strip().lower()
        if status_value == 'present':
            day['present'] = True
        elif status_value == 'absent':
            day['absent'] = True
    total_days = len(by_date)
    present_days = sum(1 for day in by_date.values() if day['present'])
    absent_days = total_days - present_days
    return {
        'total_attendance': total_days,
        'present_count': present_days,
        'absent_count': absent_days,
        'attendance_percentage': round((present_days / total_days * 100) if total_days else 0, 1),
    }


def _attendance_summary_for_student(student, course_id=None):
    qs = StudentAttendance.objects.filter(student=student).select_related('batch')
    if course_id:
        qs = qs.filter(batch__course_name_id=course_id)
    return _attendance_day_summary(qs)

def generate_student_id(branch):
    branch_prefix_map = {
        '100ft': '100FT',
        'hopes': 'HOPES',
        'kuniyamuthur': 'KUNIYA',
        'kunniyamuthur': 'KUNIYA',
    }

    prefix = branch_prefix_map.get((branch or '').lower(), 'STU')
    legacy_pattern = f"{prefix}-STU"
    current_pattern = f"IIE-{prefix}-STU"

    # Keep the sequence continuous while moving new IDs to the IIE-prefixed
    # format. Existing student records retain their original IDs.
    existing_ids = Students.objects.filter(
        Q(student_id__startswith=legacy_pattern) |
        Q(student_id__startswith=current_pattern)
    ).values_list('student_id', flat=True)

    max_number = 0

    for sid in existing_ids:
        match = re.search(r'STU(\d+)$', sid)
        if match:
            max_number = max(max_number, int(match.group(1)))

    next_number = max_number + 1
    return f"IIE-{prefix}-STU{next_number:03d}"

# -- AUTH ---------------------------------------------------------------------

class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)

        username = serializer.validated_data['username'].strip().lower()
        password = serializer.validated_data['password']
        user_type = serializer.validated_data['user_type']

        if user_type == 'student':
            student_id_query = Q(student_id__iexact=username)
            if not username.upper().startswith('IIE-'):
                # Continue accepting an old printed ID after the database
                # records have been moved to the IIE-prefixed format.
                student_id_query |= Q(student_id__iexact=f'IIE-{username}')
            student = Students.objects.filter(
                student_id_query |
                Q(email__iexact=username) |
                Q(user__username__iexact=username)
            ).select_related('user').first()
            if student and student.user:
                username = student.user.username

        user = authenticate(username=username, password=password)

        if user is None:
            return Response({'error': 'Invalid username or password.'}, status=401)

        if user_type == 'admin':
            if not (user.is_superuser or user.is_staff):
                return Response({'error': "No admin privileges."}, status=403)
            return Response({**get_tokens_for_user(user), 'user_type': 'admin', 'username': user.username, 'name': user.username})

        elif user_type == 'employee':
            try:
                employee = Employee.objects.get(user=user)
            except Employee.DoesNotExist:
                return Response({'error': 'Employee account not found.'}, status=403)
            record_user_login(user, 'employee', employee=employee)
            return Response({
                **get_tokens_for_user(user),
                'user_type': 'employee',
                'designation': employee.designation,
                'employee_id': employee.id,
                'name': f"{employee.first_name} {employee.last_name or ''}".strip(),
                'branch': employee.branch,
            })

        elif user_type == 'student':
            try:
                student = Students.objects.get(user=user)
            except Students.DoesNotExist:
                return Response({'error': 'Student account not found.'}, status=403)
            device_id = _request_device_id(request)
            conflict = single_device_login_conflict_response(user, device_id)
            if conflict is not None:
                return conflict
            return Response(build_student_login_payload(user, student, device_id))

        return Response({'error': 'Invalid user type.'}, status=400)


class StudentOtpSendView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        widget_id, auth_token, config_error = check_msg91_config()
        if config_error:
            return config_error

        normalized_mobile = normalize_indian_mobile(request.data.get('mobile_no'))
        if not normalized_mobile:
            return Response({'error': 'Enter a valid 10-digit mobile number.'}, status=400)

        student, lookup_error = find_active_student_by_mobile(normalized_mobile)
        if lookup_error:
            return lookup_error

        ip = get_client_ip(request)
        cooldown_key = f'otp:send:cooldown:{normalized_mobile}'
        if cache.get(cooldown_key):
            return Response({'error': 'Please wait before requesting another OTP.', 'resend_after': OTP_SEND_COOLDOWN_SECONDS}, status=429)

        mobile_count = cache_counter(f'otp:send:hour:mobile:{normalized_mobile}', OTP_HOUR_SECONDS)
        ip_count = cache_counter(f'otp:send:hour:ip:{ip}', OTP_HOUR_SECONDS)
        if mobile_count > OTP_SEND_LIMIT_PER_HOUR or ip_count > OTP_SEND_LIMIT_PER_HOUR * 5:
            return Response({'error': 'Too many OTP requests. Please try again later.'}, status=429)

        try:
            msg91_url = f'{MSG91_WIDGET_BASE_URL}/sendOtpMobile'
            logger.warning('MSG91 send OTP request URL: %s', msg91_url)
            response = requests.post(
                msg91_url,
                json={
                    'widgetId': widget_id,
                    'tokenAuth': auth_token,
                    'identifier': normalized_mobile,
                },
                headers={'Content-Type': 'application/json'},
                timeout=15,
            )
            logger.warning('MSG91 send OTP HTTP status: %s', response.status_code)
            logger.warning('MSG91 send OTP response body: %s', redact_msg91_debug_value(response.text, [auth_token]))
            response.raise_for_status()
            try:
                msg91_response = response.json()
            except ValueError:
                msg91_response = {}
        except requests.RequestException as exc:
            logger.exception('MSG91 send OTP request failed: %s', redact_msg91_debug_value(str(exc), [auth_token]))
            return Response({'error': 'Unable to send OTP right now. Please try again.'}, status=502)

        msg91_type = str(msg91_response.get('type', '')).lower() if isinstance(msg91_response, dict) else ''
        if response.status_code != 200 or msg91_type != 'success':
            logger.warning('MSG91 send OTP failed response: %s', redact_msg91_debug_value(msg91_response, [auth_token]))
            return Response({'error': 'Unable to send OTP right now. Please try again.'}, status=502)

        req_id = extract_msg91_req_id(msg91_response) or str(msg91_response.get('message') or '').strip()
        if not req_id:
            logger.warning('MSG91 send OTP success response did not include a request id: %s', redact_msg91_debug_value(msg91_response, [auth_token]))
            return Response({'error': 'Unable to send OTP right now. Please try again.'}, status=502)

        cache.set(cooldown_key, True, timeout=OTP_SEND_COOLDOWN_SECONDS)
        cache.set(
            f'otp:req:{req_id}',
            {'mobile': normalized_mobile, 'student_id': student.id, 'verify_attempts': 0},
            timeout=OTP_REQUEST_TTL_SECONDS,
        )

        return Response({
            'success': True,
            'message': 'OTP sent successfully.',
            'req_id': req_id,
            'mobile_no': display_mobile(normalized_mobile),
            'resend_after': OTP_SEND_COOLDOWN_SECONDS,
        })


class StudentOtpResendView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        widget_id, auth_token, config_error = check_msg91_config()
        if config_error:
            return config_error

        normalized_mobile = normalize_indian_mobile(request.data.get('mobile_no'))
        req_id = str(request.data.get('req_id') or '').strip()
        if not normalized_mobile or not req_id:
            return Response({'error': 'Mobile number and OTP request id are required.'}, status=400)

        request_state = cache.get(f'otp:req:{req_id}')
        if not request_state or request_state.get('mobile') != normalized_mobile:
            return Response({'error': 'OTP has expired. Please request a new OTP.'}, status=400)

        student, lookup_error = find_active_student_by_mobile(normalized_mobile)
        if lookup_error:
            return lookup_error

        ip = get_client_ip(request)
        cooldown_key = f'otp:send:cooldown:{normalized_mobile}'
        if cache.get(cooldown_key):
            return Response({'error': 'Please wait before requesting another OTP.', 'resend_after': OTP_SEND_COOLDOWN_SECONDS}, status=429)

        mobile_count = cache_counter(f'otp:send:hour:mobile:{normalized_mobile}', OTP_HOUR_SECONDS)
        ip_count = cache_counter(f'otp:send:hour:ip:{ip}', OTP_HOUR_SECONDS)
        if mobile_count > OTP_SEND_LIMIT_PER_HOUR or ip_count > OTP_SEND_LIMIT_PER_HOUR * 5:
            return Response({'error': 'Too many OTP requests. Please try again later.'}, status=429)

        try:
            msg91_response = msg91_post('/retryOtp', {
                'widgetId': widget_id,
                'tokenAuth': auth_token,
                'reqId': req_id,
                'retryChannel': 'SMS',
            })
        except requests.RequestException:
            logger.exception('MSG91 resend OTP request failed')
            return Response({'error': 'Unable to resend OTP right now. Please try again.'}, status=502)

        next_req_id = extract_msg91_req_id(msg91_response) or req_id
        cache.set(cooldown_key, True, timeout=OTP_SEND_COOLDOWN_SECONDS)
        cache.set(
            f'otp:req:{next_req_id}',
            {'mobile': normalized_mobile, 'student_id': student.id, 'verify_attempts': 0},
            timeout=OTP_REQUEST_TTL_SECONDS,
        )

        return Response({
            'message': 'OTP resent successfully.',
            'req_id': next_req_id,
            'mobile_no': display_mobile(normalized_mobile),
            'resend_after': OTP_SEND_COOLDOWN_SECONDS,
        })


class StudentOtpVerifyView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        widget_id, auth_token, config_error = check_msg91_config()
        if config_error:
            return config_error

        normalized_mobile = normalize_indian_mobile(request.data.get('mobile_no'))
        req_id = str(request.data.get('req_id') or '').strip()
        otp = re.sub(r'\D+', '', str(request.data.get('otp') or ''))
        if not normalized_mobile or not req_id or not otp:
            return Response({'error': 'Mobile number, request id and OTP are required.'}, status=400)

        request_state = cache.get(f'otp:req:{req_id}')
        if not request_state or request_state.get('mobile') != normalized_mobile:
            return Response({'error': 'OTP has expired. Please request a new OTP.'}, status=400)

        attempts = int(request_state.get('verify_attempts') or 0) + 1
        if attempts > OTP_VERIFY_LIMIT:
            cache.delete(f'otp:req:{req_id}')
            return Response({'error': 'Too many invalid OTP attempts. Please request a new OTP.'}, status=429)

        request_state['verify_attempts'] = attempts
        cache.set(f'otp:req:{req_id}', request_state, timeout=OTP_VERIFY_TTL_SECONDS)

        ip = get_client_ip(request)
        if cache_counter(f'otp:verify:ip:{ip}', OTP_HOUR_SECONDS) > OTP_VERIFY_LIMIT * 10:
            return Response({'error': 'Too many verification attempts. Please try again later.'}, status=429)

        try:
            verify_response = msg91_post('/verifyOtp', {
                'widgetId': widget_id,
                'tokenAuth': auth_token,
                'reqId': req_id,
                'otp': otp,
            })
        except requests.RequestException:
            logger.exception('MSG91 verify OTP request failed')
            return Response({'error': 'Unable to verify OTP right now. Please try again.'}, status=502)

        access_token = extract_msg91_access_token(verify_response)
        if not access_token:
            return Response({'error': 'Invalid OTP or OTP has expired.'}, status=400)

        try:
            token_response = msg91_verify_access_token(auth_token, access_token)
        except requests.RequestException:
            logger.exception('MSG91 access token verification failed')
            return Response({'error': 'Unable to verify OTP right now. Please try again.'}, status=502)

        verified_mobile = extract_msg91_verified_mobile(token_response)
        if verified_mobile and verified_mobile != normalized_mobile:
            return Response({'error': 'OTP verification did not match the requested mobile number.'}, status=400)
        if not verified_mobile:
            return Response({'error': 'Unable to verify mobile number. Please try again.'}, status=400)

        student, lookup_error = find_active_student_by_mobile(normalized_mobile)
        if lookup_error:
            return lookup_error
        if student.id != request_state.get('student_id'):
            return Response({'error': 'Student account mismatch. Please request a new OTP.'}, status=400)

        device_id = _request_device_id(request)
        conflict = single_device_login_conflict_response(student.user, device_id)
        if conflict is not None:
            return conflict

        cache.delete(f'otp:req:{req_id}')
        return Response(build_student_login_payload(student.user, student, device_id))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        record_user_logout(request.user)
        try:
            token = RefreshToken(request.data.get('refresh', ''))
            token.blacklist()
        except Exception:
            pass
        return Response({'message': 'Logged out successfully.'})


# -- DASHBOARD -----------------------------------------------------------------

class AdminDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin_user(request.user):
            return Response({'error': 'Admin access required.'}, status=403)
        active_students = get_active_students_queryset()
        branch_counts = canonical_branch_count_rows(active_students)
        batch_branch_counts = Batches.objects.exclude(
            branch__isnull=True
        ).exclude(
            branch=''
        ).values('branch').annotate(
            count=Count('id')
        ).order_by('branch')
        def canonical_branch(value):
            value = re.sub(r'\s+', ' ', value or '').strip().lower()
            if value == 'kunniyamuthur':
                return 'kuniyamuthur'
            return value

        def branch_values(branch):
            if branch == '100ft':
                return ['100ft', '100FT']
            if branch == 'hopes':
                return ['hopes', 'Hopes', 'HOPES']
            if branch == 'kuniyamuthur':
                return ['kuniyamuthur', 'Kuniyamuthur', 'KUNIYAMUTHUR', 'kunniyamuthur', 'Kunniyamuthur', 'KUNNIYAMUTHUR']
            return [branch]

        completed_students_qs = counselor_ready_completed_students()
        completed_branch_counts = canonical_branch_count_rows(completed_students_qs)

        def clamp_percentage(value):
            return max(0, min(100, round(value)))

        branch_order = ['100ft', 'hopes', 'kuniyamuthur']
        branch_set = {
            canonical_branch(branch)
            for branch in list(Employee.objects.exclude(branch__isnull=True).exclude(branch='').values_list('branch', flat=True)) +
            list(active_students.exclude(branch__isnull=True).exclude(branch='').values_list('branch', flat=True))
            if canonical_branch(branch)
        }
        branches = sorted(branch_set, key=lambda branch: (branch_order.index(branch) if branch in branch_order else len(branch_order), branch))
        branch_usage_stats = []
        branch_tracking_cards = []
        for branch in branches:
            values = branch_values(branch)
            active_branch_students = active_students_for_branch(branch)
            staff_total = Employee.objects.filter(branch__in=values).count()
            student_total = active_branch_students.count()
            staff_logged = UserActivity.objects.filter(
                user_type='employee',
                employee__branch__in=values,
                employee__isnull=False,
            ).values('employee_id').distinct().count()
            student_logged = UserActivity.objects.filter(
                user_type='student',
                student_id__in=active_branch_students.values_list('id', flat=True),
                student__isnull=False,
            ).values('student_id').distinct().count()
            total_users = staff_total + student_total
            logged_users = staff_logged + student_logged
            usage_percentage = clamp_percentage((logged_users / total_users) * 100) if total_users else 0
            branch_usage_stats.append({
                'branch': branch,
                'usage_percentage': usage_percentage,
                'staff_usage_percentage': clamp_percentage((staff_logged / staff_total) * 100) if staff_total else 0,
                'student_usage_percentage': clamp_percentage((student_logged / student_total) * 100) if student_total else 0,
            })
            staff_qs = Employee.objects.filter(branch__in=values)
            branch_batches = Batches.objects.filter(branch__in=values)
            branch_students = active_branch_students
            branch_attendance = StudentAttendance.objects.filter(staff__branch__in=values).count()
            branch_daily_sessions = DailySessionCompletion.objects.filter(
                faculty__branch__in=values,
                completed=True,
            ).values('session_id').distinct().count()
            branch_direct_sessions = CourseSession.objects.filter(
                batch__branch__in=values,
                staff_completed=True,
            ).count()
            branch_sessions_completed = max(branch_daily_sessions, branch_direct_sessions)
            branch_material_uploads = StudyMaterial.objects.filter(uploaded_by__branch__in=values).count()
            branch_material_assignments = StudyMaterialAssignment.objects.filter(assigned_by__branch__in=values).count()
            branch_quizzes_created = Quiz.objects.filter(created_by__branch__in=values).count()
            branch_login_days = UserActivity.objects.filter(
                user_type='employee',
                employee__branch__in=values,
                login_time__gte=timezone.now() - timedelta(days=7),
            ).count()
            branch_score_parts = [
                min(branch_sessions_completed * 2, 30),
                min((branch_material_uploads + branch_material_assignments) * 3, 25),
                min(branch_quizzes_created * 4, 25),
                min(branch_login_days * 3, 20),
            ]
            branch_tracking_cards.append({
                'branch': branch,
                'staff_count': staff_qs.count(),
                'student_count': branch_students.count(),
                'batch_count': branch_batches.count(),
                'attendance_marked_count': branch_attendance,
                'sessions_completed': branch_sessions_completed,
                'materials_count': branch_material_uploads + branch_material_assignments,
                'tests_count': 0,
                'quizzes_count': branch_quizzes_created,
                'activity_score': min(round(sum(branch_score_parts), 1), 100),
            })
        return Response({
            'student_count': active_students.count(),
            'student_branch_counts': [
                {'branch': item['branch'], 'count': item['count']}
                for item in branch_counts
            ],
            'batch_branch_counts': [
                {'branch': item['branch'], 'count': item['count']}
                for item in batch_branch_counts
            ],
            'completed_branch_counts': [
                {'branch': item['branch'], 'count': item['count']}
                for item in completed_branch_counts
            ],
            'branch_usage_stats': branch_usage_stats,
            'branch_tracking_cards': branch_tracking_cards,
            'employee_count': Employee.objects.count(),
            'mentor_count': Employee.objects.filter(designation__iexact='mentor').count(),
            'course_count': Courses.objects.count(),
            'batch_count': Batches.objects.count(),
            'completed_count': completed_students_qs.count(),
            'counselor_count': Employee.objects.filter(designation__iexact='counselor').count(),
            'trainer_count': Employee.objects.filter(designation__iexact='trainer').count(),
            'next_staff_id': generate_staff_id(),
        })


class EmployeeDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            employee = Employee.objects.get(user=request.user)
        except Employee.DoesNotExist:
            return Response({'error': 'Employee not found'}, status=404)

        my_batches = Batches.objects.filter(faculty=employee)
        my_students = active_students_for_staff(employee)
        my_completed_students = completed_students_for_staff(employee)
        reassigned_students_count = ReassignedStudentRecord.objects.filter(previous_trainer=employee).count()
        today = timezone.now().date()
        announcements = Announcement.objects.filter(
            Q(recipient_type='all') | Q(recipient_type='staff') | Q(recipient_type='mentors'),
            is_published=True
        ).order_by('-created_at')[:5]

        return Response({
            'employee': EmployeeSerializer(employee).data,
            'my_batches_count': my_batches.count(),
            'my_students_count': my_students.count(),
            'today_classes_count': my_batches.filter(start_date__lte=today, end_date__gte=today).count(),
            # The dashboard Materials card represents the same library list
            # shown under Staff > Materials, not legacy batch-only uploads.
            'materials_count': StudyMaterial.objects.filter(
                uploaded_by=employee,
                is_library=True,
            ).count(),
            'materials_uploaded_count': StudyMaterial.objects.filter(
                uploaded_by=employee,
                is_library=True,
            ).count(),
            'materials_assigned_count': StudyMaterialAssignment.objects.filter(
                assigned_by=employee,
                material__is_library=True,
            ).count(),
            # Keep these dashboard figures scoped to the logged-in trainer,
            # just like the Staff > Technical Tests and Quizzes screens.
            'tests_count': QuizTest.objects.filter(created_by=employee).count(),
            'quizzes_count': Quiz.objects.filter(
                created_by=employee,
                quiz_scope='staff_batch',
            ).count(),
            'completed_students_count': my_completed_students.count(),
            'reassigned_students_count': reassigned_students_count,
            'announcements_count': announcements.count(),
            'announcements': AnnouncementSerializer(announcements, many=True).data,
        })


def build_student_birthday_wish(student):
    dob = getattr(student, 'date_of_birth', None)
    today = timezone.localdate()
    full_name = f"{student.first_name or ''} {student.last_name or ''}".strip()
    display_name = full_name or getattr(student, 'student_id', '') or 'Student'
    is_birthday = bool(dob and dob.month == today.month and dob.day == today.day)

    return {
        'is_birthday': is_birthday,
        'student_name': display_name,
        'message': f'Happy Birthday, {display_name}!',
        'date': today.isoformat(),
    }


class StudentDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            student = Students.objects.get(user=request.user)
        except Students.DoesNotExist:
            return Response({'error': 'Student not found'}, status=404)

        attendance = StudentAttendance.objects.filter(student=student)
        total_att = attendance.count()
        present_att = attendance.filter(status='Present').count()

        admin_items = []
        admin_qs = Announcement.objects.prefetch_related('specific_students').filter(
            is_published=True,
            created_by__is_staff=True,
            recipient_type__in=['all', 'students', 'specific'],
        ).order_by('-created_at')
        for announcement in admin_qs:
            if _admin_announcement_visible_to_student(announcement, student):
                is_selected = announcement.specific_students.filter(id=student.id).exists()
                admin_items.append(_serialize_mobile_announcement(
                    AnnouncementSerializer(announcement).data,
                    'admin',
                    'Admin',
                    'Selected Student' if is_selected else None,
                ))

        counselor_qs = CounselorAnnouncement.objects.select_related(
            'specific_batch',
            'created_by',
            'created_by__employee',
        ).prefetch_related('specific_students').filter(
            is_published=True,
            created_by__employee__designation__iexact='counselor',
        ).distinct().order_by('-created_at')
        counselor_items = [
            _serialize_mobile_announcement(
                CounselorAnnouncementSerializer(announcement).data,
                'counselor',
                'Counselor',
                announcement.specific_batch.batch_number
                if announcement.recipient_type == 'specific_batch' and announcement.specific_batch
                else None,
            )
            for announcement in counselor_qs
            if _counselor_announcement_visible_to_student(announcement, student)
        ]

        trainer_user_ids = Employee.objects.filter(
            Q(designation__iexact='trainer') | Q(designation__iexact='mentor')
        ).values_list('user_id', flat=True)
        trainer_qs = CounselorAnnouncement.objects.select_related(
            'specific_batch',
            'specific_batch__faculty',
            'created_by',
        ).prefetch_related('specific_students').filter(
            is_published=True,
            created_by_id__in=trainer_user_ids,
            recipient_type__in=['students', 'specific_batch', 'specific_student'],
        ).distinct().order_by('-created_at')
        trainer_items = [
            _serialize_mobile_announcement(
                CounselorAnnouncementSerializer(announcement).data,
                'trainer',
                'Trainer',
                announcement.specific_batch.batch_number
                if announcement.recipient_type == 'specific_batch' and announcement.specific_batch
                else 'Selected Student',
            )
            for announcement in trainer_qs
            if _trainer_announcement_visible_to_student(announcement, student)
        ]

        visible_announcements = sorted(
            admin_items + counselor_items + trainer_items,
            key=lambda item: item.get('created_at') or '',
            reverse=True,
        )

          # -- ADD THIS: Calculate completed sessions count -------------
        completed_sessions_count = Student_Session_Progress.objects.filter(
            student=student,
            completed=True
        ).count()
        # -------------------------------------------------------------

        # Match the student web modules: count assigned items, not only submitted results.
        content_batches = _student_current_content_batches(student)
        if content_batches:
            assigned_test_ids = set(AssignedTest.objects.filter(
                batch__in=content_batches,
            ).values_list('test_id', flat=True))
            tests_count = len(assigned_test_ids)
            quizzes_count = Quiz.objects.filter(
                Q(assigned_batches__in=content_batches) | Q(batch__in=content_batches),
                quiz_scope='staff_batch', is_published=True,
            ).distinct().count()
        else:
            tests_count = 0
            quizzes_count = 0
        materials_count = StudyMaterial.objects.filter(
            Q(batch__in=content_batches) |
            Q(assignments__batch__in=content_batches)
        ).distinct().count() if content_batches else 0
        # -------------------------------------------------------------


        return Response({
            'student': StudentSerializer(student).data,
            'is_joining_day': timezone.localdate(student.created_at) == timezone.localdate(),
            'birthday_wish': build_student_birthday_wish(student),
            'attendance_percentage': round((present_att / total_att * 100) if total_att else 0, 1),
            'total_classes': total_att,
            'present_classes': present_att,
            'announcements_count': len(visible_announcements),
            'announcements': visible_announcements[:5],
             # -- ADD THESE NEW FIELDS ---------------------------------
            'completed_sessions_count': completed_sessions_count,
            'tests_count': tests_count,
            'quizzes_count': quizzes_count,
            'materials_count': materials_count,
        })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_weekly_login_rating(request):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    record_student_login_rating_event(request.user, student, 'app_use')

    return Response({
        'current_week': build_student_weekly_login_rating(student),
        'rule': {
            'minimum_logins_per_day': 2,
            'rating_days': 5,
            'reset': 'weekly',
            'mode': 'starts_at_5_and_decreases',
        },
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_weekly_login_rating_history(request):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    try:
        limit = max(1, min(int(request.query_params.get('limit', 8)), 24))
    except (TypeError, ValueError):
        limit = 8

    current_week_start = get_week_start()
    weeks = [
        build_student_weekly_login_rating(student, current_week_start - timedelta(days=7 * offset))
        for offset in range(1, limit + 1)
    ]
    return Response({'weeks': weeks})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_challenge_summary(request):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    summaries = []
    for course, batch in get_student_course_batch_pairs(student):
        challenge = StudentChallenge.objects.filter(
            student=student,
            course=course,
            batch=batch,
        ).first()
        if not challenge:
            challenge = StudentChallenge(
                student=student,
                course=course,
                batch=batch,
                status='active',
            )
        summaries.append(StudentChallengeSummarySerializer(challenge).data)

    return Response({'results': summaries})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_challenge_today(request):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    try:
        course = Courses.objects.get(id=request.query_params.get('course_id'))
        batch = Batches.objects.get(id=request.query_params.get('batch_id'))
    except (Courses.DoesNotExist, Batches.DoesNotExist, TypeError, ValueError):
        return Response({'error': 'Valid course_id and batch_id are required.'}, status=400)

    session_id = request.query_params.get('session_id')
    try:
        if session_id:
            source_session = CourseSession.objects.get(id=session_id)
            result = get_or_create_session_challenge_day(student, course, batch, source_session)
        else:
            result = get_or_create_today_challenge_day(student, course, batch)
    except ChallengeValidationError as exc:
        return Response({'error': str(exc)}, status=403)
    except CourseSession.DoesNotExist:
        return Response({'error': 'Session not found'}, status=404)

    return Response({
        'state': result['state'],
        'message': result['message'],
        'challenge': StudentChallengeSummarySerializer(result['challenge']).data,
        'day': StudentChallengeDaySerializer(result['day']).data if result['day'] else None,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_challenge_sessions(request):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    try:
        course = Courses.objects.get(id=request.query_params.get('course_id'))
        batch = Batches.objects.get(id=request.query_params.get('batch_id'))
    except (Courses.DoesNotExist, Batches.DoesNotExist, TypeError, ValueError):
        return Response({'error': 'Valid course_id and batch_id are required.'}, status=400)

    try:
        challenge, sessions = get_student_challenge_sessions(student, course, batch)
    except ChallengeValidationError as exc:
        return Response({'error': str(exc)}, status=403)

    return Response({
        'challenge': StudentChallengeSummarySerializer(challenge).data,
        'sessions': sessions,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def student_challenge_submit_day(request, day_id):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    try:
        challenge_day = StudentChallengeDay.objects.select_related('challenge').get(id=day_id)
    except StudentChallengeDay.DoesNotExist:
        return Response({'error': 'Challenge day not found'}, status=404)

    serializer = StudentChallengeSubmitSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        completed_day = submit_challenge_day(
            student,
            challenge_day,
            serializer.validated_data['answers'],
        )
    except ChallengeValidationError as exc:
        return Response({'error': str(exc)}, status=400)

    completed_day = StudentChallengeDay.objects.select_related('challenge').prefetch_related(
        'day_questions__question',
        'day_questions__question__source_session',
    ).get(id=completed_day.id)
    return Response({
        'message': 'Challenge day submitted successfully.',
        'challenge': StudentChallengeSummarySerializer(completed_day.challenge).data,
        'day': StudentChallengeDaySerializer(completed_day).data,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_challenge_history(request):
    student = get_current_student_for_request(request)
    if not student:
        return Response({'error': 'Student not found'}, status=404)

    challenges = StudentChallenge.objects.filter(student=student).select_related('course', 'batch')
    course_id = request.query_params.get('course_id')
    batch_id = request.query_params.get('batch_id')
    if course_id:
        challenges = challenges.filter(course_id=course_id)
    if batch_id:
        challenges = challenges.filter(batch_id=batch_id)

    results = []
    for challenge in challenges:
        days = StudentChallengeDay.objects.filter(challenge=challenge).order_by('day_number')
        results.append({
            'challenge': StudentChallengeSummarySerializer(challenge).data,
            'days': StudentChallengeHistorySerializer(days, many=True).data,
        })

    return Response({'results': results})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def staff_daily_activity_results(request):
    staff = Employee.objects.filter(user=request.user).first()
    if not staff and not is_admin_user(request.user):
        return Response({'error': 'Staff not found'}, status=404)

    qs = StudentChallenge.objects.select_related('student', 'course', 'batch').prefetch_related('days')
    if staff and not is_admin_user(request.user):
        qs = qs.filter(
            Q(student__assigned_staff=staff)
            | Q(batch__faculty=staff)
            | Q(batch__trainer_assignments__trainer=staff)
        ).distinct()

    student_id = request.query_params.get('student_id')
    if student_id:
        qs = qs.filter(student_id=student_id)

    results = []
    for challenge in qs.order_by('student__first_name', 'course__course_name', 'batch__batch_number'):
        serialized = StudentChallengeSummarySerializer(challenge).data
        days = StudentChallengeDay.objects.filter(challenge=challenge).order_by('day_number')
        results.append({
            'student_id': challenge.student_id,
            'student_code': challenge.student.student_id,
            'student_name': f"{challenge.student.first_name} {challenge.student.last_name or ''}".strip(),
            'course_name': challenge.course.course_name if challenge.course else '',
            'batch_number': challenge.batch.batch_number if challenge.batch else '',
            'batch_code': challenge.batch.batch_code if challenge.batch else '',
            'summary': serialized,
            'days': StudentChallengeHistorySerializer(days, many=True).data,
        })

    return Response({'results': results})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def generate_challenge_questions(request):
    if not is_staff_employee(request.user):
        return Response({'error': 'Only staff or admin users can generate challenge questions.'}, status=403)

    try:
        session_id = int(request.data.get('session_id'))
    except (TypeError, ValueError):
        return Response({'error': 'Valid session_id is required.'}, status=400)

    try:
        count = int(request.data.get('count', 5))
    except (TypeError, ValueError):
        count = 5

    try:
        session = CourseSession.objects.select_related(
            'batch',
            'batch__course_name',
            'completed_by',
        ).get(id=session_id)
    except CourseSession.DoesNotExist:
        return Response({'error': 'Course session not found.'}, status=404)

    employee = Employee.objects.filter(user=request.user).first()
    is_admin = is_admin_user(request.user)
    if employee and not is_admin:
        is_batch_trainer = _is_batch_trainer(session.batch, employee)
        if not is_batch_trainer and session.completed_by_id != employee.id:
            return Response({'error': 'You do not have access to this session.'}, status=403)

    try:
        result = generate_questions_for_completed_session(session, count=count)
    except ChallengeValidationError as exc:
        return Response({'error': str(exc)}, status=400)
    except ChallengeAIError as exc:
        logger.warning('Challenge question generation failed for session_id=%s: %s', session_id, exc)
        return Response({'error': str(exc)}, status=503)

    return Response({
        'message': 'Challenge question generation completed.',
        'session_id': session.id,
        'created_count': len(result['created']),
        'skipped_count': len(result['skipped']),
        'requested_count': result['requested_count'],
        'validated_count': result['validated_count'],
        'created_question_ids': [question.id for question in result['created']],
        'skipped': result['skipped'],
    })


class CounselorDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            counselor = Employee.objects.get(user=request.user)
        except Employee.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)

        branch = counselor.branch or ''
        branch_values = count_branch_values(branch)
        branch_students = active_students_for_branch(branch)
        announcements = Announcement.objects.filter(
            Q(recipient_type='all') | Q(recipient_type='counselors') | Q(recipient_type='staff'),
            is_published=True
        ).order_by('-created_at')[:5]

        return Response({
            'counselor': EmployeeSerializer(counselor).data,
            'student_count': branch_students.count(),
            'mentor_count': Employee.objects.filter(branch__in=branch_values, designation__iexact='mentor').count(),
            'counselor_count': Employee.objects.filter(branch__in=branch_values, designation__iexact='counselor').count(),
            'course_count': Courses.objects.filter(batches__branch__in=branch_values).distinct().count(),
            'batch_count': Batches.objects.filter(branch__in=branch_values).count(),
            'pending_completion_requests': SessionCompletionRequest.objects.filter(counselor=counselor, status='pending').count(),
            'announcements': AnnouncementSerializer(announcements, many=True).data,
            'next_batch_id': generate_batch_number(branch) if branch else '',
            'next_student_id': generate_student_id(branch) if branch else '',
        })


# -- STAFF ID GENERATION ------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_next_staff_id(request):
    if not is_staff_employee(request.user):
        return Response({'error': 'Access denied.'}, status=403)
    return Response({'staff_id': generate_staff_id()})


# -- BATCH NUMBER GENERATION --------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_next_batch_number(request):
    if not is_staff_employee(request.user):
        return Response({'error': 'Access denied.'}, status=403)
    branch = request.query_params.get('branch', '')
    if not branch:
        return Response({'error': 'Branch is required'}, status=400)
    return Response({
        'batch_number': generate_batch_number(branch),
        'branch': branch,
    })


# -- STUDENT ID GENERATION ----------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_next_student_id(request):
    if not is_staff_employee(request.user):
        return Response({'error': 'Access denied.'}, status=403)
    branch = request.query_params.get('branch', '')
    if not branch:
        return Response({'error': 'Branch is required'}, status=400)
    return Response({'student_id': generate_student_id(branch)})


# -- COURSES ------------------------------------------------------------------

class CourseListCreateView(generics.ListCreateAPIView):
    queryset = Courses.objects.all().order_by('-created_at')
    serializer_class = CourseSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]


class CourseDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Courses.objects.all()
    serializer_class = CourseSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def perform_update(self, serializer):
        logsheet_changed = 'course_logsheet' in self.request.FILES
        course = serializer.save()
        if logsheet_changed:
            for batch in Batches.objects.filter(course_name=course):
                sync_missing_sessions_from_logsheet(batch, prefer_course_logsheet=True)


class GalleryItemListCreateView(generics.ListCreateAPIView):
    queryset = GalleryItem.objects.all().order_by('-created_at')
    serializer_class = GalleryItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]

    def perform_create(self, serializer):
        item = serializer.save(uploaded_by=self.request.user)
        _notify_shared_content('New gallery photo', 'A new photo was added to the gallery.', 'gallery', item.id, 'photo')


class GalleryItemDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = GalleryItem.objects.all()
    serializer_class = GalleryItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]


def _user_can_manage_awards(user):
    if not user or not user.is_authenticated:
        return False
    if user.is_staff or user.is_superuser:
        return True
    employee = Employee.objects.filter(user=user, designation__iexact='counselor').first()
    return bool(employee)


class AwardItemListCreateView(generics.ListCreateAPIView):
    queryset = AwardItem.objects.all().order_by('-created_at')
    serializer_class = AwardItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAuthenticated()]

    def create(self, request, *args, **kwargs):
        if not _user_can_manage_awards(request.user):
            return Response({'error': 'Admin or counselor access required.'}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        item = serializer.save(uploaded_by=self.request.user)
        _notify_shared_content('New award', f'{item.title} was added to Awards.', 'awards', item.id)


class CourseOfferListCreateView(generics.ListCreateAPIView):
    serializer_class = CourseOfferSerializer
    pagination_class = None

    def get_queryset(self):
        offers = CourseOffer.objects.all()
        if self.request.query_params.get('mine') == '1':
            if not self.request.user.is_authenticated:
                raise PermissionDenied('Sign in to view your offers.')
            return offers.filter(created_by=self.request.user)
        return offers

    def get_permissions(self):
        return [AllowAny()] if self.request.method == 'GET' else [IsAuthenticated()]

    def perform_create(self, serializer):
        if not _user_can_manage_awards(self.request.user):
            raise PermissionDenied('Counselor access required.')
        serializer.save(created_by=self.request.user)


class CourseOfferDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = CourseOffer.objects.all()
    serializer_class = CourseOfferSerializer

    def get_permissions(self):
        return [AllowAny()] if self.request.method == 'GET' else [IsAuthenticated()]

    def get_object(self):
        offer = super().get_object()
        if self.request.method != 'GET' and not (self.request.user.is_staff or self.request.user.is_superuser or offer.created_by_id == self.request.user.id):
            raise PermissionDenied('You can only manage your own course offers.')
        return offer


@api_view(['GET'])
@permission_classes([AllowAny])
def course_offer_interests(request):
    student, public_user, _ = _practice_learner(request)
    if not student and not public_user:
        response = Response({'offer_ids': []})
        response['Cache-Control'] = 'private, no-store'
        return response
    lookup = {'student': student} if student else {'public_user': public_user}
    response = Response({'offer_ids': list(CourseOfferInterest.objects.filter(**lookup).values_list('offer_id', flat=True))})
    response['Cache-Control'] = 'private, no-store'
    return response


@api_view(['POST'])
@permission_classes([AllowAny])
def course_offer_interest(request, pk):
    student, public_user, _ = _practice_learner(request)
    if not student and not public_user:
        return Response({'error': 'Sign in to express interest.'}, status=403)
    offer = get_object_or_404(CourseOffer, pk=pk)
    lookup = {'student': student} if student else {'public_user': public_user}
    interest, created = CourseOfferInterest.objects.get_or_create(offer=offer, **lookup)
    return Response({'interested': True, 'created_at': interest.created_at}, status=201 if created else 200)


class AwardItemDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = AwardItem.objects.all()
    serializer_class = AwardItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAuthenticated()]

    def update(self, request, *args, **kwargs):
        if not _user_can_manage_awards(request.user):
            return Response({'error': 'Admin or counselor access required.'}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not _user_can_manage_awards(request.user):
            return Response({'error': 'Admin or counselor access required.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)


class VlogItemListCreateView(generics.ListCreateAPIView):
    queryset = VlogItem.objects.all().order_by('-created_at')
    serializer_class = VlogItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]

    def perform_create(self, serializer):
        item = serializer.save(uploaded_by=self.request.user)
        _notify_shared_content('New gallery video', 'A new video was added to the gallery.', 'gallery', item.id, 'video')


class VlogItemDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = VlogItem.objects.all()
    serializer_class = VlogItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]


class NewsItemListCreateView(generics.ListCreateAPIView):
    serializer_class = NewsItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        if self.request.method == 'GET':
            from .news_rss import live_technology_news_queryset
            return live_technology_news_queryset()
        return NewsItem.objects.all().order_by('-created_at')

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]

    def list(self, request, *args, **kwargs):
        from .news_rss import refresh_live_technology_news

        force_refresh = str(request.query_params.get('refresh', '')).lower() in {'1', 'true', 'yes'}
        refresh_live_technology_news(force=force_refresh)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)


class NewsItemDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = NewsItem.objects.all()
    serializer_class = NewsItemSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]


class CalendarEventListCreateView(generics.ListCreateAPIView):
    queryset = CalendarEvent.objects.all().order_by('event_date', 'event_time', '-created_at')
    serializer_class = CalendarEventSerializer
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]

    def perform_create(self, serializer):
        item = serializer.save(uploaded_by=self.request.user)
        _notify_shared_content('Upcoming New Event', f'{item.event_name} was added to the calendar.', 'calendar', item.id)

    def create(self, request, *args, **kwargs):
        data = request.data.copy()
        event_name = strip_unsupported_mysql_chars(data.get('event_name') or data.get('title') or '').strip()
        message = strip_unsupported_mysql_chars(data.get('message') or data.get('description') or '').strip()
        event_date = str(data.get('event_date') or data.get('date') or '').strip()
        event_time = str(data.get('event_time') or data.get('time') or '').strip()

        if event_name:
            data['event_name'] = event_name
        if not message and event_name:
            message = event_name
        if message:
            data['message'] = message

        if event_date:
            for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y'):
                try:
                    data['event_date'] = datetime.strptime(event_date, fmt).date().isoformat()
                    break
                except ValueError:
                    continue
            else:
                data['event_date'] = event_date

        if event_time:
            event_time = event_time.upper().replace('.', '').strip()
            parsed_time = None
            for fmt in ('%H:%M:%S', '%H:%M', '%I:%M %p', '%I:%M:%S %p'):
                try:
                    parsed_time = datetime.strptime(event_time, fmt).time()
                    break
                except ValueError:
                    continue
            data['event_time'] = parsed_time.strftime('%H:%M:%S') if parsed_time else event_time

        try:
            serializer = self.get_serializer(data=data)
            serializer.is_valid(raise_exception=True)
            self.perform_create(serializer)
            headers = self.get_success_headers(serializer.data)
            return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)
        except OperationalError as exc:
            return Response({'error': f'Calendar database error: {exc}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        except IntegrityError as exc:
            return Response({'error': f'Calendar save error: {exc}'}, status=status.HTTP_400_BAD_REQUEST)


class CalendarEventDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = CalendarEvent.objects.all()
    serializer_class = CalendarEventSerializer
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAdminUser()]


class ReferralListCreateView(generics.ListCreateAPIView):
    queryset = Referral.objects.all().order_by('-created_at')
    serializer_class = ReferralSerializer
    parser_classes = [JSONParser, FormParser]

    def get_permissions(self):
        if self.request.method == 'POST':
            return [AllowAny()]
        return [IsAdminUser()]


class ReferralDetailView(generics.RetrieveDestroyAPIView):
    queryset = Referral.objects.all()
    serializer_class = ReferralSerializer
    permission_classes = [IsAdminUser]


# -- EMPLOYEES ----------------------------------------------------------------

class EmployeeListView(generics.ListAPIView):
    queryset = Employee.objects.all().order_by('-created_at')
    serializer_class = EmployeeSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        designation = self.request.query_params.get('designation')
        branch = self.request.query_params.get('branch')
        if designation:
            qs = qs.filter(designation__iexact=designation)
        if branch:
            qs = qs.filter(branch=branch)
        return qs



class EmployeeCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        data = request.data
        employee_name = data.get('employee_name', '').strip()
        email = data.get('email', '').strip().lower()
        mobile_no = data.get('mobile_no', '').strip()
        role = data.get('role', data.get('designation', '')).strip()
        branch = data.get('branch', '').strip()
        gender = data.get('gender', '').strip()
        date_of_birth = data.get('date_of_birth', '').strip()
        address = data.get('address', '').strip()
        photo = request.FILES.get('photo')
        id_proof = request.FILES.get('id_proof')
        signature = request.FILES.get('signature')
        if signature and (not str(signature.content_type).startswith('image/') or signature.size > 2 * 1024 * 1024):
            return Response({'error': 'Signature must be an image under 2 MB.'}, status=400)

        if not all([employee_name, email, mobile_no, role, branch, date_of_birth]):
            return Response({'error': 'Please fill in all required fields.'}, status=400)

        if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
            return Response({'error': 'Please enter a valid email address.'}, status=400)

        if User.objects.filter(username=email).exists():
            return Response({'error': 'This email is already registered!'}, status=400)
        if Employee.objects.filter(email=email).exists():
            return Response({'error': 'Email already exists in employees!'}, status=400)
        if Employee.objects.filter(mobile_no=mobile_no).exists():
            return Response({'error': 'Mobile number already exists!'}, status=400)

        name_parts = employee_name.split(' ', 1)
        first_name = name_parts[0].strip()
        last_name = name_parts[1].strip() if len(name_parts) > 1 else ''
        staff_id = generate_staff_id()

        try:
            user = User.objects.create_user(
                username=email,
                password=mobile_no,
                email=email,
                first_name=first_name,
                last_name=last_name,
            )
            employee = Employee.objects.create(
                user=user,
                staff_id=staff_id,
                email=email,
                first_name=first_name,
                last_name=last_name,
                mobile_no=mobile_no,
                date_of_birth=date_of_birth,
                designation=role,
                branch=branch,
                gender=gender,
                address=address,
                photo=photo if photo else None,
                id_proof=id_proof if id_proof else None,
                signature=signature if signature else None,
            )

            # -- Send welcome email with login credentials (async) -------------
            try:
                branch_display = {
                    '100ft': '100 Feet Road',
                    'hopes': 'Hopes',
                    'kuniyamuthur': 'Kuniyamuthur',
                }.get(branch.lower(), branch.capitalize())
                portal_url = get_portal_url(request)

                send_email_async(
                    subject='Welcome to IIE Pulse - Your Login Credentials',
                    message=f"""Dear {first_name},

Welcome to IIE Pulse! Your account has been created successfully.

----------------------------------------
YOUR LOGIN CREDENTIALS
----------------------------------------

  Portal URL  :  {portal_url}
  Username    :  {email}
  Password    :  {mobile_no}
  Staff ID    :  {staff_id}
  Role        :  {role.capitalize()}
  Branch      :  {branch_display}

----------------------------------------

Please log in using the above credentials.
For security, we recommend changing your password after your first login.

If you have any trouble accessing your account, please contact your administrator.

Best regards,
IIE Pulse Team
Indra Institute of Education
{portal_url}
""",
                    recipient_list=[email],
                )
                logger.info("Welcome email queued for employee %s", email)
            except Exception as mail_err:
                logger.warning("Welcome email queueing failed for employee %s: %s", email, mail_err)
            # ---------------------------------------------------------

            return Response({
                'message': f"Employee '{first_name}' added successfully!",
                'staff_id': staff_id,
                'employee': EmployeeSerializer(employee).data,
                'next_staff_id': generate_staff_id(),
            }, status=201)

        except Exception as e:
            return Response({'error': str(e)}, status=400)


class EmployeeDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Employee.objects.all()
    serializer_class = EmployeeSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def partial_update(self, request, *args, **kwargs):
        employee = self.get_object()
        new_email = request.data.get('email', '').strip().lower()

        # If email changed, update the Django User too
        if new_email and new_email != employee.email:
            # Check not already taken by another user
            if User.objects.filter(username=new_email).exclude(pk=employee.user.pk).exists():
                return Response({'error': 'This email is already registered!'}, status=400)
            employee.user.username = new_email
            employee.user.email = new_email
            employee.user.save()

        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        employee = self.get_object()
        user = employee.user
        employee.delete()
        user.delete()
        return Response({'message': 'Employee deleted.'}, status=204)

class EmployeeProfileView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        try:
            emp = Employee.objects.get(user=request.user)
            return Response(EmployeeSerializer(emp).data)
        except Employee.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)

    def patch(self, request):
        employee = Employee.objects.filter(user=request.user).first()
        if not employee:
            return Response({'error': 'Not found'}, status=404)
        allowed = ('first_name', 'last_name', 'mobile_no', 'date_of_birth', 'address', 'gender', 'photo', 'signature')
        signature = request.FILES.get('signature')
        if signature and (not str(signature.content_type).startswith('image/') or signature.size > 2 * 1024 * 1024):
            return Response({'error': 'Signature must be an image under 2 MB.'}, status=400)
        data = {key: request.data[key] for key in allowed if key in request.data}
        serializer = EmployeeSerializer(employee, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        employee.user.first_name = employee.first_name
        employee.user.last_name = employee.last_name or ''
        employee.user.save(update_fields=['first_name', 'last_name'])
        return Response(serializer.data)


# -- BATCHES ------------------------------------------------------------------

def _request_id_list(data, *keys):
    values = []
    for key in keys:
        if hasattr(data, 'getlist'):
            values.extend(data.getlist(key))
        raw = data.get(key)
        if raw is None:
            continue
        if isinstance(raw, (list, tuple, set)):
            values.extend(raw)
        else:
            values.extend(str(raw).split(','))
    clean = []
    seen = set()
    for value in values:
        value = str(value or '').strip()
        if value and value.isdigit() and value not in seen:
            seen.add(value)
            clean.append(int(value))
    return clean


def _batch_trainer_ids_from_request(data):
    ids = _request_id_list(data, 'trainer_ids', 'trainers', 'faculty_ids')
    if not ids:
        for assignment in _staff_assignments_from_request(data):
            staff_id = assignment.get('staff_id')
            if staff_id:
                ids.append(staff_id)
    if not ids:
        ids = _request_id_list(data, 'faculty')
    return ids


def _staff_assignments_from_request(data):
    raw = data.get('staff_assignments') if hasattr(data, 'get') else None
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = []
    if not isinstance(raw, list):
        return []

    assignments = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        staff_id = item.get('staff_id') or item.get('staff') or item.get('trainer_id')
        timing = item.get('timing') or item.get('batch_timing')
        try:
            staff_id = int(staff_id)
        except (TypeError, ValueError):
            continue
        assignments.append({'staff_id': staff_id, 'timing': str(timing or '').strip()})
    return assignments


def _trainer_timings_from_request(data):
    timings = {}
    for assignment in _staff_assignments_from_request(data):
        if assignment.get('timing'):
            timings[str(assignment['staff_id'])] = assignment['timing']

    raw = data.get('trainer_timings') if hasattr(data, 'get') else None
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = {}
    if isinstance(raw, dict):
        timings.update({str(key): str(value or '').strip() for key, value in raw.items() if str(value or '').strip()})

    for key in data.keys():
        match = re.match(r'^trainer_timings\[(\d+)\]$', str(key))
        if match:
            value = data.get(key)
            if value:
                timings[match.group(1)] = str(value).strip()
    return timings


def _student_course_ids_from_request(data):
    ids = _request_id_list(data, 'course_ids', 'courses')
    raw_course = data.get('course')
    if ids or not raw_course:
        return ids
    raw_parts = raw_course if isinstance(raw_course, (list, tuple, set)) else str(raw_course).split(',')
    names = [str(part or '').strip() for part in raw_parts if str(part or '').strip()]
    if len(names) == 1 and names[0].isdigit():
        return [int(names[0])]
    course_ids = []
    for name in names:
        course = Courses.objects.filter(course_name__iexact=name).first()
        if course:
            course_ids.append(course.id)
    return course_ids


def _decimal_amount(value, default='0'):
    try:
        if value in (None, ''):
            return Decimal(default)
        return Decimal(str(value)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('Enter a valid fee or discount amount.')


def _student_course_fee_overrides_from_request(data):
    raw = data.get('course_fee_overrides') if hasattr(data, 'get') else None
    if not raw:
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raise ValueError('Invalid course fee details.')
    if not isinstance(raw, dict):
        raise ValueError('Invalid course fee details.')
    return raw


def _course_enrollment_fee_defaults(course, fee_overrides=None):
    fee_overrides = fee_overrides or {}
    override = fee_overrides.get(str(course.id)) or fee_overrides.get(course.id) or {}
    if not isinstance(override, dict):
        override = {}

    course_fee = _decimal_amount(override.get('course_fee'), course.fee or '0')
    if course_fee < 0:
        raise ValueError('Course fee cannot be negative.')

    eligible_discount = _decimal_amount(
        override.get('eligible_discount', override.get('discount_amount')),
        '0',
    )
    if eligible_discount < 0:
        raise ValueError('Discount amount cannot be negative.')
    if eligible_discount > course_fee:
        raise ValueError(f"Discount cannot be greater than {course.course_name} course fee.")

    actual_fee = course_fee - eligible_discount
    defaults = {
        'course_fee': course_fee,
        'eligible_discount': eligible_discount,
        'actual_fee': actual_fee,
    }
    if 'payment_plan' not in override:
        return defaults
    plan = override.get('payment_plan')
    if plan not in ('full', 'installments'):
        raise ValueError('Choose full payment or installments.')
    if plan == 'installments' and course_fee <= Decimal('18900'):
        raise ValueError('Installments are available only when the course fee is above 18,900. Choose full payment.')
    registration = _decimal_amount(override.get('registration_amount'), '0')
    if registration < 0 or registration > actual_fee:
        raise ValueError('Registration amount must be between zero and actual course fee.')
    if registration != registration.to_integral_value():
        raise ValueError('Registration amount must be a whole rupee amount.')
    remaining = actual_fee - registration
    first_due = parse_date(str(override.get('installment_1_due_date') or ''))
    second_due = parse_date(str(override.get('installment_2_due_date') or '')) if plan == 'installments' else None
    today = timezone.localdate()
    if remaining > 0 and (not first_due or first_due < today):
        raise ValueError('Choose a current or future first payment due date.')
    if plan == 'installments' and remaining > 0 and (not second_due or second_due < today or second_due < first_due):
        raise ValueError('Choose a current or future second installment due date after the first.')
    first = remaining if plan == 'full' else (remaining / 2).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    third = None
    third_due = None
    second = remaining - first if plan == 'installments' else None
    if plan == 'installments' and 'installment_3_amount' in override:
        amounts = [_decimal_amount(override.get(f'installment_{n}_amount')) for n in (1, 2, 3)]
        if any(not amount.is_finite() or amount < 0 for amount in amounts) or sum(amounts) != remaining:
            raise ValueError('The three installment amounts must total the balance after registration.')
        if any(amount != amount.to_integral_value() for amount in amounts):
            raise ValueError('Installment amounts must be whole rupee amounts.')
        first, second, third = amounts
        third_due = parse_date(str(override.get('installment_3_due_date') or ''))
        if remaining > 0 and (not third_due or third_due < second_due):
            raise ValueError('Choose a third installment due date on or after the second.')
    if plan == 'full' and _decimal_amount(override.get('installment_1_amount'), '0') != remaining:
        raise ValueError('Full payment must equal the fee remaining after registration.')
    defaults.update({'registration_amount': registration, 'payment_plan': plan,
        'installment_1_amount': first, 'installment_1_due_date': first_due,
        'installment_2_amount': second,
        'installment_2_due_date': second_due, 'installment_3_due_date': third_due,
        'installment_3_amount': third, 'installment_4_due_date': None})
    return defaults


def _sync_student_course_enrollments(student, course_ids, actor=None, allow_empty=False, fee_overrides=None):
    course_ids = [int(cid) for cid in course_ids if cid]
    if not course_ids and not allow_empty:
        raise ValueError('Select at least one course.')

    courses = list(Courses.objects.filter(id__in=course_ids).order_by('course_name'))
    found_ids = {course.id for course in courses}
    missing = [str(cid) for cid in course_ids if cid not in found_ids]
    if missing:
        raise Courses.DoesNotExist(f"Course not found: {', '.join(missing)}")

    target_ids = set(course_ids)
    for enrollment in student.course_enrollments.select_related('course').all():
        if enrollment.course_id in target_ids:
            course_fee_defaults = _course_enrollment_fee_defaults(enrollment.course, fee_overrides)
            changed = []
            if not enrollment.is_active:
                enrollment.is_active = True
                changed.append('is_active')
            for key, value in course_fee_defaults.items():
                if getattr(enrollment, key) != value:
                    setattr(enrollment, key, value)
                    changed.append(key)
            if changed:
                enrollment.save(update_fields=[*changed, 'updated_at'])
        elif enrollment.is_active:
            active_batch_assignments = StudentBatchEnrollment.objects.filter(
                student=student,
                course_enrollment=enrollment,
                is_active=True,
            )
            removed_batch_ids = list(active_batch_assignments.values_list('batch_id', flat=True))
            if removed_batch_ids:
                active_batch_assignments.update(is_active=False)
                FeePayment.objects.filter(
                    student=student,
                    batch_id__in=removed_batch_ids,
                    amount_paid=0,
                ).delete()
                if student.assigned_batch_id in removed_batch_ids:
                    remaining_assignment = StudentBatchEnrollment.objects.filter(
                        student=student,
                        is_active=True,
                    ).select_related('batch', 'batch__faculty').order_by('-assigned_at').first()
                    student.assigned_batch = remaining_assignment.batch if remaining_assignment else None
                    student.assigned_staff = (
                        remaining_assignment.batch.faculty
                        if remaining_assignment and remaining_assignment.batch
                        else None
                    )
                    student.save(update_fields=['assigned_batch', 'assigned_staff', 'updated_at'])
            enrollment.is_active = False
            enrollment.save(update_fields=['is_active', 'updated_at'])

    enrollments = []
    for course in courses:
        course_fee_defaults = _course_enrollment_fee_defaults(course, fee_overrides)
        enrollment, _ = StudentCourseEnrollment.objects.update_or_create(
            student=student,
            course=course,
            defaults={
                'is_active': True,
                'enrolled_by': actor,
                **course_fee_defaults,
            },
        )
        enrollments.append(enrollment)

    if courses:
        student.course = ', '.join(course.course_name for course in courses)
        student.save(update_fields=['course', 'updated_at'])
    return enrollments


def _active_student_course_enrollment(student, course):
    enrollment, _ = StudentCourseEnrollment.objects.update_or_create(
        student=student,
        course=course,
        defaults={'is_active': True},
    )
    changed = []
    if enrollment.course_fee is None:
        enrollment.course_fee = course.fee or Decimal('0')
        changed.append('course_fee')
    if enrollment.actual_fee is None:
        enrollment.actual_fee = Decimal(str(enrollment.course_fee or 0)) - Decimal(str(enrollment.eligible_discount or 0))
        changed.append('actual_fee')
    if changed:
        enrollment.save(update_fields=[*changed, 'updated_at'])
    return enrollment


def _trainer_user_recipients_for_batch(batch):
    recipients = []
    trainers = Employee.objects.filter(
        Q(id=batch.faculty_id) | Q(batch_trainer_assignments__batch=batch)
    ).distinct()
    for trainer in trainers:
        if trainer.user:
            recipients.append(trainer.user)
    return recipients


def _sync_batch_trainers(batch, trainer_ids, trainer_timings=None):
    trainer_ids = [int(tid) for tid in trainer_ids if tid]
    trainer_timings = trainer_timings or {}
    if not trainer_ids:
        raise ValueError('Select at least one trainer.')
    trainers = list(Employee.objects.filter(id__in=trainer_ids))
    found_ids = {trainer.id for trainer in trainers}
    missing = [str(tid) for tid in trainer_ids if tid not in found_ids]
    if missing:
        raise Employee.DoesNotExist(f"Trainer not found: {', '.join(missing)}")

    primary_id = trainer_ids[0]
    if batch.faculty_id != primary_id:
        batch.faculty_id = primary_id
        batch.save(update_fields=['faculty'])

    BatchTrainerAssignment.objects.filter(batch=batch).exclude(trainer_id__in=trainer_ids).delete()
    for trainer_id in trainer_ids:
        BatchTrainerAssignment.objects.update_or_create(
            batch=batch,
            trainer_id=trainer_id,
            defaults={
                'is_primary': trainer_id == primary_id,
                'batch_timing': trainer_timings.get(str(trainer_id)) or batch.batch_timing,
            },
        )
    BatchTrainerAssignment.objects.filter(batch=batch).exclude(trainer_id=primary_id).update(is_primary=False)


def _add_batch_trainers(batch, trainer_ids, trainer_timings=None):
    trainer_ids = [int(tid) for tid in trainer_ids if tid]
    trainer_timings = trainer_timings or {}
    if not trainer_ids:
        return
    trainers = list(Employee.objects.filter(id__in=trainer_ids))
    found_ids = {trainer.id for trainer in trainers}
    missing = [str(tid) for tid in trainer_ids if tid not in found_ids]
    if missing:
        raise Employee.DoesNotExist(f"Trainer not found: {', '.join(missing)}")

    existing_primary = BatchTrainerAssignment.objects.filter(batch=batch, is_primary=True).first()
    primary_id = existing_primary.trainer_id if existing_primary else (batch.faculty_id or trainer_ids[0])
    if not batch.faculty_id:
        batch.faculty_id = primary_id
        batch.save(update_fields=['faculty'])

    for trainer_id in trainer_ids:
        BatchTrainerAssignment.objects.update_or_create(
            batch=batch,
            trainer_id=trainer_id,
            defaults={
                'is_primary': trainer_id == primary_id,
                'batch_timing': trainer_timings.get(str(trainer_id)) or batch.batch_timing,
            },
        )


def _student_enrolled_batches(student):
    batches = []
    seen = set()
    for enrollment in student.batch_enrollments.filter(is_active=True).select_related('batch').order_by('-assigned_at'):
        batches.append(enrollment.batch)
        seen.add(enrollment.batch_id)
    if student.assigned_batch and student.assigned_batch_id not in seen:
        batches.append(student.assigned_batch)
    return batches


def _student_completed_enrollment_batches(student):
    """Return historical batches for courses the student has completed.

    Completing a course intentionally closes its enrollment so the learner is
    removed from staff operational lists.  The closed enrollment must still be
    available to the learner for course history and lifelong learning content.
    """
    if not student:
        return []

    identity_filter = Q(original_student_id=str(student.id)) | Q(
        original_student_id=student.student_id
    )
    completed_rows = list(
        CompletedStudent.objects.filter(
            completion_type='full',
        ).filter(identity_filter).values('batch_id', 'course_name', 'course')
    )
    if not completed_rows:
        return []

    completed_batch_ids = {
        str(row['batch_id']) for row in completed_rows if row.get('batch_id')
    }
    completed_course_names = {
        str(row.get('course_name') or row.get('course') or '').strip().casefold()
        for row in completed_rows
        if row.get('course_name') or row.get('course')
    }
    batches = []
    seen_batch_ids = set()
    for enrollment in student.batch_enrollments.filter(
        is_active=False,
    ).select_related('batch', 'batch__course_name').order_by('-assigned_at'):
        batch = enrollment.batch
        course_name = (
            batch.course_name.course_name.casefold()
            if batch and batch.course_name and batch.course_name.course_name
            else ''
        )
        if str(enrollment.batch_id) in completed_batch_ids or course_name in completed_course_names:
            batches.append(batch)
            seen_batch_ids.add(batch.id)

    # Older completion records may predate StudentBatchEnrollment.  Their
    # stored batch id is sufficient to preserve the learner's own history.
    legacy_batch_ids = [
        int(batch_id) for batch_id in completed_batch_ids
        if batch_id.isdigit() and int(batch_id) not in seen_batch_ids
    ]
    if legacy_batch_ids:
        batches.extend(Batches.objects.filter(id__in=legacy_batch_ids).select_related('course_name'))
    return batches


def _student_learning_batches(student):
    """Return active batches plus completed-course history for student access."""
    batches = []
    seen = set()
    for batch in _student_enrolled_batches(student) + _student_completed_enrollment_batches(student):
        if batch and batch.id not in seen:
            batches.append(batch)
            seen.add(batch.id)
    return batches


def _student_course_batches(student, course_id):
    return [
        batch for batch in _student_learning_batches(student)
        if batch.course_name_id == course_id
    ]


def _student_accessible_batches(student):
    batches = []
    seen = set()
    for batch in _student_learning_batches(student):
        if batch and batch.id not in seen:
            batches.append(batch)
            seen.add(batch.id)
    reassignment_batches = Batches.objects.filter(
        Q(reassigned_from_records__student=student) |
        Q(reassigned_to_records__student=student)
    ).distinct()
    for batch in reassignment_batches:
        if batch and batch.id not in seen:
            batches.append(batch)
            seen.add(batch.id)
    return batches


def _student_current_content_batches(student):
    """Return every batch whose learning content remains visible to a student.

    ``assigned_batch`` is the legacy primary-batch field.  A student can now
    have multiple active course/batch enrollments.  A completed course remains
    in this student-only list so materials, quizzes, and tests assigned after
    graduation continue to be available, while its inactive enrollment keeps
    it excluded from staff operational workflows.
    """
    return _student_accessible_batches(student) if student else []


def _push_enrolled_students(title, body, route, data=None):
    from .models import StudentPushToken

    registered = StudentPushToken.objects.values_list('user_id', flat=True)
    user_ids = Students.objects.filter(user_id__in=registered).values_list('user_id', flat=True)
    queue_student_push(user_ids, title, body, route, data)


def _notify_shared_content(title, body, module, item_id=None, media_type=None):
    route = '/welcome'
    data = {'module': module}
    if item_id is not None:
        data['itemId'] = item_id
    if media_type:
        data['mediaType'] = media_type
    _push_enrolled_students(title, body, route, data)
    queue_all_public_push(title, body, route, data)


def _push_batch_students(batch, title, body, route):
    from .models import StudentPushToken

    registered = StudentPushToken.objects.values_list('user_id', flat=True)
    students = Students.objects.filter(user_id__in=registered).select_related('assigned_batch')
    user_ids = [
        student.user_id for student in students
        if batch.id in {item.id for item in _student_current_content_batches(student)}
    ]
    queue_student_push(user_ids, title, body, route)


def _two_day_window(day, assigned_at=None):
    if not day:
        assigned = parse_datetime(assigned_at) if isinstance(assigned_at, str) else assigned_at
        day = timezone.localtime(assigned).date() if timezone.is_aware(assigned) else assigned.date()
    start = timezone.make_aware(datetime.combine(day if hasattr(day, 'year') else parse_date(str(day)), datetime.min.time()))
    if assigned_at:
        assigned = parse_datetime(assigned_at) if isinstance(assigned_at, str) else assigned_at
        if timezone.is_naive(assigned):
            assigned = timezone.make_aware(assigned)
        start = max(start, assigned)
    return start, start + timedelta(hours=48)


def _test_availability_window(assignment):
    return _two_day_window(assignment.test_date or assignment.test.test_date, assignment.assigned_date)


def _quiz_availability_window(quiz, schedule=None):
    if schedule:
        return _two_day_window(schedule['test_date'], schedule.get('assigned_at'))
    # Historical direct-batch quizzes have no per-batch assignment timestamp.
    start = max(value for value in (quiz.start_date, quiz.publish_date, quiz.created_at) if value)
    return start, start + timedelta(hours=48)


def _duration(value):
    minutes = int(str(value))
    if not 1 <= minutes <= 2880:
        raise ValueError('Duration must be 1 to 2880 minutes.')
    return minutes


def _clock_spec(student, kind, pk, assignment_id=None, *, at=None):
    now = at or timezone.now()
    batches = _student_current_content_batches(student)
    if kind == 'test':
        assignments = AssignedTest.objects.filter(test_id=pk, batch__in=batches).order_by('-assigned_date')
        if assignment_id:
            assignments = assignments.filter(pk=assignment_id)
        windows = [(a.test_date, a.assigned_date, a.duration_minutes, f't:{a.pk}:{a.assigned_date.isoformat()}') for a in assignments if a.duration_minutes]
    else:
        quiz = Quiz.objects.filter(pk=pk, quiz_scope='staff_batch', is_published=True).first()
        if not quiz:
            return None
        ids = {str(b.pk) for b in batches}
        windows = [(s['test_date'], s.get('assigned_at'), s['duration_minutes'], f'q:{pk}:{k}:{s["test_date"]}:{s["duration_minutes"]}:{s.get("assigned_at", "")}') for k,s in quiz.batch_schedules.items() if k in ids and s.get('duration_minutes')]
    for day, assigned_at, minutes, key in windows:
        start, end = _two_day_window(day, assigned_at)
        if start <= now < end:
            return key, minutes, end
    return None


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def start_assessment_clock(request, kind, pk):
    from .models import AssessmentClock
    student = Students.objects.filter(user=request.user).first()
    if not student or kind not in ('test', 'quiz'):
        return Response({'error': 'Unavailable assessment.'}, status=403)
    spec = _clock_spec(student, kind, pk, request.data.get('assignment_id'))
    if not spec:
        return Response({'error': 'This assessment is outside its 48-hour availability window.'}, status=400)
    key, minutes, expiry = spec
    now = timezone.now()
    clock, _ = AssessmentClock.objects.get_or_create(student=student, schedule_key=key, defaults={'deadline': min(expiry, now + timedelta(minutes=minutes))})
    if clock.deadline <= now:
        return Response({'error': 'Your attempt time has expired.'}, status=400)
    return Response({'deadline': clock.deadline, 'seconds': int((clock.deadline-now).total_seconds())})


def _clock_valid(student, spec):
    from .models import AssessmentClock
    return spec and AssessmentClock.objects.filter(student=student, schedule_key=spec[0], deadline__gt=timezone.now()).exists()


def _student_quiz_window_status(quiz, student):
    now = timezone.localtime()
    if quiz.batch_schedules:
        ids = {str(batch.id) for batch in _student_current_content_batches(student)}
        windows = [value for key, value in quiz.batch_schedules.items() if key in ids]
        states = []
        for value in windows:
            start, end = _quiz_availability_window(quiz, value)
            states.append('upcoming' if now < start else 'expired' if now >= end else 'available')
        return 'available' if 'available' in states else 'upcoming' if 'upcoming' in states else 'expired'
    start, end = _quiz_availability_window(quiz)
    return 'upcoming' if now < start else 'expired' if now >= end else 'available'


def _student_can_access_material(student, material):
    """Allow material only when it is assigned to one active student batch."""
    if not student:
        return False
    material_batch_ids = set(material.assignments.values_list('batch_id', flat=True))
    if material.batch_id:
        material_batch_ids.add(material.batch_id)
    student_batch_ids = {batch.id for batch in _student_current_content_batches(student)}
    return bool(material_batch_ids.intersection(student_batch_ids))


def _parallel_course_batches(batch):
    """Current parallel batches that use one course-level shared logsheet.

    A course can have years of finished batches.  They are not parallel with
    a currently running batch and must never be traversed when one trainer
    ticks a session, otherwise a single click becomes increasingly slow as
    course history grows.
    """
    if not batch or not batch.course_name_id:
        return []
    return list(
        Batches.objects.filter(
            course_name_id=batch.course_name_id,
            is_archived=False,
            start_date__lte=batch.end_date,
            end_date__gte=batch.start_date,
        ).select_related('course_name')
    )


def _is_batch_trainer(batch, employee):
    if not employee:
        return False
    return batch.faculty_id == employee.id or BatchTrainerAssignment.objects.filter(batch=batch, trainer=employee).exists()


def _is_previous_trainer_for_batch(batch, employee):
    if not batch or not employee:
        return False
    return ReassignedStudentRecord.objects.filter(
        source_batch=batch,
        previous_trainer=employee,
    ).exists()


def _has_active_batch_control(batch, employee):
    if not _is_batch_trainer(batch, employee):
        return False
    return True


def _previous_reassigned_batches_for_trainer(employee):
    if not employee:
        return Batches.objects.none()
    return Batches.objects.filter(
        reassigned_from_records__previous_trainer=employee
    ).exclude(Q(faculty=employee) | Q(trainer_assignments__trainer=employee)).select_related('course_name', 'faculty').prefetch_related(
        'trainer_assignments__trainer'
    ).distinct().order_by('-reassigned_from_records__reassigned_at')


def _reassignment_history_batches_for_trainer(employee):
    if not employee:
        return Batches.objects.none()
    return Batches.objects.filter(
        Q(reassigned_from_records__previous_trainer=employee) |
        Q(reassigned_from_records__reassigned_trainer=employee)
    ).select_related('course_name', 'faculty').prefetch_related(
        'trainer_assignments__trainer'
    ).distinct()

class BatchListCreateView(generics.ListAPIView):
    queryset = Batches.objects.select_related('course_name', 'faculty').prefetch_related(
        'trainer_assignments__trainer'
    ).filter(is_archived=False).order_by('-created_at')
    serializer_class = BatchSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        access = self.request.query_params.get('access')
        search = (self.request.query_params.get('search') or '').strip()
        
        # Get faculty filter from query params
        faculty_id = self.request.query_params.get('faculty')
        if faculty_id:
            qs = qs.filter(Q(faculty__id=faculty_id) | Q(trainer_assignments__trainer_id=faculty_id)).distinct()
        
        # For non-admin users
        if not (user.is_superuser or user.is_staff):
            try:
                emp = Employee.objects.get(user=user)
                if emp.designation.lower() == 'counselor':
                    qs = qs.filter(branch=emp.branch)
                elif emp.designation.lower() in ['trainer', 'mentor']:
                    if access == 'previous':
                        qs = _previous_reassigned_batches_for_trainer(emp)
                        return self._apply_search(qs, search)
                    # If faculty filter not provided, filter by the logged-in staff
                    if not faculty_id:
                        qs = qs.filter(Q(faculty=emp) | Q(trainer_assignments__trainer=emp)).distinct()
            except Employee.DoesNotExist:
                return qs.none()
        
        return self._apply_search(qs, search)

    def _apply_search(self, qs, search):
        if not search:
            return qs
        student_matches = active_students_queryset().filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(user__username__icontains=search) |
            Q(student_id__icontains=search),
            Q(assigned_batch__isnull=False) | Q(batch_enrollments__isnull=False)
        )
        return qs.filter(
            Q(batch_number__icontains=search) |
            Q(batch_code__icontains=search) |
            Q(course_name__course_name__icontains=search) |
            Q(course_type__icontains=search) |
            Q(batch_timing__icontains=search) |
            Q(faculty__first_name__icontains=search) |
            Q(faculty__last_name__icontains=search) |
            Q(faculty__user__username__icontains=search) |
            Q(trainer_assignments__trainer__first_name__icontains=search) |
            Q(trainer_assignments__trainer__last_name__icontains=search) |
            Q(trainer_assignments__trainer__user__username__icontains=search) |
            Q(student_enrollments__student__in=student_matches) |
            Q(batch_students__in=student_matches)
        ).distinct()

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        # Reassignment batches created before batch-code support can still
        # have only their internal batch number. Backfill the display code the
        # first time they are listed so staff never see that internal value.
        for batch in queryset.filter(
            Q(batch_code__isnull=True) | Q(batch_code='')
        ).select_related('course_name', 'faculty'):
            batch.batch_code = generate_batch_code(
                batch.course_name,
                batch.faculty,
                batch.start_date,
                batch.batch_timing,
                batch.id,
            )
            batch.save(update_fields=['batch_code'])
        batch_ids = list(queryset.values_list('id', flat=True))
        student_count_map = {batch_id: set() for batch_id in batch_ids}
        if batch_ids:
            student_qs = active_students_queryset().filter(
                Q(assigned_batch_id__in=batch_ids) |
                Q(batch_enrollments__batch_id__in=batch_ids, batch_enrollments__is_active=True)
            ).prefetch_related(
                Prefetch(
                    'batch_enrollments',
                    queryset=StudentBatchEnrollment.objects.filter(is_active=True, batch_id__in=batch_ids).only('student_id', 'batch_id'),
                )
            ).only('id', 'assigned_batch_id').distinct()
            for student in student_qs:
                if student.assigned_batch_id in student_count_map:
                    student_count_map[student.assigned_batch_id].add(student.id)
                for enrollment in student.batch_enrollments.all():
                    if enrollment.batch_id in student_count_map:
                        student_count_map[enrollment.batch_id].add(student.id)
        count_map = {batch_id: len(student_ids) for batch_id, student_ids in student_count_map.items()}
        serializer = self.get_serializer(queryset, many=True, context={**self.get_serializer_context(), 'student_count_map': count_map})
        data = serializer.data
        return Response({
            'results': data,
            'count': queryset.count()
        })
    
class BatchCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        data = request.data
        batch_number = data.get('batch_number', '').strip()
        course_type = data.get('course_type', '').strip()
        course_name_id = data.get('course_name', '').strip()
        staff_assignments = _staff_assignments_from_request(data)
        trainer_ids = _batch_trainer_ids_from_request(data)
        trainer_timings = _trainer_timings_from_request(data)
        faculty_id = str(trainer_ids[0]) if trainer_ids else ''
        start_date = data.get('start_date', '').strip()
        batch_timing = data.get('batch_timing', '').strip()
        if not batch_timing and trainer_ids:
            batch_timing = trainer_timings.get(str(trainer_ids[0]), '').strip()
        branch = data.get('branch', '').strip()
        logsheet_file = request.FILES.get('logsheet_file')

        employee = None
        try:
            employee = Employee.objects.get(user=request.user)
        except Employee.DoesNotExist:
            pass

        if not batch_number and branch:
            batch_number = generate_batch_number(branch)

        missing = []
        if not batch_number: missing.append('Batch Number')
        if not course_type: missing.append('Course Type')
        if not course_name_id: missing.append('Course Name')
        if not faculty_id: missing.append('Trainer')
        if not start_date: missing.append('Start Date')
        if not batch_timing: missing.append('Batch Timing')
        if not branch: missing.append('Branch')
        if missing:
            return Response({'error': f"Missing: {', '.join(missing)}"}, status=400)
        if staff_assignments and len(staff_assignments) < 2:
            return Response({'error': 'Parallel batch requires at least two staff assignments.'}, status=400)
        if staff_assignments:
            assignment_staff_ids = [item['staff_id'] for item in staff_assignments]
            if len(set(assignment_staff_ids)) != len(assignment_staff_ids):
                return Response({'error': 'Duplicate staff selected for parallel batch.'}, status=400)
            missing_timing_ids = [str(item['staff_id']) for item in staff_assignments if not item.get('timing')]
            if missing_timing_ids:
                return Response({'error': f"Missing timing for staff: {', '.join(missing_timing_ids)}"}, status=400)

        if employee and employee.designation.lower() == 'counselor':
            if branch != employee.branch:
                return Response({'error': f'You can only create batches for your own branch ({employee.branch})!'}, status=403)
            try:
                selected_trainers = Employee.objects.filter(id__in=trainer_ids)
                if selected_trainers.count() != len(trainer_ids):
                    return Response({'error': 'Selected trainer not found!'}, status=404)
                if selected_trainers.exclude(branch=employee.branch).exists():
                    return Response({'error': 'Selected trainer is not from your branch!'}, status=403)
            except Employee.DoesNotExist:
                return Response({'error': 'Selected trainer not found!'}, status=404)

        if Batches.objects.filter(batch_number=batch_number).exists():
            next_batch_number = generate_batch_number(branch) if branch else ''
            if next_batch_number and next_batch_number != batch_number:
                batch_number = next_batch_number
            else:
                return Response({
                    'error': f"Batch number '{batch_number}' already exists. Please refresh the batch number and try again.",
                    'next_batch_number': next_batch_number,
                }, status=400)

        try:
            course = Courses.objects.get(id=course_name_id)
            faculty = Employee.objects.get(id=faculty_id)
        except Courses.DoesNotExist:
            return Response({'error': 'Selected course not found!'}, status=404)
        except Employee.DoesNotExist:
            return Response({'error': 'Selected faculty not found!'}, status=404)

        try:
            calculated_end_date = calculate_batch_end_date(course, start_date)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)

        batch = Batches(
            batch_number=batch_number,
            batch_code=generate_batch_code(course, faculty, start_date, batch_timing),
            course_type=course_type,
            course_name=course,
            faculty=faculty,
            start_date=start_date,
            end_date=calculated_end_date,
            batch_timing=batch_timing,
            branch=branch,
        )
        if logsheet_file:
            # A course has one shared logsheet. Existing batch-level files are
            # kept for backwards compatibility, while new uploads are stored
            # only once on the course record.
            course.course_logsheet = logsheet_file
            course.save(update_fields=['course_logsheet'])
        batch.save()
        # Build the session sheet immediately. If the course PDF is no longer
        # present on this server, the sync helper can reuse the same course's
        # established session structure from an older batch.
        sync_missing_sessions_from_logsheet(batch, prefer_course_logsheet=True)
        try:
            _sync_batch_trainers(batch, trainer_ids, trainer_timings)
        except ValueError as exc:
            batch.delete()
            return Response({'error': str(exc)}, status=400)
        except Employee.DoesNotExist:
            batch.delete()
            return Response({'error': 'Selected trainer not found!'}, status=404)

        for recipient in set(_trainer_user_recipients_for_batch(batch)):
            _queue_user_notification(
                recipient,
                request.user,
                'assignment',
                'New Batch Assigned',
                f"New Batch Assigned: {batch.batch_code or batch.batch_number} has been assigned to you.",
                True,
            )

        return Response({
            'message': f"Batch '{batch.batch_code or batch.batch_number}' created successfully!",
            'batch': BatchSerializer(batch).data,
            'next_batch_number': generate_batch_number(branch),
        }, status=201)


class BatchDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Batches.objects.all()
    serializer_class = BatchSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _can_manage_batch(self, request, batch):
        """Admins can manage every batch; counselors only manage own-branch batches."""
        if request.user.is_superuser or request.user.is_staff or getattr(request.user, 'user_type', '') == 'admin':
            return True
        employee = Employee.objects.filter(user=request.user).first()
        return bool(
            employee
            and str(employee.designation or '').lower() == 'counselor'
            and str(employee.branch or '').strip().lower() == str(batch.branch or '').strip().lower()
        )

    def partial_update(self, request, *args, **kwargs):
        batch = self.get_object()
        if not self._can_manage_batch(request, batch):
            return Response({'error': 'You can only edit batches in your own branch.'}, status=403)
        data = request.data

        # -- Update fields manually ----------------------------------------
        if data.get('course_type'):
            batch.course_type = data.get('course_type')

        if data.get('course_name'):
            try:
                course = Courses.objects.get(id=data.get('course_name'))
                batch.course_name = course
            except Courses.DoesNotExist:
                return Response({'error': 'Course not found'}, status=404)

        if data.get('faculty'):
            try:
                faculty = Employee.objects.get(id=data.get('faculty'))
                batch.faculty = faculty
            except Employee.DoesNotExist:
                return Response({'error': 'Faculty not found'}, status=404)

        trainer_ids = _batch_trainer_ids_from_request(data)
        trainer_timings = _trainer_timings_from_request(data)

        if data.get('start_date'):
            batch.start_date = data.get('start_date')

        if data.get('batch_timing'):
            batch.batch_timing = data.get('batch_timing')

        if data.get('branch'):
            batch.branch = data.get('branch')

        if data.get('batch_number'):
            batch.batch_number = data.get('batch_number')

        if 'batch_code' in data:
            batch_code = str(data.get('batch_code') or '').strip()
            if not batch_code:
                return Response({'error': 'Batch code cannot be empty.'}, status=400)
            if Batches.objects.filter(batch_code__iexact=batch_code).exclude(id=batch.id).exists():
                return Response({'error': 'Batch code already exists.'}, status=400)
            batch.batch_code = batch_code

        # -- Handle logsheet file ------------------------------------------
        if request.FILES.get('course_logsheet'):
            uploaded_logsheet = request.FILES.get('course_logsheet')
            # Parallel batches for the same course always synchronize from
            # this single course-level logsheet.
            batch.course_name.course_logsheet = uploaded_logsheet
            batch.course_name.save(update_fields=['course_logsheet'])

        try:
            batch.end_date = calculate_batch_end_date(batch.course_name, batch.start_date)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)

        if not batch.batch_code:
            batch.batch_code = generate_batch_code(batch.course_name, batch.faculty, batch.start_date, batch.batch_timing, batch.id)

        batch.save()

        if trainer_ids:
            try:
                _sync_batch_trainers(batch, trainer_ids, trainer_timings)
            except ValueError as exc:
                return Response({'error': str(exc)}, status=400)
            except Employee.DoesNotExist:
                return Response({'error': 'Trainer not found'}, status=404)

        return Response({
            'message': f"Batch '{batch.batch_code or batch.batch_number}' updated successfully!",
            'batch': BatchSerializer(batch).data,
        })

    def destroy(self, request, *args, **kwargs):
        batch = self.get_object()
        if not self._can_manage_batch(request, batch):
            return Response({'error': 'You can only delete batches in your own branch.'}, status=403)
        batch_number = batch.batch_code or batch.batch_number

        # A batch is the ownership link for materials, quizzes, tests and the
        # logsheet.  Deleting a batch with student history would cascade-delete
        # those records and take completed students' learning history away.
        # Keep the historical batch intact instead of silently losing it.
        has_learning_history = (
            batch.student_enrollments.exists()
            or CourseSession.objects.filter(batch=batch).exists()
            or StudyMaterialAssignment.objects.filter(batch=batch).exists()
            or AssignedTest.objects.filter(batch=batch).exists()
        )
        if has_learning_history:
            batch.is_archived = True
            batch.archived_at = timezone.now()
            batch.save(update_fields=['is_archived', 'archived_at'])
            return Response({
                'message': (
                    f"Batch '{batch_number}' deleted from active lists. "
                    'Student learning history remains safely available.'
                ),
                'archived': True,
            }, status=200)
        batch.delete()
        return Response({'message': f"Batch '{batch_number}' deleted successfully!"}, status=200)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def rename_batch_code(request, batch_id):
    try:
        batch = Batches.objects.select_related('course_name', 'faculty').prefetch_related('trainer_assignments__trainer').get(id=batch_id)
    except Batches.DoesNotExist:
        return Response({'error': 'Batch not found.'}, status=404)

    employee = Employee.objects.filter(user=request.user).first()
    is_admin_user = request.user.is_staff or request.user.is_superuser
    is_counselor = employee and str(employee.designation or '').lower() == 'counselor' and employee.branch == batch.branch
    is_allowed_staff = employee and (_is_batch_trainer(batch, employee) or _is_previous_trainer_for_batch(batch, employee))
    if not (is_admin_user or is_counselor or is_allowed_staff):
        return Response({'error': 'You do not have permission to rename this batch.'}, status=403)

    batch_code = str(request.data.get('batch_code') or '').strip()
    if not batch_code:
        return Response({'error': 'Batch code cannot be empty.'}, status=400)
    if Batches.objects.filter(batch_code__iexact=batch_code).exclude(id=batch.id).exists():
        return Response({'error': 'Batch code already exists.'}, status=400)

    batch.batch_code = batch_code
    batch.save(update_fields=['batch_code'])
    return Response({
        'message': 'Batch code updated successfully.',
        'batch': BatchSerializer(batch, context={'request': request}).data,
    })

# -- STUDENTS -----------------------------------------------------------------
class StudentListView(generics.ListAPIView):
    queryset = Students.objects.select_related('assigned_staff', 'assigned_batch', 'assigned_batch__course_name').prefetch_related(
        Prefetch(
            'course_enrollments',
            queryset=StudentCourseEnrollment.objects.filter(is_active=True).select_related('course').prefetch_related(
                Prefetch(
                    'batch_assignments',
                    queryset=StudentBatchEnrollment.objects.filter(is_active=True).select_related(
                        'batch',
                        'batch__course_name',
                        'batch__faculty',
                    ).prefetch_related('batch__trainer_assignments__trainer'),
                )
            ),
        ),
        Prefetch(
            'batch_enrollments',
            queryset=StudentBatchEnrollment.objects.filter(is_active=True).select_related(
                'batch',
                'batch__course_name',
                'batch__faculty',
            ).prefetch_related('batch__trainer_assignments__trainer'),
        ),
    ).all().order_by('-created_at')
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['lightweight_student_list'] = True
        return context

    def get_queryset(self):
        qs = super().get_queryset()

        # A completed course must not hide a student's other active courses.
        # Keep the shared course-aware active-student rule consistent across
        # admin, counselor, and staff lists.
        qs = qs.filter(pk__in=active_students_queryset().values('pk'))

        assigned_staff = self.request.query_params.get('assigned_staff')
        if assigned_staff:
            try:
                assigned_staff_id = int(assigned_staff)
                qs = qs.filter(assigned_staff__id=assigned_staff_id)
            except (ValueError, TypeError):
                pass

        branch = self.request.query_params.get('branch')
        if branch:
            qs = qs.filter(branch__iexact=branch.strip())

        user = self.request.user
        if not (user.is_superuser or user.is_staff):
            try:
                emp = Employee.objects.get(user=user)
                if emp.designation.lower() == 'counselor':
                    qs = qs.filter(branch=emp.branch)
                elif emp.designation.lower() in ['trainer', 'mentor']:
                    qs = qs.filter(
                        Q(assigned_staff=emp) |
                        Q(assigned_batch__faculty=emp) |
                        Q(assigned_batch__trainer_assignments__trainer=emp) |
                        Q(batch_enrollments__batch__faculty=emp, batch_enrollments__is_active=True) |
                        Q(batch_enrollments__batch__trainer_assignments__trainer=emp, batch_enrollments__is_active=True)
                    ).distinct()
            except Employee.DoesNotExist:
                return qs.none()

        return qs
    
    def list(self, request, *args, **kwargs):
        try:
            return super().list(request, *args, **kwargs)
        except Exception as e:
            logger.exception("Unhandled exception in StudentListView.list")
            return Response({
                'error': 'Student list retrieval failed',
                'details': str(e),
                'view': 'StudentListView.list'
            }, status=500)
    
class StudentCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @transaction.atomic
    def post(self, request):
        data = request.data
        student_id_input = data.get('student_id', '').strip()
        first_name = data.get('first_name', '').strip()
        last_name = data.get('last_name', '').strip()
        email = data.get('email', '').strip().lower()
        mobile_no = data.get('mobile_no', '').strip()
        date_of_birth = data.get('date_of_birth', '').strip()
        city = data.get('city', '').strip()
        state = data.get('state', '').strip()
        qualification = data.get('qualification', '').strip()
        course_ids = _student_course_ids_from_request(data)
        try:
            course_fee_overrides = _student_course_fee_overrides_from_request(data)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        gender = data.get('gender', '').strip()
        branch = data.get('branch', '').strip()
        student_mode = data.get('student_mode', 'classroom').strip().lower()
        photo = request.FILES.get('photo')

        if student_mode not in {'online', 'classroom'}:
            return Response({'error': 'Student mode must be Online or Classroom.'}, status=400)

        employee = None
        try:
            employee = Employee.objects.get(user=request.user)
        except Employee.DoesNotExist:
            pass

        if employee and employee.designation.lower() == 'counselor':
            if branch.lower() != employee.branch.lower():
                return Response({'error': f'You can only add students to your own branch ({employee.branch})!'}, status=403)

        if not (request.user.is_staff or request.user.is_superuser or
                (employee and employee.designation.lower() == 'counselor')):
            return Response({'error': 'Counselor or admin access required.'}, status=403)
        public_registration = None
        if data.get('public_user_id'):
            try:
                registration_id = int(data['public_user_id'])
            except (TypeError, ValueError):
                return Response({'error': 'Invalid public registration ID.'}, status=400)
            public_registration = PublicUser.objects.select_for_update().filter(pk=registration_id).first()
            if not public_registration:
                return Response({'error': 'Public registration not found.'}, status=404)
            if public_registration.enrolled_student_id:
                return Response({'error': 'Public registration is already enrolled.'}, status=409)
            if str(public_registration.branch).lower() != branch.lower():
                return Response({'error': 'Public registration must belong to the enrollment branch.'}, status=403)

        if not student_id_input and branch:
            student_id_input = generate_student_id(branch)

        if not all([student_id_input, first_name, email, mobile_no, date_of_birth, city, state, qualification, branch]) or not course_ids:
            return Response({'error': 'Please fill in all required fields.'}, status=400)

        try:
            selected_courses = list(Courses.objects.filter(id__in=course_ids).order_by('course_name'))
            if len(selected_courses) != len(course_ids):
                return Response({'error': 'One or more selected courses were not found.'}, status=404)
        except Courses.DoesNotExist:
            return Response({'error': 'Selected course not found.'}, status=404)

        course_name = ', '.join(course.course_name for course in selected_courses)

        existing_user = User.objects.filter(username=email).first()
        if existing_user:
            linked_employee = Employee.objects.filter(user=existing_user).exists()
            linked_student = Students.objects.filter(user=existing_user).exists()
            if existing_user.is_staff or existing_user.is_superuser or linked_employee or linked_student:
                return Response({'error': 'This email is already registered!'}, status=400)
            existing_user.delete()
        if Students.objects.filter(email=email).exists():
            return Response({'error': 'Email already exists!'}, status=400)
        if Students.objects.filter(student_id=student_id_input).exists():
            return Response({'error': f"Student ID '{student_id_input}' already exists!"}, status=400)

        try:
            user = User.objects.create_user(
                username=email,
                password=mobile_no,
                email=email,
                first_name=first_name,
                last_name=last_name,
            )
            student = Students.objects.create(
                user=user,
                enrollment_counselor=employee if employee and employee.designation.lower() == 'counselor' else None,
                student_id=student_id_input,
                email=email,
                first_name=first_name,
                last_name=last_name,
                mobile_no=mobile_no,
                date_of_birth=date_of_birth,
                city=city,
                state=state,
                qualification=qualification,
                course=course_name,
                gender=gender,
                branch=branch,
                student_mode=student_mode,
                photo=photo if photo else None,
            )
            _sync_student_course_enrollments(student, course_ids, request.user, fee_overrides=course_fee_overrides)
            if public_registration:
                public_registration.enrolled_student = student
                public_registration.save(update_fields=['enrolled_student', 'updated_at'])
                from .models import PublicPushToken, StudentPushToken
                for device in PublicPushToken.objects.filter(public_user=public_registration):
                    StudentPushToken.objects.update_or_create(
                        token=device.token, defaults={'user': user, 'platform': device.platform},
                    )
                PublicPushToken.objects.filter(public_user=public_registration).delete()
                queue_student_push(
                    [user.id], 'You are now an IIE student!',
                    f'Welcome to IIE, {first_name}. Your enrollment is complete. Explore your courses and learning dashboard.',
                    '/dashboard',
                )

            # -- Send welcome email with login credentials (async) -------------
            email_status = 'not_sent'
            email_error = ''
            try:
                branch_display = {
                    '100ft': '100 Feet Road',
                    'hopes': 'Hopes',
                    'kuniyamuthur': 'Kuniyamuthur',
                }.get(branch.lower(), branch.capitalize())
                portal_url = get_portal_url(request)

                send_email_async(
                    subject='Welcome to IIE Pulse - Your Login Credentials',
                    message=f"""Dear {first_name},

Welcome to IIE Pulse! Your student account has been created successfully.

----------------------------------------
YOUR LOGIN CREDENTIALS
----------------------------------------

  Portal URL  :  {portal_url}
  Username    :  {email}
  Password    :  {mobile_no}
  Student ID  :  {student_id_input}
  Course      :  {course_name}
  Branch      :  {branch_display}

----------------------------------------

Please log in using the above credentials.
For security, we recommend changing your password after your first login.

If you have any trouble accessing your account, please contact your counselor or administrator.

Best regards,
IIE Pulse Team
Indra Institute of Education
{portal_url}
""",
                    recipient_list=[email],
                )
                email_status = 'queued'
                logger.info("Welcome email queued for student %s", email)
            except Exception as mail_err:
                email_error = str(mail_err)
                logger.warning("Welcome email queueing failed for student %s: %s", email, mail_err)
            # ---------------------------------------------------------

            return Response({
                'message': f"Student '{first_name}' added successfully!",
                'student_id': student_id_input,
                'student': StudentSerializer(student).data,
                'next_student_id': generate_student_id(branch),
                'email_status': email_status,
                'email_error': email_error,
            }, status=201)

        except Exception as e:
            transaction.set_rollback(True)
            return Response({'error': str(e)}, status=400)


class StudentDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Students.objects.all()
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def partial_update(self, request, *args, **kwargs):
        student = self.get_object()
        new_email = request.data.get('email', '').strip().lower()
        course_ids = _student_course_ids_from_request(request.data)
        try:
            course_fee_overrides = _student_course_fee_overrides_from_request(request.data)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)

        # If email changed, update the Django User too
        if new_email and new_email != student.email:
            if User.objects.filter(username=new_email).exclude(pk=student.user.pk).exists():
                return Response({'error': 'This email is already registered!'}, status=400)
            student.user.username = new_email
            student.user.email = new_email
            student.user.save()

        if course_ids:
            try:
                _sync_student_course_enrollments(student, course_ids, request.user, fee_overrides=course_fee_overrides)
            except ValueError as exc:
                return Response({'error': str(exc)}, status=400)
            except Courses.DoesNotExist:
                return Response({'error': 'Selected course not found.'}, status=404)

        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        student = self.get_object()
        user = student.user
        student.delete()
        if user:
            user.delete()
        return Response({'message': 'Student deleted.'}, status=204)

class StudentProfileView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        try:
            student = Students.objects.get(user=request.user)
            return Response(StudentSerializer(student, context={'request': request}).data)
        except Students.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)

    def put(self, request):
        try:
            student = Students.objects.get(user=request.user)
        except Students.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)

        photo = request.FILES.get('photo')
        if not photo:
            return Response({'error': 'Only the profile photo can be updated.'}, status=400)

        serializer = StudentSerializer(student, data={'photo': photo}, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


from .models import FeePayment, FeeTransaction

# -- When student is assigned to batch, create fee record ---------------------
# -- When student is assigned to batch, create fee record ---------------------
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def assign_staff_to_student(request, student_id):
    try:
        student = Students.objects.get(student_id=student_id)
        previous_batch_ids = set(StudentBatchEnrollment.objects.filter(
            student=student, is_active=True,
        ).values_list('batch_id', flat=True))
        if student.assigned_batch_id:
            previous_batch_ids.add(student.assigned_batch_id)
        staff_id = request.data.get('staff_id')
        staff_ids = _request_id_list(request.data, 'staff_ids', 'staff')
        if staff_id and not staff_ids:
            staff_ids = _request_id_list(request.data, 'staff_id')
        batch_ids = _request_id_list(request.data, 'batch_ids', 'batches')
        single_batch_id = request.data.get('batch_id')
        if single_batch_id and not batch_ids:
            batch_ids = _request_id_list(request.data, 'batch_id')
        course_id = request.data.get('course_id') or request.data.get('course_enrollment_course_id')
        selected_course = None
        if course_id:
            try:
                selected_course = Courses.objects.get(id=course_id)
            except Courses.DoesNotExist:
                return Response({'error': 'Selected course not found'}, status=404)
        staff_batch_map = request.data.get('staff_batch_map') or {}
        if not isinstance(staff_batch_map, dict):
            staff_batch_map = {}
        trainer_timings = _trainer_timings_from_request(request.data)

        if staff_ids:
            staff_members = list(Employee.objects.filter(id__in=staff_ids))
            if len(staff_members) != len(staff_ids):
                return Response({'error': 'One or more selected staff members were not found'}, status=404)
            student.assigned_staff = staff_members[0]

        assigned_batches = []
        if batch_ids:
            batches = list(Batches.objects.filter(id__in=batch_ids).select_related('course_name', 'faculty'))
            found_ids = {batch.id for batch in batches}
            if len(found_ids) != len(batch_ids):
                return Response({'error': 'One or more selected batches were not found'}, status=404)

            for idx, batch_id in enumerate(batch_ids):
                batch = next(item for item in batches if item.id == batch_id)
                if staff_ids:
                    try:
                        mapped_staff_ids = [
                            int(mapped_staff_id)
                            for mapped_staff_id, mapped_batch_id in staff_batch_map.items()
                            if str(mapped_batch_id) == str(batch.id) and str(mapped_staff_id).isdigit()
                        ]
                        _add_batch_trainers(batch, mapped_staff_ids or staff_ids, trainer_timings)
                    except Employee.DoesNotExist:
                        return Response({'error': 'Selected trainer not found!'}, status=404)
                enrollment_course = selected_course or batch.course_name
                if not enrollment_course:
                    return Response({'error': 'Selected batch does not have a course assigned.'}, status=400)
                course_enrollment = _active_student_course_enrollment(student, enrollment_course)
                if not course_enrollment.is_active:
                    course_enrollment.is_active = True
                    course_enrollment.save(update_fields=['is_active', 'updated_at'])
                assigned_batches.append(batch)
                if idx == 0 and not student.assigned_batch_id:
                    student.assigned_batch = batch
                    if not staff_ids:
                        student.assigned_staff = batch.faculty

                StudentBatchEnrollment.objects.update_or_create(
                    student=student,
                    batch=batch,
                    defaults={'assigned_by': request.user, 'is_active': True, 'course_enrollment': course_enrollment},
                )

                sessions = CourseSession.objects.filter(batch=batch).order_by("session_number")

                # If this is a new batch and sessions are not created yet, extract from logsheet
                if not sessions.exists():
                    print(f"?? No sessions found for batch {batch.id}. Trying to extract from logsheet...")

                    extracted_sessions = extract_sessions_from_logsheet(batch, debug=True)

                    for item in extracted_sessions:
                        CourseSession.objects.update_or_create(
                            batch=batch,
                            session_number=item["session_number"],
                            defaults={
                                "title": item.get("title", ""),
                                "topics": item.get("topics", ""),
                                "session_enabled": True,
                            }
                        )

                    sessions = CourseSession.objects.filter(batch=batch).order_by("session_number")
                    print(f"? Sessions available for batch {batch.id}: {sessions.count()}")

                _ensure_student_session_rows(batch, sessions)

                # -- Create fee record -----------------------------------------
                course_fee = course_enrollment.actual_fee
                if course_fee is None:
                    course_fee = course_enrollment.course_fee
                if course_fee is None:
                    course_fee = batch.course_name.fee if batch.course_name and batch.course_name.fee else 0
                if course_fee:
                    registration = course_enrollment.registration_amount if course_enrollment.payment_plan != 'legacy' else Decimal('0')
                    fee_payment, created = FeePayment.objects.get_or_create(
                        student=student,
                        batch=batch,
                        defaults={
                            'total_fee': course_fee,
                            'amount_paid': registration,
                            'balance': Decimal(str(course_fee)) - registration,
                            'is_fully_paid': False,
                            'registration_amount': registration,
                            'payment_plan': course_enrollment.payment_plan,
                            'installment_1_amount': course_enrollment.installment_1_amount,
                            'installment_1_due_date': course_enrollment.installment_1_due_date,
                            'installment_2_amount': course_enrollment.installment_2_amount,
                            'installment_2_due_date': course_enrollment.installment_2_due_date,
                            'installment_3_amount': course_enrollment.installment_3_amount,
                            'installment_3_due_date': course_enrollment.installment_3_due_date,
                            'installment_4_due_date': course_enrollment.installment_4_due_date,
                        }
                    )
                    if created and registration > 0:
                        FeeTransaction.objects.create(fee_payment=fee_payment, amount=registration,
                            payment_mode='cash', notes='Registration payment at enrollment', collected_by=request.user)
                    if not created and fee_payment.amount_paid == 0 and fee_payment.total_fee != course_fee:
                        fee_payment.total_fee = course_fee
                        fee_payment.save(update_fields=['total_fee', 'balance', 'is_fully_paid', 'updated_at'])
                # -------------------------------------------------------------

        student.save()
        # Direct staff assignment can also change a student's current trainer.
        # Keep pending leave requests with that current trainer rather than
        # letting a former trainer continue to see them through old records.
        if student.assigned_staff_id:
            StudentLeaveApplication.objects.filter(
                student=student,
                status='pending',
            ).exclude(assigned_staff=student.assigned_staff).update(
                assigned_staff=student.assigned_staff,
            )
        recipients = []
        if student.assigned_staff and student.assigned_staff.user:
            recipients.append(student.assigned_staff.user)
        for batch in assigned_batches or ([student.assigned_batch] if student.assigned_batch else []):
            recipients.extend(_trainer_user_recipients_for_batch(batch))
        for recipient in set(recipients):
            _queue_user_notification(
                recipient,
                request.user,
                'assignment',
                'New Student Assigned',
                f"New Student Assigned: {student.first_name} {student.last_name or ''} has been assigned to batch {', '.join(batch.batch_number for batch in assigned_batches) if assigned_batches else (student.assigned_batch.batch_number if student.assigned_batch else 'N/A')}.",
                True,
            )
        if student.user_id:
            for batch in assigned_batches:
                if batch.id not in previous_batch_ids:
                    queue_student_push(
                        [student.user_id], 'Batch assigned',
                        f'You have been assigned to {batch.batch_code or batch.batch_number}. Open your dashboard for details.',
                        '/home',
                    )
        return Response({'message': 'Assigned successfully.', 'student': StudentSerializer(student).data})

    except (Students.DoesNotExist, Employee.DoesNotExist, Batches.DoesNotExist):
        return Response({'error': 'Not found'}, status=404)

@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def remove_staff_from_student(request, student_id):
    try:
        student = Students.objects.get(student_id=student_id)
        student.assigned_staff = None
        student.assigned_batch = None
        student.save()
        StudentBatchEnrollment.objects.filter(student=student).update(is_active=False)
        return Response({'message': 'Assignment removed.'})
    except Students.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


def _session_status_priority(status):
    order = {'not_started': 0, 'pending': 1, 'doubt': 2, 'completed': 3}
    return order.get(status or 'not_started', 0)


def _merge_session_state(current, *, staff_completed=False, staff_completed_at=None, completed=False,
                         completed_date=None, student_status=None, student_confirmed_at=None):
    current['staff_completed'] = current.get('staff_completed') or bool(staff_completed)
    current['completed'] = current.get('completed') or bool(completed) or student_status == 'completed'
    current['staff_completed_at'] = current.get('staff_completed_at') or staff_completed_at
    current['completed_date'] = current.get('completed_date') or completed_date
    current['student_confirmed_at'] = current.get('student_confirmed_at') or student_confirmed_at
    if student_status and _session_status_priority(student_status) > _session_status_priority(current.get('student_status')):
        current['student_status'] = student_status
    if current['completed']:
        current['student_status'] = 'completed'
    elif current['staff_completed'] and current.get('student_status') == 'not_started':
        current['student_status'] = 'pending'
    return current


def _student_session_state_by_number(student, batch=None):
    state_by_number = {}

    def state_for(session):
        return state_by_number.setdefault(session.session_number, {
            'staff_completed': False,
            'staff_completed_at': None,
            'completed': False,
            'completed_date': None,
            'student_status': 'not_started',
            'student_confirmed_at': None,
        })

    progress_qs = Student_Session_Progress.objects.filter(student=student).select_related('session')
    status_qs = StudentSessionStatus.objects.filter(student=student).select_related('session')
    session_qs = CourseSession.objects.all()
    if batch:
        progress_qs = progress_qs.filter(session__batch=batch)
        status_qs = status_qs.filter(session__batch=batch)
        session_qs = session_qs.filter(batch=batch)
    else:
        session_qs = CourseSession.objects.filter(
            id__in=progress_qs.values_list('session_id', flat=True)
        ) | CourseSession.objects.filter(
            id__in=status_qs.values_list('session_id', flat=True)
        )

    for progress in progress_qs:
        state = state_for(progress.session)
        _merge_session_state(
            state,
            staff_completed=progress.staff_completed,
            staff_completed_at=progress.staff_completed_at,
            completed=progress.completed,
            completed_date=progress.completed_date,
            student_status=progress.student_status,
            student_confirmed_at=progress.student_confirmed_at,
        )

    for status_obj in status_qs:
        state = state_for(status_obj.session)
        _merge_session_state(
            state,
            staff_completed=status_obj.staff_completed,
            staff_completed_at=status_obj.staff_completed_at,
            completed=status_obj.student_status == 'completed',
            student_status=status_obj.student_status,
            student_confirmed_at=status_obj.student_confirmed_at,
        )

    for session in session_qs:
        if session.staff_completed:
            state = state_for(session)
            _merge_session_state(
                state,
                staff_completed=True,
                staff_completed_at=session.completed_date,
                student_status='pending',
            )

    return state_by_number


def _batch_session_state_by_number(batch):
    state_by_number = {}
    if not batch:
        return state_by_number

    for session in CourseSession.objects.filter(batch=batch).select_related('completed_by'):
        state = state_by_number.setdefault(session.session_number, {
            'staff_completed': False,
            'staff_completed_at': None,
            'completed': False,
            'completed_date': None,
            'student_status': 'not_started',
            'student_confirmed_at': None,
        })
        if session.staff_completed:
            _merge_session_state(
                state,
                staff_completed=True,
                staff_completed_at=session.completed_date,
                student_status='pending',
            )

    return state_by_number


def _merge_state_maps(base_state, override_state):
    merged = {key: value.copy() for key, value in (base_state or {}).items()}
    for key, value in (override_state or {}).items():
        current = merged.setdefault(key, {
            'staff_completed': False,
            'staff_completed_at': None,
            'completed': False,
            'completed_date': None,
            'student_status': 'not_started',
            'student_confirmed_at': None,
        })
        _merge_session_state(
            current,
            staff_completed=value.get('staff_completed'),
            staff_completed_at=value.get('staff_completed_at'),
            completed=value.get('completed'),
            completed_date=value.get('completed_date'),
            student_status=value.get('student_status'),
            student_confirmed_at=value.get('student_confirmed_at'),
        )
    return merged


def _session_state_lookup_keys(session):
    keys = [f"number:{session.session_number}"]
    title = re.sub(r'\s+', ' ', (session.title or '').strip()).lower()
    topics = re.sub(r'\s+', ' ', (session.topics or '').strip()).lower()
    if title:
        keys.append(f"title:{title}")
    if topics:
        keys.append(f"topics:{topics[:180]}")
    if title and topics:
        keys.append(f"title_topics:{title}|{topics[:180]}")
    return keys


def _student_session_state_lookup(student, batch=None, base_state=None):
    lookup = {}
    base_state = base_state or _student_session_state_by_number(student, batch)
    sessions = CourseSession.objects.filter(batch=batch) if batch else CourseSession.objects.all()
    for session in sessions:
        state = base_state.get(session.session_number)
        if not state:
            continue
        for key in _session_state_lookup_keys(session):
            lookup[key] = state
    return lookup


def _apply_student_session_state_to_batch(
        student,
        target_batch,
        state_by_number,
        preserve_existing_completion=True,
        preserve_existing_after=None,
):
    sync_missing_sessions_from_logsheet(target_batch)
    target_sessions = CourseSession.objects.filter(batch=target_batch)

    for target_session in target_sessions.order_by('session_number'):
        state = state_by_number.get(target_session.session_number, {})
        if not state:
            for key in _session_state_lookup_keys(target_session):
                state = state_by_number.get(key, {})
                if state:
                    break
        progress, _ = Student_Session_Progress.objects.get_or_create(
            student=student,
            session=target_session,
        )
        status_obj, _ = StudentSessionStatus.objects.get_or_create(
            student=student,
            session=target_session,
        )

        def should_keep_existing_done(done, done_at):
            if not done or not preserve_existing_completion:
                return False
            if not preserve_existing_after:
                return True
            if not done_at:
                return True
            return done_at > preserve_existing_after

        existing_staff_done = (
            should_keep_existing_done(progress.staff_completed, progress.staff_completed_at) or
            should_keep_existing_done(status_obj.staff_completed, status_obj.staff_completed_at)
        )
        existing_completed = (
            should_keep_existing_done(progress.completed, progress.completed_date) or
            should_keep_existing_done(progress.student_status == 'completed', progress.student_confirmed_at) or
            should_keep_existing_done(status_obj.student_status == 'completed', status_obj.student_confirmed_at)
        )
        staff_done = bool(
            state.get('staff_completed') or
            existing_staff_done
        )
        completed = bool(
            state.get('completed') or
            existing_completed
        )
        staff_completed_at = (
            state.get('staff_completed_at') or
            (progress.staff_completed_at if should_keep_existing_done(progress.staff_completed, progress.staff_completed_at) else None) or
            (status_obj.staff_completed_at if should_keep_existing_done(status_obj.staff_completed, status_obj.staff_completed_at) else None)
        )
        student_confirmed_at = (
            state.get('student_confirmed_at') or
            (progress.student_confirmed_at if should_keep_existing_done(progress.student_status == 'completed', progress.student_confirmed_at) else None) or
            (status_obj.student_confirmed_at if should_keep_existing_done(status_obj.student_status == 'completed', status_obj.student_confirmed_at) else None)
        )
        completed_date = (
            state.get('completed_date') or
            (progress.completed_date if should_keep_existing_done(progress.completed, progress.completed_date) else None)
        )

        existing_student_status = None
        if should_keep_existing_done(progress.student_status == 'completed', progress.student_confirmed_at):
            existing_student_status = progress.student_status
        elif should_keep_existing_done(status_obj.student_status == 'completed', status_obj.student_confirmed_at):
            existing_student_status = status_obj.student_status
        elif not preserve_existing_after:
            existing_student_status = progress.student_status or status_obj.student_status

        student_status = state.get('student_status') or existing_student_status
        if completed:
            student_status = 'completed'
        elif staff_done and student_status == 'not_started':
            student_status = 'pending'
        elif not student_status:
            student_status = 'not_started'

        progress.staff_completed = staff_done
        progress.staff_completed_at = staff_completed_at if staff_done else None
        progress.completed = completed
        progress.completed_date = completed_date
        progress.student_status = student_status
        progress.student_confirmed_at = student_confirmed_at
        progress.save()

        status_obj.staff_completed = staff_done
        status_obj.staff_completed_at = progress.staff_completed_at
        status_obj.student_status = 'completed' if completed else ('pending' if staff_done else 'pending')
        status_obj.student_confirmed_at = student_confirmed_at
        status_obj.save()


# -- ATTENDANCE ----------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def AttendanceListView(request):
    """Get attendance records - supports ?student=me for students"""
    user = request.user
    student_id = request.GET.get('student')
    batch_id = request.GET.get('batch')
    course_id = request.GET.get('course_id') or request.GET.get('course')
    date = request.GET.get('date')
    
    # Start with base queryset
    qs = StudentAttendance.objects.select_related('student', 'batch', 'staff', 'session').all().order_by('-date', '-created_at')
    
    # Handle 'me' parameter for student
    if student_id == 'me':
        try:
            student = Students.objects.get(user=user)
            qs = qs.filter(student=student)
        except Students.DoesNotExist:
            return Response([])
    elif student_id:
        qs = qs.filter(student__id=student_id)
    
    # Apply other filters. Course history takes priority over a single batch so
    # reassigned students can see one continuous course attendance timeline.
    if course_id:
        qs = qs.filter(batch__course_name_id=course_id)
    elif batch_id:
        qs = qs.filter(batch__id=batch_id)
    if date:
        qs = qs.filter(date=date)
    
    # If user is a student (not admin/staff), only show their records
    # If user is a student (not admin/staff), only show their records
    if not (user.is_superuser or user.is_staff):
        try:
            student = Students.objects.get(user=user)
            qs = qs.filter(student=student)
        except Students.DoesNotExist:
        # Employee/counselor — allow access, don't restrict
            pass
    
    serializer = AttendanceSerializer(qs, many=True)
    return Response({'results': serializer.data})


LONG_ABSENT_DAYS = 4


def _full_name(first_name='', last_name=''):
    return ' '.join(part for part in [first_name, last_name] if part).strip()


def _employee_name(employee):
    if not employee:
        return 'Unassigned Mentor'
    return _full_name(employee.first_name, employee.last_name) or employee.user.username


def _student_name(student):
    return _full_name(student.first_name, student.last_name) or student.student_id


def _branch_match_values(branch):
    value = (branch or '').strip()
    if not value:
        return []
    compact = re.sub(r'\s+', '', value).lower()
    known = {
        '100ft': ['100ft', '100ft Road', '100ft road', '100 feet', '100 feet road'],
        'hopes': ['hopes', 'Hopes', 'Hopes College', 'hopes college'],
        'kuniyamuthur': ['kuniyamuthur', 'Kuniyamuthur'],
    }
    for key, values in known.items():
        compact_values = {re.sub(r'\s+', '', item).lower() for item in values}
        if compact == re.sub(r'\s+', '', key).lower() or compact in compact_values:
            return values
    return [value]


def _has_four_day_absent_streak(student, attendance_date):
    records = list(
        StudentAttendance.objects.filter(student=student, date__lte=attendance_date)
        .only('date', 'status')
        .order_by('-date')[:LONG_ABSENT_DAYS]
    )
    if len(records) < LONG_ABSENT_DAYS:
        return False
    for index, record in enumerate(records):
        if record.date != attendance_date - timedelta(days=index):
            return False
        if str(record.status).lower() != 'absent':
            return False
    return True


def _queue_user_notification(to_user, from_user, notification_type, title, message, requires_action=False, dedupe_today=True):
    if not to_user:
        return 0
    existing = SessionNotification.objects.filter(
        to_user=to_user,
        notification_type=notification_type,
        message=message,
    )
    if title:
        existing = existing.filter(title=title)
    if dedupe_today:
        existing = existing.filter(created_at__date=timezone.localdate())
    if existing.exists():
        return 0
    SessionNotification.objects.create(
        from_user=from_user,
        to_user=to_user,
        user=to_user,
        notification_type=notification_type,
        title=title,
        message=message,
        requires_action=requires_action,
    )
    return 1


def _queue_batch_notification(to_user, from_user, notification_type, title, message):
    return _queue_user_notification(
        to_user,
        from_user,
        notification_type,
        title,
        message,
        False,
        False,
    )


def _mentor_name(staff):
    if not staff:
        return 'Unknown'
    return _employee_name(staff)


def _branch_counselors_for_batch(batch):
    branch_values = _branch_match_values(getattr(batch, 'branch', ''))
    counselor_qs = Employee.objects.filter(designation__iexact='counselor').select_related('user')
    if branch_values:
        counselor_qs = counselor_qs.filter(branch__in=branch_values)
    return counselor_qs.distinct()


def _batch_duration_exceeded_message(batch, staff):
    batch_name = batch.batch_code or batch.batch_number or str(batch)
    mentor_name = _mentor_name(staff)
    start_display = batch.start_date.strftime("%d/%m/%Y") if batch.start_date else '-'
    end_display = batch.end_date.strftime("%d/%m/%Y") if batch.end_date else '-'
    return (
        f'Batch "{batch_name}", handled by Mentor "{mentor_name}", was scheduled from '
        f'{start_display} to {end_display}. '
        'The batch duration has ended, but the batch is still in progress.'
    )


def _send_batch_duration_notifications(batch, staff, from_user, attendance_date):
    if not batch or not staff or not attendance_date:
        return 0

    end_date = getattr(batch, 'end_date', None)
    if not end_date:
        try:
            end_date = calculate_batch_end_date(batch.course_name, batch.start_date)
            batch.end_date = end_date
            batch.save(update_fields=['end_date'])
        except Exception:
            return 0

    batch_name = batch.batch_code or batch.batch_number or str(batch)
    mentor_name = _mentor_name(staff)
    date_key = attendance_date.strftime('%Y-%m-%d')
    sent_count = 0

    # Send one reminder as soon as attendance is marked in the final ten days.
    # The end-date key avoids repeat alerts every day during that period.
    if end_date - timedelta(days=10) <= attendance_date <= end_date:
        message = (
            f'Batch "{batch_name}" is ending soon on {end_date.strftime("%d/%m/%Y")}. '
            'Please complete the remaining sessions before the batch end date.'
        )
        sent_count += _queue_batch_notification(
            staff.user,
            from_user,
            'batch_ending_soon',
            f'Batch Ending Soon - {batch_name} - {end_date.strftime("%Y-%m-%d")}',
            message,
        )

    if attendance_date > end_date:
        duration_message = _batch_duration_exceeded_message(batch, staff)
        sent_count += _queue_batch_notification(
            staff.user,
            from_user,
            'batch_duration_exceeded',
            f'Batch Duration Exceeded - {batch_name} - {date_key}',
            duration_message,
        )

        for admin_user in User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).distinct():
            sent_count += _queue_batch_notification(
                admin_user,
                from_user,
                'batch_duration_exceeded',
                f'Batch Duration Exceeded - {batch_name} - {date_key}',
                duration_message,
            )

        for counselor in _branch_counselors_for_batch(batch):
            sent_count += _queue_batch_notification(
                counselor.user,
                from_user,
                'batch_duration_exceeded',
                f'Batch Duration Exceeded - {batch_name} - {date_key}',
                duration_message,
            )

    return sent_count


def _queue_leave_alert(to_user, from_user, message):
    return _queue_user_notification(to_user, from_user, 'leave_alert', 'Leave Alert', message, True, False)


def _send_long_absence_notifications(student, batch, staff, from_user, attendance_date):
    if not _has_four_day_absent_streak(student, attendance_date):
        return 0

    student_display = _student_name(student)
    mentor = student.assigned_staff or getattr(student.assigned_batch, 'faculty', None) or getattr(batch, 'faculty', None) or staff
    mentor_display = _employee_name(mentor)
    start_date = attendance_date - timedelta(days=LONG_ABSENT_DAYS - 1)
    date_range = f"from {start_date.strftime('%d %b %Y')} to {attendance_date.strftime('%d %b %Y')}"
    sent_count = 0

    admin_message = (
        f"Leave Alert: Student {student_display}, under Mentor {mentor_display}, has been on continuous leave for "
        f"{LONG_ABSENT_DAYS} consecutive days ({date_range}). Please review the student's attendance."
    )
    counselor_message = (
        f"Leave Alert: Student {student_display}, under Mentor {mentor_display}, has been on continuous leave for "
        f"{LONG_ABSENT_DAYS} consecutive days ({date_range}). Please follow up with the student."
    )
    mentor_message = (
        f"Leave Alert: Your student {student_display} has been on continuous leave for {LONG_ABSENT_DAYS} "
        f"consecutive days ({date_range}). Please contact the student and update the status."
    )
    student_message = (
        f"Leave Alert: You have been on continuous leave for {LONG_ABSENT_DAYS} consecutive days. "
        f"Leave duration: {date_range}. Please contact your Mentor and update your leave status."
    )

    for admin_user in User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).distinct():
        sent_count += _queue_leave_alert(admin_user, from_user, admin_message)

    branch_values = _branch_match_values(student.branch or getattr(batch, 'branch', ''))
    counselor_qs = Employee.objects.filter(designation__iexact='counselor')
    if branch_values:
        counselor_qs = counselor_qs.filter(branch__in=branch_values)
    for counselor in counselor_qs.select_related('user').distinct():
        sent_count += _queue_leave_alert(counselor.user, from_user, counselor_message)

    if mentor:
        sent_count += _queue_leave_alert(mentor.user, from_user, mentor_message)
    if student.user:
        sent_count += _queue_leave_alert(student.user, from_user, student_message)

    return sent_count


def _sync_long_absence_notifications():
    student_ids = StudentAttendance.objects.filter(status__iexact='Absent').values_list('student_id', flat=True).distinct()
    created = 0
    for student_id in student_ids:
        latest_absent = (
            StudentAttendance.objects.filter(student_id=student_id, status__iexact='Absent')
            .select_related('student', 'batch', 'staff', 'staff__user')
            .order_by('-date')
            .first()
        )
        if not latest_absent:
            continue
        from_user = latest_absent.staff.user if latest_absent.staff_id else User.objects.filter(is_superuser=True).first()
        if not from_user:
            continue
        created += _send_long_absence_notifications(
            latest_absent.student,
            latest_absent.batch,
            latest_absent.staff,
            from_user,
            latest_absent.date,
        )
    return created


def _student_from_leave_alert_message(message):
    match = re.search(r'Leave Alert: Student\s+(.+?),\s+under Mentor', message or '')
    if not match:
        return None
    alert_name = re.sub(r'\s+', ' ', match.group(1)).strip().lower()
    for student in Students.objects.select_related('assigned_staff', 'assigned_batch', 'assigned_batch__faculty'):
        student_name = re.sub(r'\s+', ' ', _student_name(student)).strip().lower()
        if student_name == alert_name:
            return student
    return None


def _batch_from_duration_notification(notification):
    title_match = re.search(
        r'Batch (?:Ending Soon|Duration Exceeded) - (.+?) - \d{4}-\d{2}-\d{2}$',
        notification.title or '',
    )
    batch_number = title_match.group(1).strip() if title_match else ''
    if not batch_number:
        message_match = re.search(r'Batch\s+"([^"]+)"', notification.message or '')
        batch_number = message_match.group(1).strip() if message_match else ''
    if not batch_number:
        return None
    return Batches.objects.select_related('faculty').filter(batch_number=batch_number).first()


def _notification_action_url(notification, request_user):
    if notification.notification_type == 'batch_duration_exceeded':
        return ''

    if notification.notification_type in ('batch_ending_soon', 'batch_duration_exceeded'):
        batch = _batch_from_duration_notification(notification)
        mentor = getattr(batch, 'faculty', None) if batch else None
        batch_student = (
            active_students_for_batch(batch).order_by('first_name', 'last_name', 'id').first()
            if batch else None
        )
        employee = Employee.objects.filter(user=request_user).first()
        if employee and (employee.designation or '').lower() in ('trainer', 'mentor'):
            return '/employee/batches'
        if employee and (employee.designation or '').lower() == 'counselor':
            if batch:
                params = {
                    'staff_id': mentor.id if mentor else '',
                    'batch_id': batch.id,
                    'student_id': batch_student.id if batch_student else '',
                    'tab': 'attendance',
                }
                query = '&'.join(
                    f"{key}={requests.utils.quote(str(value))}"
                    for key, value in params.items()
                    if value
                )
                return f"/counselor/students?{query}" if query else '/counselor/students'
            return '/counselor/students'
        if is_admin_user(request_user):
            if batch:
                params = {
                    'branch': batch.branch,
                    'staff_id': mentor.id if mentor else '',
                    'batch_id': batch.id,
                    'student_id': batch_student.id if batch_student else '',
                    'tab': 'attendance',
                }
                query = '&'.join(
                    f"{key}={requests.utils.quote(str(value))}"
                    for key, value in params.items()
                    if value
                )
                return f"/admin/attendance?{query}" if query else '/admin/attendance'
            return '/admin/attendance'
        return ''

    if notification.notification_type == 'leave_alert':
        student = _student_from_leave_alert_message(notification.message)
        if not student:
            return ''
        mentor = student.assigned_staff or getattr(student.assigned_batch, 'faculty', None)
        batch = student.assigned_batch
        employee = Employee.objects.filter(user=request_user).first()
        if is_admin_user(request_user):
            params = {
                'branch': student.branch or getattr(batch, 'branch', ''),
                'staff_id': mentor.id if mentor else '',
                'batch_id': batch.id if batch else '',
                'student_id': student.id,
                'tab': 'attendance',
            }
            query = '&'.join(
                f"{key}={requests.utils.quote(str(value))}"
                for key, value in params.items()
                if value
            )
            return f"/admin/attendance?{query}" if query else '/admin/attendance'
        if employee and (employee.designation or '').lower() == 'counselor':
            params = {
                'staff_id': mentor.id if mentor else '',
                'batch_id': batch.id if batch else '',
                'student_id': student.id,
                'tab': 'attendance',
            }
            query = '&'.join(
                f"{key}={requests.utils.quote(str(value))}"
                for key, value in params.items()
                if value
            )
            return f"/counselor/students?{query}" if query else '/counselor/students'
        return '/employee/attendance-history'
    return ''


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_attendance(request):
    batch_id = request.data.get('batch_id')
    trainer_id = request.data.get('trainer_id') or request.data.get('staff_id')
    session_id = request.data.get('session_id')
    date = request.data.get('date')
    attendance_data = request.data.get('attendance', [])
    attendance_date = parse_date(str(date or ''))
    today = timezone.localdate()
    allowed_dates = {today, today - timedelta(days=1)}

    if not attendance_date:
        return Response({'error': 'Valid attendance date is required.'}, status=400)
    if attendance_date not in allowed_dates:
        return Response({'error': 'Attendance can be marked only for today or yesterday.'}, status=400)

    try:
        batch = Batches.objects.get(id=batch_id)
    except Batches.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)

    try:
        staff = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Staff not found'}, status=404)

    selected_staff = staff
    if trainer_id and str(trainer_id) != str(staff.id):
        return Response({'error': 'You can mark attendance only for your own trainer section.'}, status=403)

    if not _is_batch_trainer(batch, selected_staff):
        return Response({'error': 'You are not assigned to this batch.'}, status=403)
    if not _has_active_batch_control(batch, selected_staff):
        return Response({'error': 'This batch was reassigned. Previous trainers can view history but cannot mark new attendance.'}, status=403)

    # Attendance is recorded once per trainer, batch, and day. Do not silently
    # overwrite the first mark or create session-based duplicates on the same day.
    if StudentAttendance.objects.filter(
        batch=batch,
        staff=selected_staff,
        date=attendance_date,
    ).exists():
        return Response({'error': 'You have already marked your attendance for this day.'}, status=status.HTTP_400_BAD_REQUEST)

    selected_session = None
    if session_id:
        try:
            selected_session = CourseSession.objects.get(id=session_id, batch=batch)
        except CourseSession.DoesNotExist:
            return Response({'error': 'Selected session not found for this batch.'}, status=404)

    created = []
    attendance_push = []
    leave_alerts = 0
    batch_duration_alerts = 0
    for item in attendance_data:
        try:
            student = Students.objects.get(id=item['student_id'])
            status_value = item.get('status', 'Present')
            att = StudentAttendance.objects.create(
                student=student,
                batch=batch,
                staff=selected_staff,
                date=attendance_date,
                session=selected_session,
                status=status_value,
                remarks=item.get('remarks', ''),
            )
            created.append(AttendanceSerializer(att).data)
            if student.user_id:
                attendance_push.append((student.user_id, status_value))
            if str(status_value).lower() == 'absent':
                leave_alerts += _send_long_absence_notifications(student, batch, selected_staff, request.user, attendance_date)
        except Students.DoesNotExist:
            pass
    if created:
        for user_id, marked_status in attendance_push:
            queue_student_push(
                [user_id], 'Attendance marked',
                f'Your attendance for {attendance_date.strftime("%d %b %Y")} was marked {marked_status}.',
                '/studentdesk',
            )
        try:
            batch_duration_alerts = _send_batch_duration_notifications(
                batch, selected_staff, request.user, attendance_date
            )
        except Exception:
            # Attendance has already been stored. Notification delivery must
            # never turn a successful attendance save into a client error.
            logger.exception('Attendance saved but batch duration notification failed.')
    return Response({
        'message': f'{len(created)} records saved.',
        'records': created,
        'leave_alerts': leave_alerts,
        'batch_duration_alerts': batch_duration_alerts,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def batch_attendance_records(request, batch_id):
    try:
        batch = Batches.objects.get(id=batch_id)
    except Batches.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)

    students = active_students_for_batch(batch)
    reassigned_student_ids = ReassignedStudentRecord.objects.filter(
        target_batch=batch,
        student__isnull=False,
    ).values_list('student_id', flat=True)
    records = StudentAttendance.objects.filter(
        Q(batch=batch) |
        Q(student__in=students) |
        Q(student_id__in=reassigned_student_ids)
    ).select_related('student', 'batch', 'staff', 'session').distinct().order_by('-date', '-created_at')
    return Response(AttendanceSerializer(records, many=True).data)


# -- STUDY MATERIALS -----------------------------------------------------------

def _get_employee_for_request(request):
    try:
        return Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return None


def _assign_material_to_batch(material, batch_id, assigned_by):
    if not batch_id:
        raise ValueError('Target batch is required.')

    try:
        batch = Batches.objects.get(id=batch_id)
    except (Batches.DoesNotExist, ValueError, TypeError):
        raise Batches.DoesNotExist

    assignment, created = StudyMaterialAssignment.objects.get_or_create(
        material=material,
        batch=batch,
        defaults={'assigned_by': assigned_by},
    )
    return assignment, created


class StudyMaterialListView(generics.ListAPIView):
    queryset = StudyMaterial.objects.all().select_related('batch', 'uploaded_by').prefetch_related('assignments__batch').order_by('-uploaded_at')
    serializer_class = StudyMaterialSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        try:
            emp = Employee.objects.get(user=user)
            if not (user.is_superuser or user.is_staff):
                active_batch_ids = Batches.objects.filter(
                    Q(faculty=emp) | Q(trainer_assignments__trainer=emp)
                ).values_list('id', flat=True)
                history_batch_ids = _reassignment_history_batches_for_trainer(emp).values_list('id', flat=True)
                visible_batch_ids = set(list(active_batch_ids) + list(history_batch_ids))
                return qs.filter(
                    Q(uploaded_by=emp) |
                    Q(batch_id__in=visible_batch_ids) |
                    Q(assignments__batch_id__in=visible_batch_ids)
                ).distinct()
            return qs
        except Employee.DoesNotExist:
            try:
                student = Students.objects.get(user=user)
                active_batch_ids = [batch.id for batch in _student_current_content_batches(student)]
                if active_batch_ids:
                    # A student can have more than one active course.  Keep
                    # visibility batch-scoped, but include every active batch
                    # rather than only the legacy primary assignment.
                    return qs.filter(
                        Q(batch_id__in=active_batch_ids) |
                        Q(assignments__batch_id__in=active_batch_ids)
                    ).distinct()
                return qs.none()
            except Students.DoesNotExist:
                return qs


class StudyMaterialCreateView(generics.CreateAPIView):
    serializer_class = StudyMaterialSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def create(self, request, *args, **kwargs):
        batch_id = request.data.get('batch')
        if not batch_id:
            return Response({'batch': ['Batch is required.']}, status=status.HTTP_400_BAD_REQUEST)
        try:
            batch = Batches.objects.get(id=batch_id)
        except (Batches.DoesNotExist, ValueError, TypeError):
            return Response({'batch': ['Selected batch is invalid.']}, status=status.HTTP_400_BAD_REQUEST)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        emp = Employee.objects.get(user=self.request.user)
        if not (_is_batch_trainer(batch, emp) or _is_previous_trainer_for_batch(batch, emp)):
            return Response({'error': 'You are not allowed to upload materials for this batch.'}, status=status.HTTP_403_FORBIDDEN)
        material = serializer.save(uploaded_by=emp, is_library=False)
        try:
            _assign_material_to_batch(material, material.batch_id, emp)
        except Batches.DoesNotExist:
            pass
        _push_batch_students(
            batch, 'New study material',
            f'{material.title} is available in your Study Materials.', '/materials',
        )
        headers = self.get_success_headers(serializer.data)
        return Response(
            StudyMaterialSerializer(material, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
            headers=headers
        )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def material_library_list(request):
    emp = _get_employee_for_request(request)
    if not emp:
        return Response({'error': 'Only employees can access the material library.'}, status=status.HTTP_403_FORBIDDEN)

    qs = StudyMaterial.objects.filter(
        is_library=True,
        uploaded_by=emp,
    ).select_related('uploaded_by').prefetch_related('assignments__batch').order_by('-uploaded_at')

    search = request.query_params.get('search')
    branch = request.query_params.get('branch')
    batch = request.query_params.get('batch')
    month = (request.query_params.get('month') or '').strip()

    if search:
        qs = qs.filter(
            Q(title__icontains=search) |
            Q(description__icontains=search) |
            Q(file__icontains=search) |
            Q(assignments__batch__batch_number__icontains=search) |
            Q(assignments__batch__batch_code__icontains=search) |
            Q(assignments__batch__branch__icontains=search) |
            Q(assignments__batch__course_name__course_name__icontains=search)
        )
    if branch:
        qs = qs.filter(assignments__batch__branch=branch)
    if batch:
        qs = qs.filter(assignments__batch_id=batch)

    # A library material can be relevant to a selected month either because it
    # was uploaded then or because it was assigned to a batch then.
    month_start = None
    month_end = None
    if month:
        try:
            month_start = datetime.strptime(month, '%Y-%m').date().replace(day=1)
            if month_start.month == 12:
                month_end = month_start.replace(year=month_start.year + 1, month=1)
            else:
                month_end = month_start.replace(month=month_start.month + 1)
            start_dt = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
            end_dt = timezone.make_aware(datetime.combine(month_end, datetime.min.time()))
            qs = qs.filter(
                Q(uploaded_at__gte=start_dt, uploaded_at__lt=end_dt) |
                Q(assignments__assigned_at__gte=start_dt, assignments__assigned_at__lt=end_dt)
            )
        except ValueError:
            return Response({'error': 'Month must use YYYY-MM format.'}, status=status.HTTP_400_BAD_REQUEST)

    all_materials = StudyMaterial.objects.filter(is_library=True, uploaded_by=emp)
    all_assignments = StudyMaterialAssignment.objects.filter(
        material__is_library=True,
        assigned_by=emp,
    )
    if month_start and month_end:
        monthly_uploads = all_materials.filter(uploaded_at__gte=start_dt, uploaded_at__lt=end_dt).count()
        monthly_assignments = all_assignments.filter(assigned_at__gte=start_dt, assigned_at__lt=end_dt).count()
    else:
        monthly_uploads = all_materials.count()
        monthly_assignments = all_assignments.count()

    return Response({
        'results': StudyMaterialSerializer(qs.distinct(), many=True, context={'request': request}).data,
        'summary': {
            'selected_month': month or None,
            'month_upload_count': monthly_uploads,
            'month_assignment_count': monthly_assignments,
            'overall_upload_count': all_materials.count(),
            'overall_assignment_count': all_assignments.count(),
        },
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def material_library_upload(request):
    emp = _get_employee_for_request(request)
    if not emp:
        return Response({'error': 'Only employees can upload library materials.'}, status=status.HTTP_403_FORBIDDEN)
    if not request.data.get('file'):
        return Response({'file': ['File is required.']}, status=status.HTTP_400_BAD_REQUEST)

    serializer = StudyMaterialSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    material = serializer.save(uploaded_by=emp, is_library=True, batch=None)
    return Response(StudyMaterialSerializer(material, context={'request': request}).data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def material_library_assign(request):
    emp = _get_employee_for_request(request)
    if not emp:
        return Response({'error': 'Only employees can assign library materials.'}, status=status.HTTP_403_FORBIDDEN)

    material_id = request.data.get('material') or request.data.get('material_id')
    batch_ids = []
    if hasattr(request.data, 'getlist'):
        batch_ids.extend(request.data.getlist('batches'))
        batch_ids.extend(request.data.getlist('batch_ids'))
    raw_batch_ids = request.data.get('batches') or request.data.get('batch_ids')
    if isinstance(raw_batch_ids, list):
        batch_ids.extend(raw_batch_ids)
    elif raw_batch_ids:
        batch_ids.extend(str(raw_batch_ids).split(','))
    single_batch_id = request.data.get('batch') or request.data.get('batch_id')
    if single_batch_id:
        batch_ids.append(single_batch_id)
    batch_ids = [str(batch_id).strip() for batch_id in batch_ids if str(batch_id).strip()]

    remove_batch_ids = []
    if hasattr(request.data, 'getlist'):
        remove_batch_ids.extend(request.data.getlist('remove_batch_ids'))
    raw_remove_batch_ids = request.data.get('remove_batch_ids')
    if isinstance(raw_remove_batch_ids, list):
        remove_batch_ids.extend(raw_remove_batch_ids)
    elif raw_remove_batch_ids:
        remove_batch_ids.extend(str(raw_remove_batch_ids).split(','))
    remove_batch_ids = [str(batch_id).strip() for batch_id in remove_batch_ids if str(batch_id).strip()]
    replace_assignments = str(request.data.get('replace_assignments', '')).lower() in {'1', 'true', 'yes', 'on'}

    if not material_id:
        return Response({'material': ['Library material is required.']}, status=status.HTTP_400_BAD_REQUEST)

    try:
        material = StudyMaterial.objects.get(id=material_id, is_library=True, uploaded_by=emp)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Library material not found.'}, status=status.HTTP_404_NOT_FOUND)

    if not batch_ids and not remove_batch_ids and not replace_assignments:
        return Response({'batch': ['Choose at least one batch to add or remove.']}, status=status.HTTP_400_BAD_REQUEST)

    batches = []
    invalid_batches = []
    unauthorized_batches = []
    batches_by_id = {}
    for batch_id in dict.fromkeys(batch_ids + remove_batch_ids):
        try:
            batch = Batches.objects.get(id=batch_id)
        except (Batches.DoesNotExist, ValueError, TypeError):
            invalid_batches.append(batch_id)
            continue
        if not (_is_batch_trainer(batch, emp) or _is_previous_trainer_for_batch(batch, emp)):
            unauthorized_batches.append(batch.batch_number)
            continue
        batches_by_id[batch.id] = batch

    if invalid_batches:
        return Response({'error': 'One or more selected batches are invalid.'}, status=status.HTTP_400_BAD_REQUEST)
    if unauthorized_batches:
        return Response({'error': f"You are not allowed to assign materials for: {', '.join(unauthorized_batches)}"}, status=status.HTTP_403_FORBIDDEN)

    batches = [batches_by_id[int(batch_id)] for batch_id in dict.fromkeys(batch_ids) if int(batch_id) in batches_by_id]
    remove_ids = [int(batch_id) for batch_id in dict.fromkeys(remove_batch_ids) if int(batch_id) in batches_by_id]

    created_count = 0
    assignment_ids = []
    newly_assigned_batch_ids = set()
    with transaction.atomic():
        if replace_assignments:
            selected_batch_ids = [batch.id for batch in batches]
            material.assignments.exclude(batch_id__in=selected_batch_ids).delete()
            # Library uploads use assignments, but clear the legacy primary-batch
            # field too when a previously selected batch is unchecked.
            if material.batch_id and material.batch_id not in selected_batch_ids:
                material.batch = None
                material.save(update_fields=['batch'])
        elif remove_ids:
            material.assignments.filter(batch_id__in=remove_ids).delete()
            if material.batch_id in remove_ids:
                material.batch = None
                material.save(update_fields=['batch'])
        for batch in batches:
            try:
                assignment, created = _assign_material_to_batch(material, batch.id, emp)
                created_count += 1 if created else 0
                if created:
                    newly_assigned_batch_ids.add(batch.id)
                assignment_ids.append(assignment.id)
            except ValueError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    for batch in batches:
        if batch.id in newly_assigned_batch_ids:
            _push_batch_students(
                batch, 'New study material',
                f'{material.title} is available in your Study Materials.', '/materials',
            )

    return Response({
        'message': f'Material assigned to {len(batches)} batch(es).',
        'created': created_count > 0,
        'created_count': created_count,
        'assignment_ids': assignment_ids,
        'material': StudyMaterialSerializer(material, context={'request': request}).data,
    })


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def material_library_delete(request, pk):
    emp = _get_employee_for_request(request)
    if not emp:
        return Response({'error': 'Only employees can delete library materials.'}, status=status.HTTP_403_FORBIDDEN)

    try:
        material = StudyMaterial.objects.get(id=pk, is_library=True, uploaded_by=emp)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Library material not found.'}, status=status.HTTP_404_NOT_FOUND)

    material.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['PATCH', 'PUT'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def update_material(request, pk):
    emp = _get_employee_for_request(request)
    if not emp and not (request.user.is_superuser or request.user.is_staff):
        return Response({'error': 'Only employees can edit materials.'}, status=status.HTTP_403_FORBIDDEN)

    try:
        material = StudyMaterial.objects.get(id=pk)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Material not found.'}, status=status.HTTP_404_NOT_FOUND)

    if emp and material.uploaded_by_id != emp.id and not (request.user.is_superuser or request.user.is_staff):
        return Response({'error': 'You can edit only your uploaded materials.'}, status=status.HTTP_403_FORBIDDEN)

    serializer = StudyMaterialSerializer(material, data=request.data, partial=True, context={'request': request})
    serializer.is_valid(raise_exception=True)
    material = serializer.save()

    batch_id = request.data.get('batch') or request.data.get('batch_id')
    if batch_id:
        try:
            _assign_material_to_batch(material, batch_id, emp or material.uploaded_by)
            if not material.is_library:
                material.assignments.exclude(batch_id=batch_id).delete()
        except Batches.DoesNotExist:
            return Response({'error': 'Selected batch is invalid.'}, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    return Response(StudyMaterialSerializer(material, context={'request': request}).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def download_material(request, pk):
    try:
        material = StudyMaterial.objects.prefetch_related('assignments__batch').get(id=pk)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Material not found.'}, status=404)

    student = Students.objects.filter(user=request.user).first()
    if student and not _student_can_access_material(student, material):
        return Response(
            {'error': 'You are not allowed to download this material.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    # Use the same legacy-media recovery path as internal preview.  Earlier
    # uploads can remain in the previous media store after a deployment.
    file_path, file_error = _material_file_path_or_response(material)
    if file_error:
        return file_error

    filename = os.path.basename(material.file.name)
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    file_handle = open(file_path, 'rb')
    response = FileResponse(
        file_handle,
        as_attachment=True,
        filename=filename,
        content_type=content_type,
    )
    response['Content-Length'] = str(os.path.getsize(file_path))
    return response


MATERIAL_TEXT_EXTENSIONS = {
    '.txt', '.csv', '.md', '.json', '.html', '.htm', '.css', '.js',
    '.ts', '.tsx', '.jsx', '.py', '.java', '.sql', '.xml', '.yaml', '.yml',
}
MATERIAL_IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'}
MATERIAL_DOCUMENT_EXTENSIONS = {'.doc', '.docx', '.ppt', '.pptx'}


def _material_preview_page(title, body):
    return f'''<!doctype html>
<html><head><meta name="viewport" content="width=device-width, initial-scale=1" />
<style>
body{{font-family:Arial,sans-serif;margin:0;padding:20px;background:#f8f7ff;color:#21183a;line-height:1.55}}
h1{{font-size:20px;margin:0 0 18px;color:#5523d2}}pre{{white-space:pre-wrap;word-break:break-word;background:#fff;padding:16px;border:1px solid #ddd6fe;border-radius:8px}}
table{{border-collapse:collapse;background:#fff;font-size:13px}}th,td{{border:1px solid #ddd6fe;padding:8px;text-align:left;vertical-align:top;white-space:nowrap}}tr:nth-child(even){{background:#faf8ff}}
.slide,.paragraph{{background:#fff;border:1px solid #ddd6fe;border-radius:8px;padding:14px;margin:0 0 12px}}
.pdf-page{{margin:0 auto 18px;max-width:1100px}}.pdf-page img{{display:block;width:100%;height:auto;background:#fff;box-shadow:0 8px 26px rgba(32,20,60,.14)}}
.page-label{{font-size:12px;font-weight:700;color:#6b6280;margin:0 0 6px}}body>p,body>ul,body>ol,body>table,body>h2,body>h3{{max-width:920px;margin-left:auto;margin-right:auto}}
body>p,body>ul,body>ol{{background:#fff;padding:10px 14px;margin-top:0;margin-bottom:8px}}img{{max-width:100%;height:auto}}
.sheet-section{{margin:0 0 22px}}.sheet-section h2{{position:sticky;left:0;margin:0;padding:10px 12px;background:#5523d2;color:#fff;font-size:15px;border-radius:7px 7px 0 0}}.sheet-scroll{{overflow-x:auto;border:1px solid #ddd6fe;border-top:0;border-radius:0 0 7px 7px}}.sheet-scroll table{{min-width:720px}}
</style></head><body><h1>{escape(title)}</h1>{body}</body></html>'''


def _office_xml_text(file_path, prefix, text_tag, block_class):
    blocks = []
    with zipfile.ZipFile(file_path) as archive:
        names = sorted(name for name in archive.namelist() if name.startswith(prefix) and name.endswith('.xml'))
        for name in names:
            try:
                root = ET.fromstring(archive.read(name))
            except ET.ParseError:
                continue
            texts = [node.text.strip() for node in root.iter() if node.tag.endswith(text_tag) and node.text and node.text.strip()]
            if texts:
                blocks.append(f'<div class="{block_class}">{escape(" ".join(texts))}</div>')
    return ''.join(blocks)


def _pdf_visual_preview(file_path):
    """Render PDF pages as images so Android WebView keeps the original layout."""
    import fitz

    document = fitz.open(file_path)
    pages = []
    rendered_bytes = 0
    # Mobile WebView receives this preview as HTML. A smaller first chunk
    # opens reliably on normal student connections while keeping the page
    # visual rather than turning the PDF into plain text.
    max_pages = 12
    max_rendered_bytes = 6 * 1024 * 1024
    try:
        for index, page in enumerate(document, start=1):
            if index > max_pages:
                pages.append(
                    f'<div class="paragraph">Preview limited to the first {max_pages} pages.</div>'
                )
                break
            # Keep the HTML payload comfortably below Android WebView's
            # practical data-URL limit. Large PDFs previously caused the
            # preview request to time out before the first page could open.
            pixmap = page.get_pixmap(matrix=fitz.Matrix(0.85, 0.85), alpha=False)
            image_bytes = pixmap.tobytes('jpeg', jpg_quality=65)
            if rendered_bytes + len(image_bytes) > max_rendered_bytes:
                pages.append(
                    '<div class="paragraph">Preview stopped here to keep this material fast to open.</div>'
                )
                break
            rendered_bytes += len(image_bytes)
            encoded = base64.b64encode(image_bytes).decode('ascii')
            pages.append(
                f'<section class="pdf-page"><div class="page-label">Page {index}</div>'
                f'<img src="data:image/jpeg;base64,{encoded}" alt="Page {index}" /></section>'
            )
    finally:
        document.close()
    return ''.join(pages)


def _docx_visual_preview(file_path):
    """Convert DOCX to compact, in-app HTML without external resources."""
    import mammoth

    with open(file_path, 'rb') as source:
        result = mammoth.convert_to_html(source)

    # Some DOCX files contain large inline assets. Keeping only structural
    # document HTML prevents an oversized response from timing out in Android.
    html = result.value or ''
    html = re.sub(r'<img[^>]*>', '', html, flags=re.IGNORECASE)
    return html


def _xlsx_visual_preview(source):
    """Render every workbook sheet into a compact, internal HTML preview."""
    from openpyxl import load_workbook

    workbook = load_workbook(source, read_only=True, data_only=True)
    sections = []
    try:
        for sheet in workbook.worksheets[:25]:
            rows = []
            for row in sheet.iter_rows(max_row=500, max_col=60, values_only=True):
                cells = ''.join(
                    f'<td>{escape(str(value)) if value is not None else ""}</td>'
                    for value in row
                )
                rows.append(f'<tr>{cells}</tr>')
            table = ''.join(rows) or '<tr><td>No data in this sheet.</td></tr>'
            sections.append(
                f'<section class="sheet-section"><h2>{escape(sheet.title)}</h2>'
                f'<div class="sheet-scroll"><table>{table}</table></div></section>'
            )
        if len(workbook.worksheets) > 25:
            sections.append('<div class="paragraph">Only the first 25 sheets are shown.</div>')
    finally:
        workbook.close()
    return ''.join(sections)


def _office_converter_path():
    """Return the configured LibreOffice executable when the host provides it."""
    configured_path = getattr(settings, 'OFFICE_CONVERTER_PATH', '').strip()
    if configured_path and os.path.isfile(configured_path):
        return configured_path

    # `soffice` is used on both Windows and Linux LibreOffice installations.
    return shutil.which('soffice') or shutil.which('libreoffice')


def _microsoft_excel_path():
    """Find Excel on Windows so local previews retain workbook dashboards."""
    if os.name != 'nt':
        return None

    configured_path = getattr(settings, 'EXCEL_CONVERTER_PATH', '').strip()
    candidates = [configured_path] if configured_path else []
    candidates.extend([
        r'C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE',
        r'C:\Program Files (x86)\Microsoft Office\root\Office16\EXCEL.EXE',
    ])
    return next((path for path in candidates if path and os.path.isfile(path)), None)


def _microsoft_office_document_pdf_preview(file_path, suffix):
    """Render Word and PowerPoint documents through their installed apps."""
    if os.name != 'nt':
        return None

    office_paths = {
        '.doc': r'C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE',
        '.docx': r'C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE',
        '.ppt': r'C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE',
        '.pptx': r'C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE',
    }
    if not os.path.isfile(office_paths.get(suffix, '')):
        return None

    if suffix in {'.doc', '.docx'}:
        script = r'''
$ErrorActionPreference = 'Stop'
$word = $null
$document = $null
try {
  $word = New-Object -ComObject Word.Application
  $word.Visible = $false
  $word.DisplayAlerts = 0
  $document = $word.Documents.Open($env:IIE_OFFICE_SOURCE, $false, $true)
  # 17 is Word's PDF export format.
  $document.ExportAsFixedFormat($env:IIE_OFFICE_PDF, 17)
}
finally {
  if ($document) { $document.Close($false) }
  if ($word) { $word.Quit() }
}
'''
    else:
        script = r'''
$ErrorActionPreference = 'Stop'
$powerpoint = $null
$presentation = $null
try {
  $powerpoint = New-Object -ComObject PowerPoint.Application
  $presentation = $powerpoint.Presentations.Open($env:IIE_OFFICE_SOURCE, $true, $false, $false)
  # 32 is PowerPoint's PDF export format.
  $presentation.SaveAs($env:IIE_OFFICE_PDF, 32)
}
finally {
  if ($presentation) { $presentation.Close() }
  if ($powerpoint) { $powerpoint.Quit() }
}
'''

    try:
        with tempfile.TemporaryDirectory(prefix='iie-pulse-office-') as output_dir:
            pdf_path = os.path.join(output_dir, 'office-preview.pdf')
            environment = {
                **os.environ,
                'IIE_OFFICE_SOURCE': file_path,
                'IIE_OFFICE_PDF': pdf_path,
            }
            result = subprocess.run(
                [
                    'powershell', '-NoProfile', '-NonInteractive',
                    '-ExecutionPolicy', 'Bypass', '-Command', script,
                ],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
                env=environment,
            )
            if result.returncode != 0 or not os.path.isfile(pdf_path):
                logger.warning(
                    'Office document preview failed for %s: %s',
                    file_path,
                    (result.stderr or result.stdout or 'no output').strip(),
                )
                return None
            return _pdf_visual_preview(pdf_path)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning('Office document preview failed for %s: %s', file_path, exc)
        return None


def _excel_visual_pdf_preview(file_path):
    """Use the installed Windows Excel renderer for an exact workbook visual."""
    if not _microsoft_excel_path():
        return None

    script = r'''
$ErrorActionPreference = 'Stop'
$excel = $null
$workbook = $null
try {
  $excel = New-Object -ComObject Excel.Application
  $excel.Visible = $false
  $excel.DisplayAlerts = $false
  $workbook = $excel.Workbooks.Open($env:IIE_WORKBOOK_SOURCE, 0, $true)
  # 0 is Excel's PDF fixed-format export. It preserves workbook charts,
  # drawings, merged cells, page setup, and calculated cell values.
  $workbook.ExportAsFixedFormat(0, $env:IIE_WORKBOOK_PDF)
}
finally {
  if ($workbook) { $workbook.Close($false) }
  if ($excel) { $excel.Quit() }
}
'''
    try:
        with tempfile.TemporaryDirectory(prefix='iie-pulse-excel-') as output_dir:
            pdf_path = os.path.join(output_dir, 'workbook-preview.pdf')
            environment = {
                **os.environ,
                'IIE_WORKBOOK_SOURCE': file_path,
                'IIE_WORKBOOK_PDF': pdf_path,
            }
            result = subprocess.run(
                [
                    'powershell', '-NoProfile', '-NonInteractive',
                    '-ExecutionPolicy', 'Bypass', '-Command', script,
                ],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
                env=environment,
            )
            if result.returncode != 0 or not os.path.isfile(pdf_path):
                logger.warning(
                    'Excel workbook preview failed for %s: %s',
                    file_path,
                    (result.stderr or result.stdout or 'no output').strip(),
                )
                return None
            return _pdf_visual_preview(pdf_path)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning('Excel workbook preview failed for %s: %s', file_path, exc)
        return None


def _xlsx_visual_pdf_preview(file_path):
    """Render a workbook through LibreOffice so charts and formatting remain intact.

    SheetJS/openpyxl can read workbook data but cannot render Excel charts,
    drawings, or every formatting rule. LibreOffice's Calc renderer exports the
    actual workbook layout to PDF, which our existing in-app PDF renderer then
    shows without exposing a download action.
    """
    converter = _office_converter_path()
    if not converter:
        return _excel_visual_pdf_preview(file_path)

    try:
        with tempfile.TemporaryDirectory(prefix='iie-pulse-xlsx-') as output_dir:
            result = subprocess.run(
                [
                    converter,
                    '--headless',
                    '--convert-to', 'pdf:calc_pdf_Export',
                    '--outdir', output_dir,
                    file_path,
                ],
                capture_output=True,
                text=True,
                timeout=75,
                check=False,
            )
            pdf_path = os.path.join(output_dir, f'{Path(file_path).stem}.pdf')
            if result.returncode != 0 or not os.path.isfile(pdf_path):
                logger.warning(
                    'LibreOffice workbook preview failed for %s: %s',
                    file_path,
                    (result.stderr or result.stdout or 'no output').strip(),
                )
                return _excel_visual_pdf_preview(file_path)
            return _pdf_visual_preview(pdf_path)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning('LibreOffice workbook preview failed for %s: %s', file_path, exc)
        return _excel_visual_pdf_preview(file_path)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def preview_material(request, pk):
    try:
        material = StudyMaterial.objects.prefetch_related('assignments__batch').get(id=pk)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Material not found.'}, status=404)

    access_error = _material_access_error(request, material)
    if access_error:
        return access_error

    file_path, file_error = _material_file_path_or_response(material)
    if file_error:
        return file_error

    filename = os.path.basename(material.file.name)
    suffix = Path(filename).suffix.lower()
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    workbook_preview_mode = ''

    try:
        if suffix in MATERIAL_IMAGE_EXTENSIONS:
            with open(file_path, 'rb') as handle:
                encoded = base64.b64encode(handle.read()).decode('ascii')
            body = (
                '<div class="paragraph" style="text-align:center">'
                f'<img src="data:{content_type};base64,{encoded}" '
                'style="max-width:100%;height:auto" alt="Material image" /></div>'
            )
        elif suffix == '.pdf':
            body = _pdf_visual_preview(file_path)
        elif suffix in MATERIAL_TEXT_EXTENSIONS:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as handle:
                content = handle.read(2 * 1024 * 1024)
            body = f'<pre class="code-preview">{escape(content)}</pre>'
        elif suffix in MATERIAL_DOCUMENT_EXTENSIONS:
            # Office's own renderer keeps legacy DOC/PPT and modern DOCX/PPTX
            # layouts, images, charts, and slides intact when available.
            body = _microsoft_office_document_pdf_preview(file_path, suffix)
            if not body and suffix == '.docx':
                body = _docx_visual_preview(file_path)
            elif not body and suffix == '.pptx':
                body = _office_xml_text(file_path, 'ppt/slides/slide', '}t', 'slide')
            elif not body:
                body = '<div class="paragraph">This Office file cannot be rendered on this server yet.</div>'
        elif suffix in {'.xlsx', '.xlsm'}:
            # Prefer a true Calc render so workbook dashboards, charts,
            # formulas, images, and sheet layout match the uploaded file.
            body = _xlsx_visual_pdf_preview(file_path)
            workbook_preview_mode = 'visual' if body else 'grid'
            body = body or _xlsx_visual_preview(file_path)
        else:
            body = '<div class="paragraph">This file format cannot be rendered inside the app. Please upload PDF, ZIP, DOCX, PPTX, XLSX, image, or text format.</div>'
    except (OSError, ValueError, zipfile.BadZipFile, KeyError, PyPDF2.errors.PdfReadError, ImportError) as exc:
        logger.warning('Material preview failed for %s: %s', material.id, exc)
        body = '<div class="paragraph">This file could not be read. It may be corrupted or unsupported.</div>'

    if not body:
        body = '<div class="paragraph">No readable content was found in this file.</div>'
    response = HttpResponse(_material_preview_page(material.title or filename, body), content_type='text/html; charset=utf-8')
    if workbook_preview_mode:
        response['X-Workbook-Preview'] = workbook_preview_mode
    return response


READABLE_ZIP_EXTENSIONS = {
    '.pdf', '.png', '.jpg', '.jpeg', '.webp', '.gif',
    '.txt', '.csv', '.md', '.json', '.html', '.css', '.js',
    '.ts', '.tsx', '.jsx', '.py', '.java', '.sql', '.xml', '.yaml', '.yml',
    '.xlsx', '.xlsm', '.doc', '.docx', '.ppt', '.pptx',
}
SKIPPED_ZIP_PARTS = {
    '__macosx', '.git', 'node_modules', 'android', 'ios', 'build', 'dist', '.expo',
}
MAX_ZIP_VIEW_FILES = 250
MAX_ZIP_VIEW_FILE_SIZE = 25 * 1024 * 1024


def _material_file_path_or_response(material):
    if not material.file:
        return None, Response(
            {'error': 'File missing on server. Re-upload required or persistent storage required.'},
            status=404,
        )

    try:
        file_path = material.file.path
    except (NotImplementedError, ValueError):
        return None, Response(
            {'error': 'File missing on server. Re-upload required or persistent storage required.'},
            status=404,
        )

    if not os.path.exists(file_path):
        file_path = _cache_legacy_material_file(material, file_path)

    if not file_path or not os.path.exists(file_path):
        return None, Response(
            {'error': 'File missing on server. Re-upload required or persistent storage required.'},
            status=404,
        )

    return file_path, None


def _cache_legacy_material_file(material, target_path):
    """Restore a missing local media file from the read-only production media store."""
    relative_name = str(getattr(material, 'file', '') or '').replace('\\', '/').lstrip('/')
    if not relative_name or '..' in Path(relative_name).parts:
        return None

    media_root = Path(settings.MEDIA_ROOT).resolve()
    target = Path(target_path).resolve()
    if media_root != target and media_root not in target.parents:
        return None

    legacy_base = os.getenv(
        'LEGACY_MATERIAL_MEDIA_URL',
        'https://iiepulse.indrainstitute.com/media/',
    ).rstrip('/')
    source_url = requests.utils.requote_uri(f'{legacy_base}/{relative_name}')
    temporary_target = target.with_suffix(f'{target.suffix}.part')
    max_bytes = 150 * 1024 * 1024
    written = 0

    try:
        response = requests.get(source_url, stream=True, timeout=(8, 45))
        response.raise_for_status()
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(temporary_target, 'wb') as handle:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                if not chunk:
                    continue
                written += len(chunk)
                if written > max_bytes:
                    raise ValueError('Legacy material exceeds the preview size limit.')
                handle.write(chunk)
        temporary_target.replace(target)
        logger.info('Restored missing material %s from legacy media storage.', material.id)
        return str(target)
    except (requests.RequestException, OSError, ValueError) as exc:
        logger.warning('Could not restore missing material %s: %s', material.id, exc)
        try:
            temporary_target.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def _material_access_error(request, material):
    student = Students.objects.filter(user=request.user).first()
    if not student:
        return None
    if not _student_can_access_material(student, material):
        return Response(
            {'error': 'You are not allowed to view this material.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _zip_entry_is_readable(info):
    name = (info.filename or '').replace('\\', '/')
    if not name or name.endswith('/'):
        return False
    parts = {part.lower() for part in name.split('/') if part}
    if parts.intersection(SKIPPED_ZIP_PARTS):
        return False
    if info.file_size <= 0 or info.file_size > MAX_ZIP_VIEW_FILE_SIZE:
        return False
    return Path(name).suffix.lower() in READABLE_ZIP_EXTENSIONS


def _zip_entry_payload(info):
    name = (info.filename or '').replace('\\', '/')
    suffix = Path(name).suffix.lower()
    if suffix == '.pdf':
        file_type = 'pdf'
    elif suffix in {'.png', '.jpg', '.jpeg', '.webp', '.gif'}:
        file_type = 'image'
    elif suffix in {'.xlsx', '.xlsm'}:
        file_type = 'sheet'
    elif suffix in MATERIAL_DOCUMENT_EXTENSIONS:
        file_type = 'document'
    elif suffix in MATERIAL_TEXT_EXTENSIONS:
        file_type = 'text'
    else:
        file_type = 'other'
    return {
        'name': os.path.basename(name),
        'path': name,
        'file_type': file_type,
        'size': info.file_size,
    }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def material_zip_entries(request, pk):
    try:
        material = StudyMaterial.objects.prefetch_related('assignments__batch').get(id=pk)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Material not found.'}, status=404)

    access_error = _material_access_error(request, material)
    if access_error:
        return access_error

    file_path, file_error = _material_file_path_or_response(material)
    if file_error:
        return file_error

    if not zipfile.is_zipfile(file_path):
        return Response({'error': 'This material is not a valid ZIP file.'}, status=status.HTTP_400_BAD_REQUEST)

    entries = []
    try:
        with zipfile.ZipFile(file_path) as archive:
            for info in archive.infolist():
                if not _zip_entry_is_readable(info):
                    continue
                entries.append(_zip_entry_payload(info))
                if len(entries) >= MAX_ZIP_VIEW_FILES:
                    break
    except zipfile.BadZipFile:
        return Response({'error': 'This ZIP file could not be opened.'}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        'material': {
            'id': material.id,
            'title': material.title,
            'file_name': os.path.basename(material.file.name),
        },
        'entries': entries,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def material_zip_entry_file(request, pk):
    entry_path = request.query_params.get('path', '')
    if not entry_path:
        return Response({'error': 'ZIP file path is required.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        material = StudyMaterial.objects.prefetch_related('assignments__batch').get(id=pk)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Material not found.'}, status=404)

    access_error = _material_access_error(request, material)
    if access_error:
        return access_error

    file_path, file_error = _material_file_path_or_response(material)
    if file_error:
        return file_error

    if not zipfile.is_zipfile(file_path):
        return Response({'error': 'This material is not a valid ZIP file.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        with zipfile.ZipFile(file_path) as archive:
            info = archive.getinfo(entry_path)
            if not _zip_entry_is_readable(info):
                return Response({'error': 'This file cannot be viewed inside the app.'}, status=status.HTTP_400_BAD_REQUEST)
            content = archive.read(info)
    except KeyError:
        return Response({'error': 'ZIP file entry not found.'}, status=status.HTTP_404_NOT_FOUND)
    except zipfile.BadZipFile:
        return Response({'error': 'This ZIP file could not be opened.'}, status=status.HTTP_400_BAD_REQUEST)

    filename = os.path.basename(entry_path)
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    suffix = Path(filename).suffix.lower()
    if request.query_params.get('raw') == '1':
        if suffix in MATERIAL_TEXT_EXTENSIONS:
            content_type = 'text/plain; charset=utf-8'
        response = HttpResponse(content, content_type=content_type)
        response['Content-Disposition'] = f'inline; filename="{filename}"'
        response['Content-Length'] = str(len(content))
        return response
    if suffix == '.pdf':
        try:
            reader = PyPDF2.PdfReader(io.BytesIO(content))
            pages = []
            for index, page in enumerate(reader.pages[:300], start=1):
                text = (page.extract_text() or '').strip()
                pages.append(
                    f'<div class="paragraph"><strong>Page {index}</strong><br />'
                    f'{escape(text) if text else "No readable text found on this page."}</div>'
                )
            return HttpResponse(
                _material_preview_page(filename, ''.join(pages)),
                content_type='text/html; charset=utf-8',
            )
        except (OSError, ValueError, PyPDF2.errors.PdfReadError):
            return Response({'error': 'This PDF could not be read.'}, status=status.HTTP_400_BAD_REQUEST)
    if suffix in MATERIAL_IMAGE_EXTENSIONS:
        encoded = base64.b64encode(content).decode('ascii')
        body = (
            '<div class="paragraph" style="text-align:center">'
            f'<img src="data:{content_type};base64,{encoded}" '
            'style="max-width:100%;height:auto" alt="Material image" /></div>'
        )
        return HttpResponse(_material_preview_page(filename, body), content_type='text/html; charset=utf-8')
    if suffix in MATERIAL_TEXT_EXTENSIONS:
        text = content.decode('utf-8', errors='replace')
        return HttpResponse(
            _material_preview_page(filename, f'<pre class="code-preview">{escape(text)}</pre>'),
            content_type='text/html; charset=utf-8',
        )
    if suffix in {'.xlsx', '.xlsm'}:
        try:
            body = _xlsx_visual_preview(io.BytesIO(content))
            return HttpResponse(_material_preview_page(filename, body), content_type='text/html; charset=utf-8')
        except (ValueError, KeyError, zipfile.BadZipFile, ImportError):
            return Response({'error': 'This spreadsheet could not be read.'}, status=status.HTTP_400_BAD_REQUEST)
    if suffix in MATERIAL_DOCUMENT_EXTENSIONS:
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary_file:
                temporary_file.write(content)
                temporary_path = temporary_file.name
            body = _microsoft_office_document_pdf_preview(temporary_path, suffix)
            if not body and suffix == '.docx':
                body = _docx_visual_preview(temporary_path)
            elif not body and suffix == '.pptx':
                body = _office_xml_text(temporary_path, 'ppt/slides/slide', '}t', 'slide')
            if not body:
                return Response({'error': 'This Office file could not be rendered on this server.'}, status=status.HTTP_400_BAD_REQUEST)
            return HttpResponse(_material_preview_page(filename, body), content_type='text/html; charset=utf-8')
        finally:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
    response = HttpResponse(content, content_type=content_type)
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    response['Content-Length'] = str(len(content))
    return response


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_material(request, pk):
    emp = _get_employee_for_request(request)
    try:
        material = StudyMaterial.objects.get(id=pk)
    except StudyMaterial.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)
    if not (request.user.is_superuser or request.user.is_staff) and (not emp or material.uploaded_by_id != emp.id):
        return Response({'error': 'You can delete only your uploaded materials.'}, status=status.HTTP_403_FORBIDDEN)
    material.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# -- TESTS ---------------------------------------------------------------------

class TestListCreateView(generics.ListCreateAPIView):
    serializer_class = TestSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        user = self.request.user
        
        # Superuser/Admin can see all tests
        if user.is_superuser or user.is_staff:
            qs = QuizTest.objects.all().order_by('-created_at')
        else:
            # Staff/Trainer/Mentor - Only see tests they created.
            try:
                emp = Employee.objects.get(user=user)
                qs = QuizTest.objects.filter(created_by=emp).order_by('-created_at')
            except Employee.DoesNotExist:
                return QuizTest.objects.none()

        month = (self.request.query_params.get('month') or '').strip()
        if month:
            try:
                month_start = datetime.strptime(month, '%Y-%m').date().replace(day=1)
                month_end = (
                    month_start.replace(year=month_start.year + 1, month=1)
                    if month_start.month == 12
                    else month_start.replace(month=month_start.month + 1)
                )
                start_dt = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
                end_dt = timezone.make_aware(datetime.combine(month_end, datetime.min.time()))
                qs = qs.filter(
                    Q(created_at__gte=start_dt, created_at__lt=end_dt) |
                    Q(assignedtest__assigned_date__gte=start_dt, assignedtest__assigned_date__lt=end_dt)
                ).distinct()
            except ValueError:
                return QuizTest.objects.none()
        return qs.prefetch_related('assignedtest_set__batch')

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        emp = Employee.objects.filter(user=request.user).first()
        all_tests = QuizTest.objects.filter(created_by=emp) if emp else queryset
        all_assignments = AssignedTest.objects.filter(test__created_by=emp) if emp else AssignedTest.objects.all()
        month = (request.query_params.get('month') or '').strip()
        summary_tests = all_tests
        summary_assignments = all_assignments
        if month:
            try:
                month_start = datetime.strptime(month, '%Y-%m').date().replace(day=1)
                month_end = (
                    month_start.replace(year=month_start.year + 1, month=1)
                    if month_start.month == 12
                    else month_start.replace(month=month_start.month + 1)
                )
                start_dt = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
                end_dt = timezone.make_aware(datetime.combine(month_end, datetime.min.time()))
                summary_tests = all_tests.filter(created_at__gte=start_dt, created_at__lt=end_dt)
                summary_assignments = all_assignments.filter(assigned_date__gte=start_dt, assigned_date__lt=end_dt)
            except ValueError:
                return Response({'error': 'Month must use YYYY-MM format.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            'results': self.get_serializer(queryset, many=True).data,
            'summary': {
                'selected_month': month or None,
                'month_upload_count': summary_tests.count(),
                'month_assignment_count': summary_assignments.count(),
                'overall_upload_count': all_tests.count(),
                'overall_assignment_count': all_assignments.count(),
            },
        })
    
    def perform_create(self, serializer):
        try:
            emp = Employee.objects.get(user=self.request.user)
        except Employee.DoesNotExist:
            raise PermissionDenied("Employee profile not found for this account.")
        serializer.save(created_by=emp)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        test = serializer.instance

        batch_ids = _request_id_list(request.data, 'batch_ids', 'batches', 'batch')
        if batch_ids:
            batches = Batches.objects.filter(id__in=batch_ids)
            for batch in batches:
                AssignedTest.objects.get_or_create(test=test, batch=batch)

        headers = self.get_success_headers(serializer.data)
        return Response(self.get_serializer(test).data, status=status.HTTP_201_CREATED, headers=headers)

class TestDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = QuizTest.objects.all()
    serializer_class = TestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        
        if user.is_superuser or user.is_staff:
            return QuizTest.objects.all()
        
        try:
            emp = Employee.objects.get(user=user)
            # Only allow access to tests created by this employee
            return QuizTest.objects.filter(created_by=emp)
        except Employee.DoesNotExist:
            return QuizTest.objects.none()

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def add_question(request, test_id):
    try:
        test = QuizTest.objects.get(id=test_id)
    except QuizTest.DoesNotExist:
        return Response({'error': 'Test not found'}, status=404)

    data = request.data.copy()
    data['test'] = test.id

    required_fields = ['question_text'] if test.test_type == 'technical' else ['question_text', 'option1', 'option2', 'correct_answer']
    missing_fields = [field for field in required_fields if not data.get(field)]
    if missing_fields:
        return Response(
            {'error': 'Missing required fields', 'missing_fields': missing_fields},
            status=400
        )
    if test.test_type == 'technical':
        data.setdefault('option1', '')
        data.setdefault('option2', '')
        data.setdefault('option3', '')
        data.setdefault('option4', '')
        data.setdefault('correct_answer', '')

    serializer = QuestionSerializer(data=data)
    if serializer.is_valid():
        serializer.save(test=test)
        return Response(serializer.data, status=201)
    return Response({'error': 'Validation failed', 'details': serializer.errors}, status=400)


class AssignedTestListView(generics.ListCreateAPIView):
    queryset = AssignedTest.objects.all()
    serializer_class = AssignedTestSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        batch_ids = _request_id_list(request.data, 'batch_ids', 'batches')
        test_id = request.data.get('test')
        if not test_id:
            return Response({'error': 'Select a test'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            test = QuizTest.objects.get(id=test_id)
        except QuizTest.DoesNotExist:
            return Response({'error': 'Selected test was not found'}, status=status.HTTP_404_NOT_FOUND)

        try:
            emp = Employee.objects.get(user=request.user)
        except Employee.DoesNotExist:
            emp = None
        if emp and test.created_by_id != emp.id:
            return Response({'error': 'You can manage only tests created by you.'}, status=status.HTTP_403_FORBIDDEN)

        batches = list(Batches.objects.filter(id__in=batch_ids))
        found_ids = {batch.id for batch in batches}
        if len(found_ids) != len(batch_ids):
            return Response({'error': 'One or more selected batches were not found'}, status=status.HTTP_404_NOT_FOUND)
        if emp:
            for batch in batches:
                if not _is_batch_trainer(batch, emp):
                    return Response({'error': 'You are not allowed to assign tests for one or more selected batches.'}, status=status.HTTP_403_FORBIDDEN)

        schedules = request.data.get('batch_schedules') or {}
        if isinstance(schedules, str):
            try:
                schedules = json.loads(schedules)
            except json.JSONDecodeError:
                return Response({'error': 'Invalid batch timing data.'}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(schedules, dict):
            return Response({'error': 'Invalid batch timing data.'}, status=status.HTTP_400_BAD_REQUEST)

        # Backward compatible fallback for callers that still send one window.
        default_date = str(request.data.get('test_date') or '').strip()
        default_start = (request.data.get('start_time') or '').strip()
        default_end = (request.data.get('end_time') or '').strip()
        existing_assignments = {
            assignment.batch_id: assignment
            for assignment in AssignedTest.objects.filter(test=test, batch__in=batches)
        }
        parsed_schedules = {}
        for batch in batches:
            schedule = schedules.get(str(batch.id)) or schedules.get(batch.id) or {}
            if not schedule and batch.id in existing_assignments:
                parsed_schedules[batch.id] = None
                continue
            if not schedule and not default_date:
                return Response({'error': f'Choose a date and duration for {batch.batch_code or batch.batch_number}.'}, status=400)
            raw_date = str(schedule.get('test_date') or default_date).strip()
            if 'duration_minutes' in schedule:
                try:
                    parsed_schedules[batch.id] = dict(test_date=datetime.strptime(raw_date, '%Y-%m-%d').date(), duration_minutes=_duration(schedule['duration_minutes']), start_time=None, end_time=None)
                except (TypeError, ValueError):
                    return Response({'error': 'Choose a date and duration of 1 to 2880 minutes for each batch.'}, status=400)
                existing = existing_assignments.get(batch.id)
                unchanged = existing and all(getattr(existing, key) == value for key, value in parsed_schedules[batch.id].items())
                if not unchanged and parsed_schedules[batch.id]['test_date'] < timezone.localdate():
                    return Response({'error': 'Choose today or a future test date. Past-dated tests have already expired.'}, status=400)
                continue
            raw_start = str(schedule.get('start_time') or default_start).strip()
            raw_end = str(schedule.get('end_time') or default_end).strip()
            test_date = parse_date(raw_date)
            if not test_date or not raw_start or not raw_end:
                return Response({'error': f'Set date, start time, and end time for {batch.batch_number}.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                start_time = datetime.strptime(raw_start, '%H:%M').time()
                end_time = datetime.strptime(raw_end, '%H:%M').time()
            except ValueError:
                return Response({'error': f'Use a valid time for {batch.batch_number}.'}, status=status.HTTP_400_BAD_REQUEST)
            if start_time >= end_time:
                return Response({'error': f'End time must be later than start time for {batch.batch_number}.'}, status=status.HTTP_400_BAD_REQUEST)
            parsed_schedules[batch.id] = {'test_date': test_date, 'start_time': start_time, 'end_time': end_time}

        replace_assignments = str(request.data.get('replace_assignments', '')).lower() in {'1', 'true', 'yes'}
        newly_scheduled_batches = []
        with transaction.atomic():
            if replace_assignments:
                # The checkbox list is the full intended assignment list. This
                # makes unticking one batch remove this test only from that batch.
                AssignedTest.objects.filter(test=test).exclude(batch_id__in=found_ids).delete()

            assigned = []
            for batch in batches:
                schedule = parsed_schedules[batch.id]
                existing = existing_assignments.get(batch.id)
                if schedule is None:
                    assigned.append(existing)
                    continue
                changed = not existing or any(getattr(existing, key) != value for key, value in schedule.items())
                if existing and any(getattr(existing, key) != value for key, value in schedule.items()):
                    schedule = {**schedule, 'assigned_date': timezone.now()}
                assigned_test, _ = AssignedTest.objects.update_or_create(
                    test=test,
                    batch=batch,
                    defaults=schedule,
                )
                assigned.append(assigned_test)
                if changed:
                    newly_scheduled_batches.append(batch)

        for batch in newly_scheduled_batches:
            _push_batch_students(
                batch, 'Technical test assigned',
                f'{test.title} is assigned to your batch. Check the date and complete it on time.',
                '/quizzes',
            )

        return Response(
            AssignedTestSerializer(assigned, many=True).data,
            status=status.HTTP_200_OK
        )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_tests(request):
    try:
        student = Students.objects.select_related('assigned_batch', 'assigned_staff').get(user=request.user)
        batches = _student_current_content_batches(student)
        if batches:
            assigned = AssignedTest.objects.filter(
                batch__in=batches,
            )
            return Response(AssignedTestSerializer(assigned, many=True).data)
    except Students.DoesNotExist:
        pass
    return Response([])


# -- LEAVE ---------------------------------------------------------------------

class StaffLeaveListView(generics.ListCreateAPIView):
    queryset = StaffLeaveRequest.objects.all().order_by('-applied_at')
    serializer_class = StaffLeaveRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not (user.is_superuser or user.is_staff):
            try:
                emp = Employee.objects.get(user=user)
                return qs.filter(staff=emp)
            except Employee.DoesNotExist:
                return qs.none()
        return qs

    def perform_create(self, serializer):
        emp = Employee.objects.get(user=self.request.user)
        serializer.save(staff=emp)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def process_staff_leave(request, pk):
    try:
        leave = StaffLeaveRequest.objects.get(id=pk)
        leave.status = request.data.get('status', leave.status)
        leave.save()
        return Response(StaffLeaveRequestSerializer(leave).data)
    except StaffLeaveRequest.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)



from datetime import datetime
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from .models import StudentLeaveApplication, Students
from .serializers import StudentLeaveApplicationSerializer

class StudentLeaveListView(generics.ListCreateAPIView):
    serializer_class = StudentLeaveApplicationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        try:
            student = Students.objects.get(user=user)
            return StudentLeaveApplication.objects.filter(student=student).order_by('-applied_at')
        except Students.DoesNotExist:
            return StudentLeaveApplication.objects.none()

    def get(self, request, *args, **kwargs):
        try:
            queryset = self.get_queryset()
            serializer = self.get_serializer(queryset, many=True)
            return Response({'results': serializer.data})
        except Exception as e:
            print(f"Error in get leaves: {e}")
            return Response({'results': []})

    def post(self, request, *args, **kwargs):
        try:
            print("=" * 50)
            print("POST request received to /student-leave/")
            print("Request data:", request.data)
            
            # Resolve the current trainer once; a reassigned student must
            # always create the leave request against this current assignment.
            student = Students.objects.select_related('assigned_staff__user').get(user=request.user)
            print(f"Student found: {student.first_name}")
            
            # Check assigned staff
            if not student.assigned_staff:
                print("No assigned staff found!")
                return Response({
                    'error': 'No staff assigned to you. Please contact administration.'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            print(f"Assigned staff: {student.assigned_staff.first_name}")
            
            # Get form data
            start_date = request.data.get('start_date')
            end_date = request.data.get('end_date')
            leave_type = request.data.get('leave_type')
            reason = request.data.get('reason')
            contact_info = request.data.get('contact_info', '')
            
            # Validate
            if not start_date:
                return Response({'error': 'Start date is required'}, status=status.HTTP_400_BAD_REQUEST)
            if not end_date:
                return Response({'error': 'End date is required'}, status=status.HTTP_400_BAD_REQUEST)
            if not reason:
                return Response({'error': 'Reason is required'}, status=status.HTTP_400_BAD_REQUEST)
            
            # Calculate days
            start = datetime.strptime(start_date, '%Y-%m-%d').date()
            end = datetime.strptime(end_date, '%Y-%m-%d').date()
            number_of_days = (end - start).days + 1
            
            print(f"Leave dates: {start_date} to {end_date} = {number_of_days} days")
            
            # Create leave application
            leave = StudentLeaveApplication.objects.create(
                student=student,
                assigned_staff=student.assigned_staff,
                start_date=start_date,
                end_date=end_date,
                number_of_days=number_of_days,
                leave_type=leave_type,
                reason=reason,
                contact_info=contact_info,
                status='pending'
            )
            
            print(f"Leave application created successfully! ID: {leave.id}")
            if student.assigned_staff.user:
                _queue_user_notification(
                    student.assigned_staff.user,
                    request.user,
                    'leave_application',
                    'Leave Application',
                    f"Leave Application: {student.first_name} {student.last_name or ''} requested {number_of_days} day(s) leave from {start_date} to {end_date}.",
                    True,
                )
            
            # Return response
            serializer = self.get_serializer(leave)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
            
        except Students.DoesNotExist:
            print("Student not found for this user")
            return Response({
                'error': 'Student profile not found'
            }, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            print(f"Unexpected error: {str(e)}")
            import traceback
            traceback.print_exc()
            return Response({
                'error': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
        

@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def process_student_leave(request, pk):
    try:
        leave = StudentLeaveApplication.objects.get(id=pk)
        employee = Employee.objects.filter(user=request.user).first()
        if not (is_admin_user(request.user) or (employee and leave.assigned_staff_id == employee.id)):
            return Response({'error': 'Access denied'}, status=403)
        new_status = request.data.get('status')
        if new_status not in ('approved', 'rejected'):
            return Response({'error': 'Invalid status'}, status=400)
        previous_status = leave.status
        leave.status = new_status
        leave.save()
        if previous_status != new_status and leave.student.user_id:
            queue_student_push(
                [leave.student.user_id], 'Leave request updated',
                f'Your leave request was {new_status}.', '/leavehistory',
            )
        return Response(StudentLeaveApplicationSerializer(leave).data)
    except StudentLeaveApplication.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


# -- SUPPORT -------------------------------------------------------------------

class StaffSupportListView(generics.ListCreateAPIView):
    queryset = SupportRequest.objects.all().order_by('-created_at')
    serializer_class = SupportRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not (user.is_superuser or user.is_staff):
            return qs.filter(staff=user)
        return qs

    def perform_create(self, serializer):
        serializer.save(staff=self.request.user)


class StudentSupportListView(generics.ListCreateAPIView):
    queryset = StudentSupportRequest.objects.all().order_by('-created_at')
    serializer_class = StudentSupportRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not (user.is_superuser or user.is_staff):
            return qs.filter(student=user)
        return qs

    def perform_create(self, serializer):
        support = serializer.save(student=self.request.user)
        student = Students.objects.filter(user=self.request.user).select_related('assigned_staff__user').first()
        if student and student.assigned_staff and student.assigned_staff.user:
            _queue_user_notification(
                student.assigned_staff.user,
                self.request.user,
                'support',
                'Student Support Request',
                f"Support: {student.first_name} {student.last_name or ''} submitted a support request.",
                True,
            )
        return support


class StaffStudentSupportListView(generics.ListAPIView):
    """Support raised by students currently assigned to the signed-in trainer."""
    serializer_class = StudentSupportRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        try:
            employee = Employee.objects.get(user=self.request.user)
        except Employee.DoesNotExist:
            return StudentSupportRequest.objects.none()

        # Support is owned by the student's current assigned trainer. Batch
        # history can include previous trainers after a reassignment, so it
        # must not decide who can see a student's support request.
        student_user_ids = Students.objects.filter(
            assigned_staff=employee,
        ).exclude(user__isnull=True).values_list('user_id', flat=True)
        return StudentSupportRequest.objects.filter(student_id__in=student_user_ids).select_related('student').order_by('-created_at')


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def staff_resolve_student_support(request, pk):
    """Allow the student's current trainer to resolve that student's support request."""
    try:
        employee = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Staff profile not found'}, status=404)

    assigned_student_users = Students.objects.filter(
        assigned_staff=employee,
    ).exclude(user__isnull=True).values_list('user_id', flat=True)
    support = StudentSupportRequest.objects.filter(
        id=pk,
        student_id__in=assigned_student_users,
    ).first()
    if not support:
        return Response({'error': 'Support request not found'}, status=404)

    if support.status != 'resolved':
        support.status = 'resolved'
        support.save(update_fields=['status', 'updated_at'])
        queue_student_push(
            [support.student_id], 'Support request resolved',
            'Your support request has been resolved. Open Support to review it.', '/support',
        )
    return Response(StudentSupportRequestSerializer(support).data)
class CounselorSupportListView(generics.ListCreateAPIView):
    queryset = CounselorSupportRequest.objects.all().order_by('-created_at')
    serializer_class = CounselorSupportRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        if not (self.request.user.is_superuser or self.request.user.is_staff):
            return qs.filter(counselor=self.request.user)
        return qs

    def perform_create(self, serializer):
        serializer.save(counselor=self.request.user)


# -- ANNOUNCEMENTS -------------------------------------------------------------


class AnnouncementListView(generics.ListAPIView):
    serializer_class = AnnouncementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser or user.is_staff:
            return Announcement.objects.all().order_by('-created_at')
        try:
            emp = Employee.objects.get(user=user)
            if emp.designation == 'counselor':
                return Announcement.objects.filter(
                    Q(recipient_type='all') | Q(recipient_type='staff') | Q(recipient_type='counselors'),
                    is_published=True,
                    created_by__is_staff=True,   # only admin-created
                ).order_by('-created_at')
            return Announcement.objects.filter(
                Q(recipient_type='all') | Q(recipient_type='staff') | Q(recipient_type='mentors'),
                is_published=True,
                created_by__is_staff=True,   # only admin-created
            ).order_by('-created_at')
        except Employee.DoesNotExist:
            return Announcement.objects.filter(
                Q(recipient_type='all') | Q(recipient_type='students'),
                is_published=True,
                created_by__is_staff=True,   # only admin-created
            ).order_by('-created_at')


class AnnouncementCreateView(generics.CreateAPIView):
    serializer_class = AnnouncementSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        announcement = serializer.save(created_by=self.request.user)
        _push_student_announcement(announcement, 'admin')
        recipient_type = (announcement.recipient_type or '').lower()
        notify_mentors = recipient_type in ['all', 'staff', 'mentors']
        notify_counselors = recipient_type in ['all', 'staff', 'counselors']
        employee_filter = Q()
        if notify_mentors:
            employee_filter |= Q(designation__iexact='mentor') | Q(designation__iexact='trainer')
        if notify_counselors:
            employee_filter |= Q(designation__iexact='counselor')
        if employee_filter:
            for employee in Employee.objects.filter(employee_filter).select_related('user').distinct():
                _queue_user_notification(
                    employee.user,
                    self.request.user,
                    'announcement',
                    'Admin Announcement',
                    f"Admin Announcement: {announcement.title}",
                    False,
                )
        return announcement


def _admin_announcement_visible_to_student(announcement, student):
    if announcement.recipient_type == 'all':
        return True
    if announcement.recipient_type == 'students':
        selected = announcement.specific_students.all()
        return not selected.exists() or selected.filter(id=student.id).exists()
    if announcement.recipient_type == 'specific':
        return announcement.specific_students.filter(id=student.id).exists()
    return False


def _serialize_mobile_announcement(item, source, source_label, audience_label=None):
    data = dict(item)
    data['id'] = f"{source}-{data.get('id')}"
    data['source'] = source
    data['source_label'] = source_label
    if audience_label:
        data['audience_label'] = audience_label
    return data


def _counselor_announcement_visible_to_student(announcement, student):
    if announcement.recipient_type == 'specific_batch':
        return bool(student.assigned_batch_id and announcement.specific_batch_id == student.assigned_batch_id)

    if announcement.recipient_type == 'specific_student':
        return announcement.specific_students.filter(id=student.id).exists()

    if announcement.recipient_type not in ['all', 'students']:
        return False

    student_branch = (student.branch or '').strip().lower()
    announcement_branch = (announcement.branch or '').strip().lower()
    if announcement_branch and announcement_branch == student_branch:
        return True

    creator_emp = Employee.objects.filter(user=announcement.created_by).first()
    creator_branch = (getattr(creator_emp, 'branch', '') or '').strip().lower()
    return bool(creator_branch and creator_branch == student_branch)


def _trainer_announcement_visible_to_student(announcement, student):
    creator_emp = Employee.objects.filter(user=announcement.created_by).first()
    if not creator_emp:
        return False
    if (creator_emp.designation or '').strip().lower() not in ['trainer', 'mentor']:
        return False

    trainer_batch_ids = Batches.objects.filter(
        Q(faculty=creator_emp) | Q(trainer_assignments__trainer=creator_emp)
    ).values_list('id', flat=True)
    is_trainer_student = bool(
        student.assigned_staff_id == creator_emp.id
        or student.assigned_batch_id in trainer_batch_ids
        or StudentBatchEnrollment.objects.filter(
            student=student,
            batch_id__in=trainer_batch_ids,
            is_active=True,
        ).exists()
    )

    if announcement.recipient_type == 'students':
        return is_trainer_student

    if announcement.recipient_type == 'specific_batch':
        return bool(
            announcement.specific_batch_id
            and announcement.specific_batch_id in trainer_batch_ids
            and (
                student.assigned_batch_id == announcement.specific_batch_id
                or StudentBatchEnrollment.objects.filter(
                    student=student,
                    batch_id=announcement.specific_batch_id,
                    is_active=True,
                ).exists()
            )
        )

    if announcement.recipient_type == 'specific_student':
        return announcement.specific_students.filter(id=student.id).exists() and is_trainer_student

    return False


def _push_student_announcement(announcement, source):
    if not announcement.is_published:
        return
    visible = {
        'admin': _admin_announcement_visible_to_student,
        'counselor': _counselor_announcement_visible_to_student,
        'trainer': _trainer_announcement_visible_to_student,
    }[source]
    students = Students.objects.filter(user__isnull=False).select_related('user', 'assigned_batch', 'assigned_staff')
    recipients = [student.user_id for student in students if visible(announcement, student)]
    queue_student_push(recipients, announcement.title, announcement.message[:240], '/announcement')


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_announcements(request):
    try:
        student = Students.objects.select_related(
            'assigned_batch',
            'assigned_staff',
            'assigned_staff__user',
        ).get(user=request.user)
    except Students.DoesNotExist:
        return Response({'error': 'Student profile not found'}, status=404)

    requested_sources = {
        source.strip().lower()
        for source in (request.query_params.get('sources') or '').split(',')
        if source.strip()
    }
    include_all_sources = not requested_sources

    admin_items = []
    if include_all_sources or 'admin' in requested_sources:
        admin_qs = Announcement.objects.prefetch_related('specific_students').filter(
            is_published=True,
            created_by__is_staff=True,
            recipient_type__in=['all', 'students', 'specific'],
        ).order_by('-created_at')
        for announcement in admin_qs:
            if _admin_announcement_visible_to_student(announcement, student):
                is_selected = announcement.specific_students.filter(id=student.id).exists()
                admin_items.append(_serialize_mobile_announcement(
                    AnnouncementSerializer(announcement).data,
                    'admin',
                    'Admin',
                    'Selected Student' if is_selected else None,
                ))

    counselor_items = []
    if include_all_sources or 'counselor' in requested_sources or 'counsellor' in requested_sources:
        counselor_qs = CounselorAnnouncement.objects.select_related(
            'specific_batch',
            'created_by',
            'created_by__employee',
        ).prefetch_related('specific_students').filter(
            is_published=True,
            created_by__employee__designation__iexact='counselor',
        ).distinct().order_by('-created_at')
        counselor_items = [
            _serialize_mobile_announcement(
                CounselorAnnouncementSerializer(announcement).data,
                'counselor',
                'Counselor',
                announcement.specific_batch.batch_number
                if announcement.recipient_type == 'specific_batch' and announcement.specific_batch
                else None,
            )
            for announcement in counselor_qs
            if _counselor_announcement_visible_to_student(announcement, student)
        ]

    trainer_items = []
    if include_all_sources or 'trainer' in requested_sources or 'mentor' in requested_sources:
        trainer_user_ids = Employee.objects.filter(
            Q(designation__iexact='trainer') | Q(designation__iexact='mentor')
        ).values_list('user_id', flat=True)
        trainer_qs = CounselorAnnouncement.objects.select_related(
            'specific_batch',
            'specific_batch__faculty',
            'created_by',
        ).prefetch_related('specific_students').filter(
            is_published=True,
            created_by_id__in=trainer_user_ids,
            recipient_type__in=['students', 'specific_batch', 'specific_student'],
        ).distinct().order_by('-created_at')
        trainer_items = [
            _serialize_mobile_announcement(
                CounselorAnnouncementSerializer(announcement).data,
                'trainer',
                'Trainer',
                announcement.specific_batch.batch_number
                if announcement.recipient_type == 'specific_batch' and announcement.specific_batch
                else 'Selected Student',
            )
            for announcement in trainer_qs
            if _trainer_announcement_visible_to_student(announcement, student)
        ]

    results = sorted(
        admin_items + counselor_items + trainer_items,
        key=lambda item: item.get('created_at') or '',
        reverse=True,
    )
    return Response({
        'results': results,
        'admin': admin_items,
        'counselor': counselor_items,
        'trainer': trainer_items,
        'count': len(results),
    })


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def toggle_announcement(request, pk):
    try:
        ann = Announcement.objects.get(id=pk)
        ann.is_published = not ann.is_published
        ann.save()
        if ann.is_published:
            _push_student_announcement(ann, 'admin')
        return Response({'is_published': ann.is_published})
    except Announcement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_announcement(request, pk):
    try:
        Announcement.objects.get(id=pk).delete()
        return Response(status=204)
    except Announcement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


# -- COUNSELOR LEAVE -----------------------------------------------------------

class CounselorLeaveListView(generics.ListCreateAPIView):
    queryset = CounselorLeaveRequest.objects.all().order_by('-applied_at')
    serializer_class = CounselorLeaveRequestSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not (user.is_superuser or user.is_staff):
            try:
                emp = Employee.objects.get(user=user)
                return qs.filter(counselor=emp)
            except Employee.DoesNotExist:
                return qs.none()
        return qs

    def perform_create(self, serializer):
        emp = Employee.objects.get(user=self.request.user)
        serializer.save(counselor=emp)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def process_counselor_leave(request, pk):
    try:
        leave = CounselorLeaveRequest.objects.get(id=pk)
        leave.status = request.data.get('status', leave.status)
        leave.save()
        return Response(CounselorLeaveRequestSerializer(leave).data)
    except CounselorLeaveRequest.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


# -- QUIZ ----------------------------------------------------------------------

def _publish_due_quizzes():
    now = timezone.now()
    due = Quiz.objects.filter(
        quiz_scope='staff_batch',
        is_published=False,
        scheduled_publish_at__isnull=False,
        scheduled_publish_at__lte=now,
    )
    for quiz in due:
        Quiz.objects.filter(pk=quiz.pk, is_published=False).update(
            is_published=True, publish_date=now, scheduled_publish_at=None,
        )

class QuizListView(generics.ListAPIView):
    serializer_class = QuizSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        _publish_due_quizzes()
        user = self.request.user
        
        # Admin global quizzes and staff batch quizzes are separate workflows.
        if user.is_superuser or user.is_staff:
            qs = Quiz.objects.filter(quiz_scope='admin_global', external_source_key__isnull=True).prefetch_related('assigned_batches').order_by('-created_at')
        else:
            try:
                emp = Employee.objects.get(user=user)
                qs = Quiz.objects.filter(
                    created_by=emp,
                    quiz_scope='staff_batch',
                ).prefetch_related('assigned_batches').distinct().order_by('-created_at')
            except Employee.DoesNotExist:
                try:
                    student = Students.objects.get(user=user)
                    batch_ids = [batch.id for batch in _student_current_content_batches(student)]
                    qs = Quiz.objects.filter(
                        Q(assigned_batches__id__in=batch_ids) | Q(batch_id__in=batch_ids),
                        quiz_scope='staff_batch', is_published=True,
                    ).distinct().order_by('-created_at')
                except Students.DoesNotExist:
                    return Quiz.objects.none()

        month = (self.request.query_params.get('month') or '').strip()
        if month:
            try:
                month_start = datetime.strptime(month, '%Y-%m').date().replace(day=1)
                month_end = (
                    month_start.replace(year=month_start.year + 1, month=1)
                    if month_start.month == 12
                    else month_start.replace(month=month_start.month + 1)
                )
                start_dt = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
                end_dt = timezone.make_aware(datetime.combine(month_end, datetime.min.time()))
                qs = qs.filter(
                    Q(created_at__gte=start_dt, created_at__lt=end_dt) |
                    Q(updated_at__gte=start_dt, updated_at__lt=end_dt, assigned_batches__isnull=False)
                ).distinct()
            except ValueError:
                return Quiz.objects.none()
        return qs

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        emp = Employee.objects.filter(user=request.user).first()
        all_quizzes = Quiz.objects.filter(created_by=emp, quiz_scope='staff_batch') if emp else queryset
        month = (request.query_params.get('month') or '').strip()
        summary_quizzes = all_quizzes
        summary_assignments = all_quizzes.filter(assigned_batches__isnull=False)
        if month:
            try:
                month_start = datetime.strptime(month, '%Y-%m').date().replace(day=1)
                month_end = (
                    month_start.replace(year=month_start.year + 1, month=1)
                    if month_start.month == 12
                    else month_start.replace(month=month_start.month + 1)
                )
                start_dt = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
                end_dt = timezone.make_aware(datetime.combine(month_end, datetime.min.time()))
                summary_quizzes = all_quizzes.filter(created_at__gte=start_dt, created_at__lt=end_dt)
                summary_assignments = all_quizzes.filter(
                    assigned_batches__isnull=False,
                    updated_at__gte=start_dt,
                    updated_at__lt=end_dt,
                )
            except ValueError:
                return Response({'error': 'Month must use YYYY-MM format.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            'results': self.get_serializer(queryset, many=True).data,
            'summary': {
                'selected_month': month or None,
                'month_upload_count': summary_quizzes.count(),
                'month_assignment_count': summary_assignments.count(),
                'overall_upload_count': all_quizzes.count(),
                'overall_assignment_count': all_quizzes.filter(assigned_batches__isnull=False).count(),
            },
        })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def staff_sidebar_alerts(request):
    """Return per-module staff activity markers for sidebar notification dots."""
    employee = Employee.objects.filter(user=request.user).first()
    if not employee:
        return Response({'events': {}})

    batch_ids = Batches.objects.filter(
        Q(faculty=employee) | Q(trainer_assignments__trainer=employee)
    ).values_list('id', flat=True).distinct()
    student_ids = Students.objects.filter(assigned_staff=employee).values_list('id', flat=True)
    student_user_ids = Students.objects.filter(assigned_staff=employee).exclude(user__isnull=True).values_list('user_id', flat=True)

    def event(queryset, timestamp_field, count=None):
        latest = queryset.order_by(f'-{timestamp_field}').values_list(timestamp_field, flat=True).first()
        return {
            'count': queryset.count() if count is None else count,
            'latest_at': latest.isoformat() if latest else None,
        }

    quiz_attempts = QuizAttempt.objects.filter(
        is_completed=True,
    ).filter(Q(quiz__created_by=employee) | Q(quiz__assigned_batches__id__in=batch_ids)).distinct()
    test_results = TestResult.objects.filter(test__assignedtest__batch_id__in=batch_ids).distinct()
    leaves = StudentLeaveApplication.objects.filter(assigned_staff=employee, status='pending')
    # A reassigned or parallel-batch student's session can retain its original
    # batch relation. The current assigned trainer must still receive the doubt.
    doubts = Student_Session_Progress.objects.filter(
        Q(session__batch_id__in=batch_ids) | Q(student__assigned_staff=employee),
        has_doubt=True,
        doubt_resolved=False,
    ).distinct()
    support = StudentSupportRequest.objects.filter(student_id__in=student_user_ids).exclude(status='resolved')
    announcements = SessionNotification.objects.filter(
        to_user=request.user, notification_type='announcement', is_read=False,
    )

    return Response({'events': {
        'quiz_results': event(quiz_attempts, 'submitted_at'),
        'test_results': event(test_results, 'submitted_at'),
        'leave_management': event(leaves, 'updated_at'),
        'announcements': event(announcements, 'created_at'),
        # updated_at also covers legacy doubt records where doubt_raised_at was
        # not populated when the student raised the doubt.
        'student_doubts': event(doubts, 'updated_at'),
        'support_requests': event(support, 'updated_at'),
        'my_students': event(Students.objects.filter(id__in=student_ids), 'updated_at'),
        'my_batches': event(Batches.objects.filter(id__in=batch_ids), 'created_at'),
    }})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def upload_quiz(request):
    is_admin_upload = request.user.is_superuser or request.user.is_staff
    try:
        emp = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        if request.user.is_superuser or request.user.is_staff:
            emp = None
        else:
            return Response({'error': 'Employee not found'}, status=404)

    raw_batch_ids = []
    if hasattr(request.data, 'getlist'):
        raw_batch_ids.extend(request.data.getlist('batch_ids'))
        raw_batch_ids.extend(request.data.getlist('batches'))
    for key in ('batch_ids', 'batches', 'batch', 'batch_id'):
        value = request.data.get(key)
        if isinstance(value, str):
            raw_batch_ids.extend([part.strip() for part in value.split(',') if part.strip()])
        elif value:
            raw_batch_ids.append(str(value).strip())
    raw_batch_ids = [value for idx, value in enumerate(raw_batch_ids) if value and value not in raw_batch_ids[:idx]]

    requested_audience = str(request.data.get('audience') or '').strip().lower()
    if not is_admin_upload or requested_audience not in ('students', 'public_users', 'both'):
        requested_audience = 'students'

    file = request.FILES.get('source_file')
    if not file:
        return Response({'error': 'Quiz file is required'}, status=400)
    if is_admin_upload and not file.name.lower().endswith('.csv'):
        return Response({'error': 'Upload a CSV file for skillset practice.'}, status=400)

    def find_correct_option(correct_text, opt_a, opt_b, opt_c, opt_d):
        correct_text_lower = correct_text.lower().strip()
        if opt_a and opt_a.lower().strip() == correct_text_lower:
            return 'A'
        if opt_b and opt_b.lower().strip() == correct_text_lower:
            return 'B'
        if opt_c and opt_c.lower().strip() == correct_text_lower:
            return 'C'
        if opt_d and opt_d.lower().strip() == correct_text_lower:
            return 'D'
        if correct_text_lower in ('a', '1', 'option 1', 'option_1'):
            return 'A'
        if correct_text_lower in ('b', '2', 'option 2', 'option_2'):
            return 'B'
        if correct_text_lower in ('c', '3', 'option 3', 'option_3'):
            return 'C'
        if correct_text_lower in ('d', '4', 'option 4', 'option_4'):
            return 'D'
        return None

    try:
        file.seek(0)
        if file.name.lower().endswith(('.xlsx', '.xls')):
            import openpyxl
            workbook = openpyxl.load_workbook(file, data_only=True)
            sheet = workbook.active
            headers = [str(cell.value or '').strip() for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
            reader = [
                {headers[idx]: cell.value for idx, cell in enumerate(row) if idx < len(headers)}
                for row in sheet.iter_rows(min_row=2)
            ]
        else:
            content = file.read().decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(content))

        questions = []
        for i, row in enumerate(reader, 1):
            row = {str(key or '').strip().lower().replace('_', ' '): value for key, value in row.items()}
            question_text = str(row.get('questions') or row.get('question') or '').strip()
            option_a = str(row.get('option 1') or row.get('option a') or row.get('a') or '').strip()
            option_b = str(row.get('option 2') or row.get('option b') or row.get('b') or '').strip()
            option_c = str(row.get('option 3') or row.get('option c') or row.get('c') or '').strip()
            option_d = str(row.get('option 4') or row.get('option d') or row.get('d') or '').strip()
            correct_answer_text = str(row.get('correct answer') or '').strip()
            if not question_text or not option_a or not option_b:
                continue
            if is_admin_upload and (not option_c or not option_d or not correct_answer_text):
                return Response({'error': f'Row {i + 1}: provide a question, four options and a correct answer.'}, status=400)
            correct_option = find_correct_option(correct_answer_text, option_a, option_b, option_c, option_d)
            if is_admin_upload and not correct_option:
                return Response({'error': f'Row {i + 1}: correct answer must be A-D or match an option.'}, status=400)
            questions.append({
                'question_number': len(questions) + 1,
                'question_text': question_text,
                'option_a': option_a,
                'option_b': option_b,
                'option_c': option_c,
                'option_d': option_d,
                'correct_answer': correct_option or 'A',
                'explanation': str(row.get('explanation') or row.get('explaination') or '').strip(),
                'marks': int(row.get('marks', 1) or 1),
            })
    except Exception as e:
        logger.exception("Error parsing quiz upload")
        return Response({'error': f'Could not parse quiz file: {e}'}, status=400)

    if not questions:
        return Response({'error': 'No valid questions found in the uploaded file.'}, status=400)

    start_at = end_at = None
    if not is_admin_upload and (request.data.get('start_date') or request.data.get('end_date')):
        try:
            start_at = datetime.fromisoformat(request.data.get('start_date', '').replace('Z', '+00:00'))
            end_at = datetime.fromisoformat(request.data.get('end_date', '').replace('Z', '+00:00'))
            if timezone.is_naive(start_at):
                start_at = timezone.make_aware(start_at)
            if timezone.is_naive(end_at):
                end_at = timezone.make_aware(end_at)
            if end_at <= start_at:
                raise ValueError('Invalid time window')
        except (ValueError, TypeError):
            return Response({'error': 'Choose a valid start and end date and time.'}, status=400)

    with transaction.atomic():
        file.seek(0)
        quiz = Quiz.objects.create(
            title=request.data.get('title', 'Quiz'),
            description=request.data.get('description', ''),
            batch=None,
            quiz_scope='admin_global' if is_admin_upload else 'staff_batch',
            audience='both' if is_admin_upload else requested_audience,
            created_by=emp,
            duration_minutes=0 if is_admin_upload else int(request.data.get('duration_minutes', 30)),
            passing_marks=int(request.data.get('passing_marks', 35)),
            difficulty=request.data.get('difficulty', 'medium') or 'medium',
            source_file=file,
            total_questions=len(questions),
            total_marks=sum(item['marks'] for item in questions),
            is_published=is_admin_upload,
            publish_date=timezone.now() if is_admin_upload else None,
            start_date=start_at,
            end_date=end_at,
        )
        QuizQuestion.objects.bulk_create([
            QuizQuestion(quiz=quiz, **question)
            for question in questions
        ])

    if is_admin_upload:
        _push_enrolled_students('New skillset questions', 'New questions are ready in Practice Your Skillset.', '/welcome', {'module': 'practice'})
        queue_all_public_push('New skillset questions', 'New questions are ready in Practice Your Skillset.', '/welcome', {'module': 'practice'})

    return Response({
        'message': 'Skillset questions are available to everyone.' if is_admin_upload else 'Quiz uploaded. Assign it to batches from Manage Quizzes.',
        'quiz_ids': [quiz.id],
        'quiz_id': quiz.id,
        'questions': len(questions),
    }, status=201)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def assign_quiz_to_batches(request, quiz_id):
    try:
        emp = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        if request.user.is_superuser or request.user.is_staff:
            emp = None
        else:
            return Response({'error': 'Employee not found'}, status=404)

    try:
        quiz = Quiz.objects.prefetch_related('questions').get(id=quiz_id)
    except Quiz.DoesNotExist:
        return Response({'error': 'Quiz not found'}, status=404)

    if emp and quiz.created_by_id != emp.id:
        return Response({'error': 'You can assign only your uploaded quizzes.'}, status=403)
    if quiz.quiz_scope != 'staff_batch' or emp is None:
        return Response({'error': 'Only staff batch quizzes can be assigned to batches.'}, status=400)

    raw_batch_ids = []
    if hasattr(request.data, 'getlist'):
        raw_batch_ids.extend(request.data.getlist('batch_ids'))
        raw_batch_ids.extend(request.data.getlist('batches'))
    for key in ('batch_ids', 'batches', 'batch', 'batch_id'):
        value = request.data.get(key)
        if isinstance(value, list):
            raw_batch_ids.extend([str(item).strip() for item in value if str(item).strip()])
        elif isinstance(value, str):
            raw_batch_ids.extend([part.strip() for part in value.split(',') if part.strip()])
        elif value:
            raw_batch_ids.append(str(value).strip())
    raw_batch_ids = [value for idx, value in enumerate(raw_batch_ids) if value and value not in raw_batch_ids[:idx]]

    schedules = request.data.get('batch_schedules', {})
    if not isinstance(schedules, dict):
        return Response({'error': 'Invalid batch timing data.'}, status=400)
    existing_schedules = quiz.batch_schedules or {}
    existing_batch_ids = set(quiz.assigned_batches.values_list('id', flat=True))
    if quiz.batch_id:
        existing_batch_ids.add(quiz.batch_id)
    validated_schedules = dict(existing_schedules)
    try:
        for batch_id in raw_batch_ids:
            if int(batch_id) in existing_batch_ids:
                continue
            value = schedules.get(str(batch_id))
            if not value and str(batch_id) in existing_schedules:
                validated_schedules[str(batch_id)] = existing_schedules[str(batch_id)]
                continue
            if not isinstance(value, dict):
                raise ValueError('Missing batch schedule')
            day = datetime.strptime(value['test_date'], '%Y-%m-%d').date()
            if 'duration_minutes' in value:
                new_schedule = {'test_date': day.isoformat(), 'duration_minutes': _duration(value['duration_minutes'])}
                previous = existing_schedules.get(str(batch_id), {})
                if day < timezone.localdate() and any(previous.get(key) != new_schedule[key] for key in new_schedule):
                    return Response({'error': 'Choose today or a future date for new quiz assignments.'}, status=400)
                if all(previous.get(key) == new_schedule[key] for key in new_schedule):
                    if previous.get('assigned_at'):
                        new_schedule['assigned_at'] = previous['assigned_at']
                else:
                    new_schedule['assigned_at'] = timezone.now().isoformat()
                validated_schedules[str(batch_id)] = new_schedule
                continue
            start = datetime.strptime(value['start_time'][:5], '%H:%M').time()
            end = datetime.strptime(value['end_time'][:5], '%H:%M').time()
            if end <= start:
                raise ValueError('End must follow start')
            validated_schedules[str(batch_id)] = {'test_date': day.isoformat(), 'start_time': start.isoformat(), 'end_time': end.isoformat(), 'assigned_at': timezone.now().isoformat()}
    except (KeyError, TypeError, ValueError, AttributeError):
        return Response({'error': 'Choose a valid date and duration for every selected batch.'}, status=400)

    try:
        batches = list(Batches.objects.filter(id__in=raw_batch_ids))
    except ValueError:
        return Response({'error': 'Invalid batch selected'}, status=400)
    if len(batches) != len(raw_batch_ids):
        return Response({'error': 'One or more selected batches were not found'}, status=404)
    if emp:
        for batch in batches:
            if not (_is_batch_trainer(batch, emp) or _is_previous_trainer_for_batch(batch, emp)):
                return Response({'error': 'You are not allowed to assign quizzes for one or more selected batches.'}, status=403)

    if not quiz.questions.exists():
        return Response({'error': 'Cannot assign a quiz without questions.'}, status=400)

    newly_scheduled_batches = [
        batch for batch in batches
        if validated_schedules.get(str(batch.id)) != existing_schedules.get(str(batch.id))
    ]
    with transaction.atomic():
        quiz.assigned_batches.add(*batches)
        quiz.batch_schedules = validated_schedules
        quiz.is_published = True
        quiz.publish_date = timezone.now()
        quiz.scheduled_publish_at = None
        quiz.save(update_fields=['batch', 'batch_schedules', 'is_published', 'publish_date', 'scheduled_publish_at', 'updated_at'])

    for batch in newly_scheduled_batches:
        _push_batch_students(
            batch, 'Quiz assigned',
            f'{quiz.title} is assigned to your batch. Check the date and complete it on time.',
            '/quizzes',
        )

    return Response({
        'message': f'Quiz assigned to {len(batches)} batch(es).',
        'quiz_ids': [quiz.id],
        'assigned_batches': [batch.id for batch in batches],
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def take_quiz(request, quiz_id):
    try:
        student = Students.objects.get(user=request.user)
        quiz = Quiz.objects.get(id=quiz_id, quiz_scope='staff_batch')
    except (Students.DoesNotExist, Quiz.DoesNotExist):
        return Response({'error': 'Not found'}, status=404)
    now = timezone.now()
    if _student_quiz_window_status(quiz, student) != 'available':
        return Response({'error': 'This quiz is available only during its scheduled time.'}, status=400)
    student_batch_ids = [batch.id for batch in _student_current_content_batches(student)]
    has_access = (
        quiz.is_published and (
            quiz.batch_id in student_batch_ids or
            quiz.assigned_batches.filter(id__in=student_batch_ids).exists()
        )
    )
    if not has_access:
        return Response({'error': 'This quiz is not assigned to your batch'}, status=403)
    existing_count = QuizAttempt.objects.filter(student=student, quiz=quiz).count()
    if not quiz.allow_retake and existing_count >= quiz.max_attempts:
        return Response({'error': 'Max attempts reached'}, status=400)
    attempt = QuizAttempt.objects.create(
        quiz=quiz, student=student,
        attempt_number=existing_count + 1,
        submitted_at=timezone.now(), is_completed=True
    )
    answers = request.data.get('answers', {})
    score = 0
    for q in quiz.questions.all():
        selected = answers.get(str(q.id), '')
        is_correct = bool(selected) and selected.upper() == q.correct_answer.upper()
        marks = q.marks if is_correct else 0
        score += marks
        QuizAnswer.objects.create(attempt=attempt, question=q, selected_answer=selected, is_correct=is_correct, marks_obtained=marks)
    attempt.score = score
    attempt.percentage = round(score / max(quiz.total_marks, 1) * 100, 1)
    attempt.is_passed = score >= quiz.passing_marks
    attempt.save()
    return Response({'attempt_id': attempt.id, 'score': score, 'total': quiz.total_marks, 'percentage': attempt.percentage, 'is_passed': attempt.is_passed})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def quiz_result(request, attempt_id):
    """Simple quiz result (for backward compatibility)"""
    try:
        attempt = QuizAttempt.objects.get(id=attempt_id)
        return Response(QuizAttemptSerializer(attempt).data)
    except QuizAttempt.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def toggle_quiz_publish(request, quiz_id):
    return Response({'error': 'Admin CSV questions are available immediately after upload. Scheduling and manual publishing are no longer used.'}, status=400)



@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_quiz(request, quiz_id):
    try:
        quiz = Quiz.objects.get(id=quiz_id)
        if quiz.external_source_key:
            return Response({'error': 'Linked practice sheets are managed in Google Sheets.'}, status=403)
        if not (request.user.is_superuser or request.user.is_staff):
            try:
                emp = Employee.objects.get(user=request.user)
            except Employee.DoesNotExist:
                return Response({'error': 'Employee not found'}, status=404)
            if quiz.created_by_id != emp.id:
                return Response({'error': 'You can delete only your uploaded quizzes.'}, status=403)
        quiz.delete()
        return Response(status=204)
    except Quiz.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


def _serialize_quiz_with_questions(quiz, include_answers=False, questions_override=None):
    questions = questions_override if questions_override is not None else quiz.questions.all().order_by('question_number')
    questions_data = []
    total_marks = 0

    for q in questions:
        item = {
            'id': q.id,
            'question_text': q.question_text,
            'option_a': q.option_a or '',
            'option_b': q.option_b or '',
            'option_c': q.option_c or '',
            'option_d': q.option_d or '',
            'marks': q.marks,
        }
        if include_answers:
            item['correct_answer'] = q.correct_answer
            item['explanation'] = q.explanation or ''
        questions_data.append(item)
        total_marks += q.marks

    question_count = len(questions_data)
    if total_marks == 0 and question_count > 0:
        total_marks = question_count

    category = getattr(quiz, 'category', '') or ''

    return {
        'id': quiz.id,
        'title': quiz.title,
        'description': quiz.description,
        'category': category,
        'total_questions': question_count,
        'total_marks': total_marks,
        'duration_minutes': quiz.duration_minutes,
        'passing_marks': quiz.passing_marks,
        'max_attempts': quiz.max_attempts,
        'questions': questions_data,
    }


def _practice_learner(request):
    """Resolve a student login or a signed public session for challenge progress."""
    student = Students.objects.filter(user=request.user).first() if request.user.is_authenticated else None
    if student:
        public_user = PublicUser.objects.filter(enrolled_student=student).first()
        usernames = [request.user.username, student.student_id]
        if public_user:
            usernames.append(public_user.username)
        return student, public_user, usernames
    token = str(request.data.get('public_session') or request.query_params.get('public_session') or '')
    try:
        proof = signing.loads(token, salt='public-session', max_age=30 * 86400)
        public_user = PublicUser.objects.get(pk=proof['id'])
        expected = salted_hmac('public-session', public_user.password).hexdigest()
        if proof.get('credential') != expected:
            raise ValueError('Invalid public session')
        return None, public_user, [public_user.username]
    except (signing.BadSignature, PublicUser.DoesNotExist, KeyError, TypeError, ValueError):
        return None, None, []


@api_view(['POST'])
@permission_classes([AllowAny])
def public_user_request_callback(request):
    student, public_user, _ = _practice_learner(request)
    if student or not public_user:
        return Response({'error': 'Please sign in to request a call.'}, status=403)
    if not public_user.callback_requested_at:
        PublicUser.objects.filter(pk=public_user.pk, callback_requested_at__isnull=True).update(
            callback_requested_at=timezone.now()
        )
        public_user.refresh_from_db(fields=['callback_requested_at'])
    return Response({'success': True, 'requested_at': public_user.callback_requested_at})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_interested_students(request):
    employee = Employee.objects.filter(user=request.user, designation__iexact='counselor').first()
    if not employee:
        return Response({'error': 'Counselor access required.'}, status=403)
    candidates = PublicUser.objects.filter(
        branch__iexact=str(employee.branch or '').strip(),
        enrolled_student__isnull=True,
        callback_requested_at__isnull=False,
    ).order_by('-callback_requested_at', '-id')
    results = [{
        'id': user.id,
        'name': user.name,
        'mobile': user.mobile,
        'email': user.email,
        'branch': user.branch,
        'qualification': user.qualification,
        'area_of_interest': user.area_of_interest,
        'location': user.location,
        'requested_at': user.callback_requested_at,
        'source': 'callback',
    } for user in candidates]
    offer_interests = CourseOfferInterest.objects.select_related('offer', 'student', 'public_user').filter(
        Q(offer__created_by=request.user) | Q(student__branch__iexact=str(employee.branch or '').strip()) |
        Q(public_user__branch__iexact=str(employee.branch or '').strip())
    ).order_by('-created_at', '-id').distinct()
    for interest in offer_interests:
        learner = interest.student or interest.public_user
        results.append({
            'id': f'offer-{interest.id}',
            'name': f'{learner.first_name} {learner.last_name}'.strip() if interest.student else learner.name,
            'mobile': learner.mobile_no if interest.student else learner.mobile,
            'email': learner.email,
            'branch': learner.branch,
            'qualification': learner.qualification,
            'area_of_interest': interest.offer.course_name,
            'location': learner.city if interest.student else learner.location,
            'requested_at': interest.created_at,
            'source': 'course_offer',
        })
    results.sort(key=lambda item: item['requested_at'], reverse=True)
    return Response({'results': results})


@api_view(['GET'])
@permission_classes([AllowAny])
def practice_quizzes(request):
    """Expose one continuous practice entry, regardless of CSV file count."""
    _publish_due_quizzes()
    if request.query_params.get('days') == '1':
        from .skillset_stream import day_list
        student, public_user, _ = _practice_learner(request)
        if not student and not public_user:
            return Response({'error': 'Sign in to practice your skillset.'}, status=403)
        learner_key = f'public:{public_user.pk}' if public_user else f'student:{student.pk}'
        try:
            requested_group = int(request.query_params.get('group') or 0)
            if requested_group < 0:
                raise ValueError
        except (TypeError, ValueError):
            return Response({'error': 'Invalid level group.'}, status=400)
        latest = day_list(learner_key, enrolled=bool(student))
        max_group = ((latest[0]['id'] - 1) // 10 + 1) if latest else 0
        group = min(requested_group or max_group, max_group)
        return Response({'results': latest if group == max_group else day_list(learner_key, group=group, enrolled=bool(student)),
                         'group': group, 'max_group': max_group})
    available = QuizQuestion.objects.filter(
        quiz__quiz_scope='admin_global', quiz__is_published=True,
        quiz__external_source_key__isnull=True,
    ).exists()
    return Response({'results': [{'id': 0, 'title': 'Practice Your Skillset', 'status': 'available'}] if available else []})


@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def practice_stream(request):
    from .skillset_stream import stream_state

    student, public_user, _ = _practice_learner(request)
    if not student and not public_user:
        return Response({'error': 'Sign in to practice your skillset.'}, status=403)
    learner_key = f'public:{public_user.pk}' if public_user else f'student:{student.pk}'
    day_value = request.data.get('day') if request.method == 'POST' else request.query_params.get('day')
    try:
        day = int(day_value) if day_value not in (None, '') else None
        if day is not None and day < 1:
            raise ValueError
    except (TypeError, ValueError):
        return Response({'error': 'Invalid skillset day.'}, status=400)
    action = str(request.data.get('action') or '') if request.method == 'POST' else None
    if action not in (None, 'answer', 'next', 'end', 'retry', 'retake', 'finish_retry'):
        return Response({'error': 'Invalid practice action.'}, status=400)
    try:
        return Response(stream_state(learner_key, action, str(request.data.get('answer') or '').upper(), day=day, enrolled=bool(student)))
    except ValueError as exc:
        return Response({'error': str(exc)}, status=400)


@api_view(['GET'])
@permission_classes([AllowAny])
def practice_result(request):
    from .skillset_stream import result_page

    student, public_user, _ = _practice_learner(request)
    if not student and not public_user:
        return Response({'error': 'Sign in to view skillset results.'}, status=403)
    learner_key = f'public:{public_user.pk}' if public_user else f'student:{student.pk}'
    try:
        day_value = request.query_params.get('day')
        if day_value not in (None, ''):
            from .skillset_stream import level_attempts
            attempts = level_attempts(learner_key, int(day_value))
            if not attempts:
                raise ValueError('No result is available for this level.')
            learner_key = attempts[-1].learner_key
        page = int(request.query_params.get('page') or 1)
        if page < 1:
            raise ValueError('Invalid page.')
        return Response(result_page(learner_key, page))
    except ValueError as exc:
        return Response({'error': str(exc)}, status=400)


@api_view(['GET'])
@permission_classes([AllowAny])
def practice_progress(request):
    from .models import QuizQuestion, SkillsetProgress
    from .skillset_stream import day_status, public_limit_state

    student, public_user, _ = _practice_learner(request)
    if not student and not public_user:
        return Response({'error': 'Sign in to practice your skillset.'}, status=403)
    learner_key = f'public:{public_user.pk}' if public_user else f'student:{student.pk}'
    progress = SkillsetProgress.objects.filter(learner_key=learner_key).first()
    day_progress = list(SkillsetProgress.objects.filter(learner_key__startswith=f'{learner_key}:day:'))
    all_progress = ([progress] if progress else []) + day_progress
    recent_answers = []
    latest_progress = max(all_progress, key=lambda item: item.updated_at) if all_progress else None
    if latest_progress:
        recent_answers = [{
            'question_text': answer.question_text,
            'selected_answer': answer.primary_selected,
            'selected_text': getattr(answer, f'option_{answer.primary_selected.lower()}'),
            'correct_answer': answer.correct_answer,
            'correct_text': getattr(answer, f'option_{answer.correct_answer.lower()}'),
            'explanation': answer.explanation,
            'is_correct': answer.primary_selected == answer.correct_answer,
            'retry_correct': answer.retry_selected == answer.correct_answer,
        } for answer in latest_progress.answer_records.exclude(primary_selected='').order_by('-id')[:5]]
    answered_count = sum(item.correct_count + item.wrong_count for item in all_progress)
    correct_count = sum(item.correct_count for item in all_progress)
    wrong_count = sum(item.wrong_count for item in all_progress)
    published_count = QuizQuestion.objects.filter(
        quiz__quiz_scope='admin_global', quiz__is_published=True,
        quiz__external_source_key__isnull=True,
    ).count()
    recent_attempt = None
    if answered_count:
        recent_attempt = {
            'answered_count': min(latest_progress.public_window_answer_count or (latest_progress.correct_count + latest_progress.wrong_count), answered_count),
            'date': latest_progress.public_window_started_at or latest_progress.updated_at,
        }
    level_two = day_status(learner_key, 2, enrolled=bool(student)) if day_progress else {'status': 'available', 'unlock_at': None}
    recharge = {'locked': bool(level_two['unlock_at']), 'unlock_at': level_two['unlock_at']}
    return Response({
        'started': bool(all_progress),
        'correct_count': correct_count,
        'wrong_count': wrong_count,
        'answered_count': answered_count,
        'overall_progress_percentage': min(100, round(100 * answered_count / published_count, 1)) if published_count else 0,
        'accuracy': round(100 * correct_count / answered_count) if answered_count else 0,
        'recent_answers': recent_answers,
        'recent_attempt': recent_attempt,
        'completed': bool(latest_progress and latest_progress.phase == 'completed'),
        **(recharge if day_progress else public_limit_state(latest_progress)),
    })


def close_public_user_activity(public_user):
    activity = PublicUserActivity.objects.filter(
        public_user=public_user,
        logout_time__isnull=True,
    ).order_by('-login_time').first()
    if activity:
        now = timezone.now()
        activity.logout_time = now
        activity.last_seen = now
        activity.save(update_fields=['logout_time', 'last_seen'])


def public_user_student_match(user):
    return user.enrolled_student


def serialize_public_user(user):
    enrolled_student = public_user_student_match(user)
    batch = enrolled_student.assigned_batch if enrolled_student else None
    status_value = 'enrolled' if enrolled_student else (getattr(user, 'status', None) or 'new')
    data = {
        'id': user.id,
        'name': user.name,
        'email': user.email,
        'mobile': user.mobile,
        'qualification': user.qualification,
        'area_of_interest': getattr(user, 'area_of_interest', '') or '',
        'location': user.location,
        'city': user.city,
        'state': user.state,
        'branch': getattr(user, 'branch', '') or '',
        'source': getattr(user, 'source', '') or '',
        'source_display': user.get_source_display() if getattr(user, 'source', '') else '',
        'username': user.username,
        'status': status_value,
        'raw_status': getattr(user, 'status', 'new'),
        'status_updated_at': getattr(user, 'status_updated_at', None),
        'remark': getattr(user, 'remark', '') or '',
        'follow_up_specification': getattr(user, 'follow_up_specification', '') or '',
        'follow_up_date': getattr(user, 'follow_up_date', None),
        'follow_up_feedback': getattr(user, 'follow_up_feedback', '') or '',
        'follow_up_feedback_display': user.get_follow_up_feedback_display() if getattr(user, 'follow_up_feedback', '') else '',
        'follow_up_created_at': getattr(user, 'follow_up_created_at', None),
        'created_at': user.created_at,
    }
    if enrolled_student:
        assigned_staff = enrolled_student.assigned_staff
        data.update({
            'student_id': enrolled_student.id,
            'student_code': enrolled_student.student_id,
            'student_name': f"{enrolled_student.first_name} {enrolled_student.last_name or ''}".strip(),
            'branch': enrolled_student.branch,
            'batch_id': batch.id if batch else None,
            'batch_number': batch.batch_number if batch else '',
            'batch_code': getattr(batch, 'batch_code', '') if batch else '',
            'course': enrolled_student.course,
            'trainer_name': f"{assigned_staff.first_name} {assigned_staff.last_name or ''}".strip() if assigned_staff else '',
        })
    return data


def can_view_public_users(user):
    if is_admin_user(user):
        return True
    try:
        employee = Employee.objects.get(user=user)
        return str(employee.designation or '').lower() == 'counselor'
    except Employee.DoesNotExist:
        return False


@api_view(['POST'])
@permission_classes([AllowAny])
def public_user_register(request):
    if request.data.get('legal_accepted') is not True or request.data.get('legal_version') != '2026-11-27':
        return Response({'error': 'Please accept the Privacy Policy and Terms & Conditions.'}, status=400)
    email = str(request.data.get('email', '')).strip().lower()
    mobile = str(request.data.get('mobile', '')).strip()
    # New public registrations use email and mobile as their sign-in credentials.
    # Keep supplied values as a fallback so existing mobile clients remain compatible.
    username = str(request.data.get('username', '')).strip().lower() or email
    password = str(request.data.get('password', '')).strip() or mobile
    branch = str(request.data.get('branch', '')).strip().lower()
    source = str(request.data.get('source', '')).strip().lower()
    if branch and branch not in {'100ft', 'hopes', 'kuniyamuthur'}:
        return Response({'error': 'Please choose a valid branch.'}, status=400)
    if source and source not in {choice[0] for choice in PublicUser.SOURCE_CHOICES}:
        return Response({'error': 'Please choose a valid source.'}, status=400)

    if not email or not mobile:
        return Response({'error': 'Email and mobile number are required.'}, status=400)
    if not username or not password:
        return Response({'error': 'Unable to create login credentials.'}, status=400)

    existing_user = PublicUser.objects.filter(username__iexact=username)
    if email:
        existing_user = PublicUser.objects.filter(Q(username__iexact=username) | Q(email__iexact=email))

    if existing_user.exists():
        return Response({'error': 'Username or email already registered.'}, status=400)

    public_user = PublicUser.objects.create(
        legal_accepted_at=timezone.now(),
        legal_version='2026-11-27',
        name=str(request.data.get('name', '')).strip() or username,
        email=email,
        mobile=mobile,
        qualification=str(request.data.get('qualification', '')).strip(),
        area_of_interest=str(request.data.get('area_of_interest', '')).strip(),
        location=str(request.data.get('location', '')).strip(),
        city=str(request.data.get('city', '')).strip(),
        state=str(request.data.get('state', '')).strip(),
        branch=branch,
        source=source,
        username=username,
        password=make_password(password),
    )
    try:
        send_email_async(
            subject='Welcome to IIE Pulse - Your Login Credentials',
            message=(
                f'Dear {public_user.name},\n\n'
                'Your IIE Pulse account is ready.\n\n'
                f'Username: {email}\nPassword: {password}\n\n'
                'Please change your password after signing in.\n\n'
                'IIE Pulse Team'
            ),
            recipient_list=[email],
        )
    except Exception as mail_error:
        logger.warning('Public registration email queueing failed for %s: %s', email, mail_error)
    return Response({'success': True, 'data': serialize_public_user(public_user)}, status=201)


@api_view(['POST'])
@permission_classes([AllowAny])
def public_user_login(request):
    login_id = str(request.data.get('username', '')).strip().lower()
    password = str(request.data.get('password', '')).strip()

    public_user = PublicUser.objects.filter(
        Q(username__iexact=login_id) | Q(email__iexact=login_id)
    ).first()

    session_token = request.data.get('public_session')
    session_valid = False
    if public_user and session_token:
        try:
            proof = signing.loads(session_token, salt='public-session', max_age=30 * 86400)
            session_valid = proof == {'id': public_user.pk, 'credential': salted_hmac('public-session', public_user.password).hexdigest()}
        except signing.BadSignature:
            pass
    if not public_user or not (session_valid or (password and check_password(password, public_user.password))):
        return Response({'error': 'Invalid username/email or password.'}, status=401)

    student = public_user_student_match(public_user)
    if student:
        if not student.user or not student.user.is_active:
            return Response({'error': 'Student account is inactive. Please contact support.'}, status=403)
        device_id = _request_device_id(request)
        conflict = single_device_login_conflict_response(student.user, device_id)
        if conflict is not None:
            return conflict
        close_public_user_activity(public_user)
        return Response({'success': True, 'data': build_student_login_payload(student.user, student, device_id)})

    now = timezone.now()
    if session_valid:
        PublicUserActivity.objects.filter(public_user=public_user, logout_time__isnull=True).update(last_seen=now)
    else:
        close_public_user_activity(public_user)
        PublicUserActivity.objects.create(public_user=public_user, login_time=now, last_seen=now)
    payload = serialize_public_user(public_user)
    payload['public_session'] = signing.dumps({'id': public_user.pk, 'credential': salted_hmac('public-session', public_user.password).hexdigest()}, salt='public-session')
    return Response({'success': True, 'data': payload})


@api_view(['POST'])
@permission_classes([AllowAny])
def public_user_logout(request):
    username = str(request.data.get('username', '')).strip().lower()
    public_user = PublicUser.objects.filter(Q(username__iexact=username) | Q(email__iexact=username)).first()
    if public_user:
        close_public_user_activity(public_user)
    return Response({'success': True})


@api_view(['POST'])
@permission_classes([AllowAny])
def submit_practice_quiz(request, quiz_id):
    """Score a public practice quiz without requiring student authentication."""
    CHALLENGE_SOURCE_PREFIX = 'admin-daily:challenge:'
    try:
        quiz = Quiz.objects.get(id=quiz_id, batch__isnull=True, quiz_scope='admin_global', is_published=True)
    except Quiz.DoesNotExist:
        return Response({'error': 'Practice quiz not found'}, status=404)
    if quiz.external_source_key:
        return Response({'error': 'Practice quiz not found'}, status=404)

    student, session_public_user, usernames = _practice_learner(request)
    allowed_audiences = ('students', 'both') if student else ('public_users', 'both')
    if quiz.audience not in allowed_audiences:
        return Response({'error': 'Practice quiz not found'}, status=404)

    is_sheet_challenge = (quiz.external_source_key or '').startswith(CHALLENGE_SOURCE_PREFIX)
    if is_sheet_challenge:
        if not student and not session_public_user:
            return Response({'error': 'Sign in to attend skillset challenges.'}, status=403)
        challenge_number = int(quiz.external_source_key[len(CHALLENGE_SOURCE_PREFIX):])

    answers_data = request.data.get('answers', {})
    questions = quiz.questions.all()
    if is_sheet_challenge:
        try:
            attempt = signing.loads(
                str(request.data.get('practice_token') or ''),
                salt='sheet-practice-attempt', max_age=7 * 86400,
            )
            ids = attempt['questions']
            if attempt['quiz'] != quiz.pk or attempt['version'] != quiz.external_source_hash or len(ids) != quiz.total_questions or len(ids) != len(set(ids)):
                raise ValueError('Invalid practice set')
            questions = quiz.questions.filter(pk__in=ids)
            if questions.count() != len(ids):
                raise ValueError('Practice set has changed')
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            return Response({'error': 'This practice set expired. Start a new one to continue.'}, status=400)
    total_marks = sum(q.marks for q in questions) or questions.count()
    score = 0
    correct_count = 0
    attempted_count = 0

    for question in questions:
        selected = str(answers_data.get(str(question.id), '')).strip().upper()
        if selected:
            attempted_count += 1
        if selected and selected == str(question.correct_answer).strip().upper():
            score += question.marks or 1
            correct_count += 1

    percentage = round((score / total_marks) * 100, 1) if total_marks else 0
    wrong_count = attempted_count - correct_count
    request_user = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
    username = (student.student_id if student else session_public_user.username) if is_sheet_challenge else str(request.data.get('username', '')).strip().lower()
    name = str(request.data.get('name', '')).strip()
    email = str(request.data.get('email', '')).strip().lower()
    mobile = str(request.data.get('mobile', '')).strip()

    if not username and request_user:
        username = request_user.username

    public_lookup = Q()
    for value in [username, email, mobile]:
        if value:
            public_lookup |= Q(username__iexact=value) | Q(email__iexact=value) | Q(mobile__iexact=value)
    public_user = session_public_user or (PublicUser.objects.filter(public_lookup).first() if public_lookup else None)

    if not username and public_user:
        username = public_user.username
    if not username and email:
        username = email
    if not username and mobile:
        username = mobile
    if not username and name:
        username = name.lower().replace(' ', '-')
    if not username:
        username = f"guest-{timezone.now().strftime('%Y%m%d%H%M%S%f')}"

    PublicPracticeResult.objects.create(
        public_user=public_user,
        username=username[:120],
        quiz_id=quiz.id,
        quiz_title=quiz.title,
        score=score,
        total_marks=total_marks,
        percentage=percentage,
        is_passed=percentage >= quiz.passing_marks,
        correct_count=correct_count,
        wrong_count=wrong_count,
        attempted_count=attempted_count,
        total_questions=questions.count(),
        completed_at=timezone.now(),
    )

    return Response({
        'score': score,
        'total_marks': total_marks,
        'percentage': percentage,
        'is_passed': percentage >= quiz.passing_marks,
        'correct_count': correct_count,
        'wrong_count': wrong_count,
        'attempted_count': attempted_count,
        'total_questions': questions.count(),
        'correct_answers': {str(question.id): question.correct_answer for question in questions},
        'explanations': {str(question.id): question.explanation or '' for question in questions},
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_public_users(request):
    if not can_view_public_users(request.user):
        return Response({'error': 'Admin or counselor access required.'}, status=status.HTTP_403_FORBIDDEN)

    tab = request.query_params.get('tab', 'users')
    public_user_id = request.query_params.get('public_user_id')
    if public_user_id:
        public_user = PublicUser.objects.filter(id=public_user_id).first()
        if not public_user:
            return Response({'error': 'Public user not found.'}, status=404)
        return Response({'data': serialize_public_user(public_user)})

    if tab == 'results':
        results = PublicPracticeResult.objects.select_related('public_user').order_by('-completed_at')
        return Response({'results': [{
            'id': result.id,
            'name': result.public_user.name if result.public_user else '',
            'email': result.public_user.email if result.public_user else '',
            'mobile': result.public_user.mobile if result.public_user else '',
            'username': result.username,
            'quiz_title': result.quiz_title,
            'score': result.score,
            'total_marks': result.total_marks,
            'percentage': result.percentage,
            'is_passed': result.is_passed,
            'correct_count': result.correct_count,
            'attempted_count': result.attempted_count,
            'total_questions': result.total_questions,
            'completed_at': result.completed_at,
        } for result in results]})

    if tab == 'logins':
        activities = PublicUserActivity.objects.select_related('public_user').order_by('-login_time')
        return Response({'results': [{
            'id': activity.id,
            'name': activity.public_user.name,
            'username': activity.public_user.username,
            'email': activity.public_user.email,
            'login_time': activity.login_time,
            'logout_time': activity.logout_time,
            'last_seen': activity.last_seen,
        } for activity in activities]})

    users = PublicUser.objects.all().order_by('-created_at')
    branch_filter = str(request.query_params.get('branch', '')).strip().lower()
    counselor_filter = str(request.query_params.get('counselor', '')).strip()
    if not is_admin_user(request.user):
        try:
            employee = Employee.objects.get(user=request.user)
            users = users.filter(branch__iexact=str(employee.branch or '').strip())
        except Employee.DoesNotExist:
            users = users.none()
    elif branch_filter:
        users = users.filter(branch__iexact=branch_filter)

    counselor_qs = Employee.objects.filter(designation__iexact='counselor').order_by('first_name', 'last_name')
    if is_admin_user(request.user) and counselor_filter:
        counselor = counselor_qs.filter(id=counselor_filter).first()
        if counselor:
            users = users.filter(branch__iexact=str(counselor.branch or '').strip())

    date_from = parse_date(str(request.query_params.get('date_from', '')).strip())
    date_to = parse_date(str(request.query_params.get('date_to', '')).strip())
    interest_filter = str(request.query_params.get('interest', '')).strip()
    feedback_filter = str(request.query_params.get('feedback', '')).strip()
    source_filter = str(request.query_params.get('source', '')).strip().lower()
    if date_from:
        users = users.filter(follow_up_date__gte=date_from)
    if date_to:
        users = users.filter(follow_up_date__lte=date_to)
    if interest_filter:
        users = users.filter(area_of_interest__iexact=interest_filter)
    if feedback_filter:
        users = users.filter(follow_up_feedback=feedback_filter)
    if source_filter:
        users = users.filter(source=source_filter)
    counselor_map = {}
    counselors = []
    for counselor in counselor_qs:
        branch_key = str(counselor.branch or '').strip().lower()
        if not branch_key:
            continue
        counselor_name = f"{counselor.first_name} {counselor.last_name or ''}".strip()
        if counselor_name:
            counselor_map.setdefault(branch_key, []).append(counselor_name)
            counselors.append({
                'id': str(counselor.id),
                'label': counselor_name,
                'branch': str(counselor.branch or '').strip(),
            })

    all_serialized = [serialize_public_user(user) for user in users]
    for item in all_serialized:
        branch_key = str(item.get('branch') or '').strip().lower()
        item['counselled_by'] = ', '.join(counselor_map.get(branch_key, []))

    serialized = list(all_serialized)
    if tab == 'enrolled':
        serialized = [item for item in serialized if item.get('status') == 'enrolled']
        if branch_filter:
            serialized = [
                item for item in serialized
                if str(item.get('branch') or '').strip().lower() == branch_filter.lower()
            ]
    elif tab in ('walked_in', 'walked'):
        # A follow-up is still a walked-in lead. Keep it on this tab so the
        # counselor can see and update the entire lead history in one place.
        visible_statuses = {'walked_in', 'follow_up'}
        serialized = [item for item in serialized if item.get('status') in visible_statuses]
    elif tab in ('follow_up', 'followup'):
        serialized = [item for item in serialized if item.get('status') == 'follow_up']
    else:
        serialized = [item for item in serialized if item.get('status') == 'new']

    counts = {
        'users': 0,
        'enrolled': 0,
        'walked_in': 0,
        'follow_up': 0,
    }
    branch_map = {}
    for item in all_serialized:
        item_status = item.get('status')
        branch = str(item.get('branch') or '').strip()
        if branch:
            branch_map[branch.lower()] = branch
        if item_status == 'enrolled':
            counts['enrolled'] += 1
        elif item_status in {'walked_in', 'follow_up'}:
            counts['walked_in'] += 1
        else:
            counts['users'] += 1

    admin_view = is_admin_user(request.user)
    branches = []
    for branch in sorted(branch_map.values(), key=lambda value: value.lower()):
        branches.append({
            'id': branch,
            'label': branch,
        })

    batches = []
    if tab == 'enrolled':
        seen_batches = set()
        for item in all_serialized:
            if item.get('status') != 'enrolled' or not item.get('batch_id'):
                continue
            if item['batch_id'] in seen_batches:
                continue
            seen_batches.add(item['batch_id'])
            batches.append({
                'id': item['batch_id'],
                'label': item.get('batch_code') or item.get('batch_number') or f"Batch {item['batch_id']}",
            })

    interests = sorted({item.get('area_of_interest', '').strip() for item in all_serialized if item.get('area_of_interest', '').strip()}, key=str.lower)
    return Response({
        'results': serialized,
        'batches': batches,
        'branches': branches,
        'counselors': counselors if admin_view else [],
        'interests': interests,
        'counts': counts,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_public_user_status(request, pk):
    if not can_view_public_users(request.user):
        return Response({'error': 'Admin or counselor access required.'}, status=status.HTTP_403_FORBIDDEN)

    # Administrators have report-only access to public users. Lead actions
    # belong to the counselor of the selected branch.
    employee = Employee.objects.filter(user=request.user).first()
    if not employee or str(employee.designation or '').lower() != 'counselor':
        return Response({'error': 'Only counselors can update public user records.'}, status=403)

    public_user = PublicUser.objects.filter(pk=pk).first()
    if not public_user:
        return Response({'error': 'Public user not found.'}, status=404)

    if str(employee.branch or '').strip().lower() != str(public_user.branch or '').strip().lower():
        return Response({'error': 'You can update public users from your branch only.'}, status=403)

    has_status = 'status' in request.data
    next_status = str(request.data.get('status', '')).strip() if has_status else ''
    if has_status and next_status not in {'new', 'walked_in', 'follow_up'}:
        return Response({'error': 'Invalid public user status.'}, status=400)

    update_fields = ['updated_at']
    if has_status:
        public_user.status = next_status
        public_user.status_updated_at = timezone.now()
        update_fields.extend(['status', 'status_updated_at'])
    if 'remark' in request.data:
        public_user.remark = str(request.data.get('remark', '')).strip()
        update_fields.append('remark')
    if 'area_of_interest' in request.data:
        public_user.area_of_interest = str(request.data.get('area_of_interest', '')).strip()
        update_fields.append('area_of_interest')
    if next_status == 'follow_up':
        feedback = str(request.data.get('follow_up_feedback', '')).strip()
        date_value = str(request.data.get('follow_up_date', '')).strip()
        allowed_feedback = {choice[0] for choice in PublicUser.FOLLOW_UP_FEEDBACK_CHOICES}
        if feedback not in allowed_feedback:
            return Response({'error': 'Please choose a valid feedback.'}, status=400)
        follow_up_date = parse_date(date_value) if date_value else None
        if date_value and not follow_up_date:
            return Response({'error': 'Please choose a valid follow-up date.'}, status=400)
        if follow_up_date and follow_up_date < timezone.localdate():
            return Response({'error': 'Previous dates cannot be selected.'}, status=400)
        public_user.follow_up_feedback = feedback
        public_user.follow_up_date = follow_up_date
        public_user.follow_up_created_at = timezone.now()
        update_fields.extend([
            'follow_up_feedback', 'follow_up_date',
            'follow_up_created_at',
        ])
    if update_fields == ['updated_at']:
        return Response({'error': 'No public user changes provided.'}, status=400)

    public_user.save(update_fields=update_fields)
    return Response({'success': True, 'data': serialize_public_user(public_user)})


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def admin_public_user_delete(request, pk):
    """Remove an unprocessed public registration only."""
    if not can_view_public_users(request.user):
        return Response({'error': 'Admin or counselor access required.'}, status=status.HTTP_403_FORBIDDEN)

    public_user = PublicUser.objects.filter(pk=pk).first()
    if not public_user:
        return Response({'error': 'Public user not found.'}, status=status.HTTP_404_NOT_FOUND)
    if public_user.status != 'new':
        return Response({'error': 'Only new public user registrations can be deleted.'}, status=status.HTTP_400_BAD_REQUEST)

    employee = Employee.objects.filter(user=request.user).first()
    if not is_admin_user(request.user):
        if not employee or str(employee.designation or '').lower() != 'counselor':
            return Response({'error': 'Only counselors can delete public user records.'}, status=status.HTTP_403_FORBIDDEN)
        if str(employee.branch or '').strip().lower() != str(public_user.branch or '').strip().lower():
            return Response({'error': 'You can delete public users from your branch only.'}, status=status.HTTP_403_FORBIDDEN)

    public_user.delete()
    return Response({'success': True, 'message': 'Public user deleted successfully.'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def staff_quiz_results(request):
    include_public_results = is_admin_user(request.user) or request.user.is_superuser or request.user.is_staff
    attempts = QuizAttempt.objects.filter(
        is_completed=True,
        quiz__quiz_scope='admin_global' if include_public_results else 'staff_batch',
    )

    if include_public_results:
        attempts = attempts.filter(quiz__external_source_key__isnull=True)
    else:
        try:
            emp = Employee.objects.get(user=request.user)
            active_batch_ids = Batches.objects.filter(
                Q(faculty=emp) | Q(trainer_assignments__trainer=emp)
            ).values_list('id', flat=True)
            history_batch_ids = _reassignment_history_batches_for_trainer(emp).values_list('id', flat=True)
            visible_batch_ids = set(list(active_batch_ids) + list(history_batch_ids))
            attempts = attempts.filter(
                Q(quiz__created_by=emp) |
                Q(quiz__assigned_batches__id__in=visible_batch_ids) |
                Q(quiz__batch_id__in=visible_batch_ids)
            ).distinct()
        except Employee.DoesNotExist:
            return Response({'results': []})

    batch_id = request.query_params.get('batch_id') or request.query_params.get('batch')
    if batch_id:
        attempts = attempts.filter(
            Q(quiz__assigned_batches__id=batch_id) | Q(quiz__batch_id=batch_id)
        ).distinct()

    attempts = attempts.select_related('student', 'quiz', 'quiz__batch').order_by('-submitted_at')

    data = []
    for attempt in attempts:
        batch = attempt.quiz.batch or attempt.quiz.assigned_batches.first()
        data.append({
            'id': attempt.id,
            'student_name': f"{attempt.student.first_name} {attempt.student.last_name or ''}".strip(),
            'student_id': attempt.student.student_id,
            'quiz_title': attempt.quiz.title,
            'score': attempt.score,
            'total_marks': attempt.quiz.total_marks,
            'total_questions': attempt.total_questions or attempt.quiz.total_questions,
            'percentage': attempt.percentage,
            'passing_marks': attempt.quiz.passing_marks,
            'is_passed': attempt.is_passed,
            'submitted_at': attempt.submitted_at,
            'batch_id': batch.id if batch else None,
            'batch_number': batch.batch_number if batch else None,
            'batch_code': batch.batch_code if batch else None,
        })

    public_data = []

    if include_public_results and not batch_id:
        admin_quiz_ids = Quiz.objects.filter(quiz_scope='admin_global', external_source_key__isnull=True).values_list('id', flat=True)
        public_results = PublicPracticeResult.objects.filter(
            quiz_id__in=admin_quiz_ids,
        ).select_related('public_user').order_by('-completed_at')
        quiz_ids = [result.quiz_id for result in public_results if result.quiz_id]
        quiz_map = {quiz.id: quiz for quiz in Quiz.objects.filter(id__in=quiz_ids)}
        result_usernames = [result.username for result in public_results if result.username]
        student_map = {}
        employee_map = {}
        if result_usernames:
            students = Students.objects.select_related('user').filter(
                Q(student_id__in=result_usernames) |
                Q(email__in=result_usernames) |
                Q(user__username__in=result_usernames)
            )
            student_map = {
                key.lower(): student
                for student in students
                for key in [student.student_id, student.email, student.user.username if student.user else '']
                if key
            }
            employees = Employee.objects.select_related('user').filter(
                Q(email__in=result_usernames) |
                Q(user__username__in=result_usernames)
            )
            employee_map = {
                key.lower(): employee
                for employee in employees
                for key in [employee.email, employee.user.username if employee.user else '']
                if key
            }

        for result in public_results:
            quiz = quiz_map.get(result.quiz_id)
            public_user = result.public_user
            lookup_key = (result.username or '').lower()
            matched_student = student_map.get(lookup_key)
            matched_employee = employee_map.get(lookup_key)
            if matched_student:
                student_name = f"{matched_student.first_name} {matched_student.last_name or ''}".strip()
                student_id = matched_student.student_id
                audience = 'student'
                contact_email = matched_student.email or ''
                contact_mobile = matched_student.mobile_no or ''
            elif matched_employee:
                student_name = f"{matched_employee.first_name} {matched_employee.last_name or ''}".strip()
                student_id = matched_employee.staff_id or result.username
                audience = 'employee'
                contact_email = matched_employee.email or ''
                contact_mobile = matched_employee.mobile_no or ''
            elif public_user:
                student_name = public_user.name or result.username
                student_id = public_user.username
                audience = 'public'
                contact_email = public_user.email or ''
                contact_mobile = public_user.mobile or ''
            else:
                student_name = result.username
                student_id = result.username
                audience = 'public'
                contact_email = ''
                contact_mobile = ''
            public_data.append({
                'id': f'public-{result.id}',
                'source': 'public',
                'audience': audience,
                'name': public_user.name if public_user else student_name,
                'email': contact_email,
                'mobile': contact_mobile,
                'username': result.username,
                'student_name': student_name,
                'student_id': student_id,
                'quiz_title': result.quiz_title,
                'score': result.score,
                'total_marks': result.total_marks,
                'total_questions': result.total_questions,
                'percentage': result.percentage,
                'passing_marks': quiz.passing_marks if quiz else 50,
                'is_passed': result.is_passed,
                'submitted_at': result.completed_at,
                'batch_id': None,
                'batch_number': 'Skillset',
            })

        oldest_date = timezone.make_aware(datetime.min)
        public_data.sort(key=lambda item: item.get('submitted_at') or oldest_date, reverse=True)
    return Response({
        'results': data,
        'student_results': data,
        'public_results': public_data,
    })
        
# ------------------------------------------------------------------------------
# SESSIONS (UPDATED WORKING VERSION)
# ------------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def batch_sessions(request, batch_id):
    try:
        batch = Batches.objects.get(id=batch_id)
    except Batches.DoesNotExist:
        pass
    sessions = CourseSession.objects.filter(batch__id=batch_id).order_by('session_number')
    return Response(CourseSessionSerializer(sessions, many=True).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_sessions(request):
    try:
        student = Students.objects.get(user=request.user)
        batches = _student_learning_batches(student)
        accessible_batches = _student_accessible_batches(student)
        if not accessible_batches:
            return Response([])

        requested_course_id = request.query_params.get('course_id')
        requested_batch_id = request.query_params.get('batch_id')
        if requested_course_id:
            course_batches = _student_course_batches(student, requested_course_id)
            if not course_batches:
                return Response({'error': 'You are not assigned to this course.'}, status=403)
            raw_sessions = CourseSession.objects.filter(
                batch__in=course_batches
            ).select_related('completed_by').order_by('session_number', 'batch_id')
            by_number = {}
            for item in raw_sessions:
                current = by_number.get(item.session_number)
                # CourseSession is the single source of truth for the trainer
                # checkbox. DailySessionCompletion is only an activity audit.
                item_done = bool(item.staff_completed)
                current_done = bool(current and current.staff_completed)
                if current is None or (item_done and not current_done):
                    by_number[item.session_number] = item
            batch = course_batches[0]
            sessions = [by_number[key] for key in sorted(by_number)]
        elif requested_batch_id:
            batch = next((item for item in accessible_batches if str(item.id) == str(requested_batch_id)), None)
            if not batch:
                return Response({'error': 'You are not assigned to this batch.'}, status=403)
            sessions = CourseSession.objects.filter(batch=batch).select_related('completed_by').order_by('session_number')
        else:
            batch = student.assigned_batch if student.assigned_batch in batches else batches[0]
            sessions = CourseSession.objects.filter(batch=batch).select_related('completed_by').order_by('session_number')
        data = []
        sessions = list(sessions)
        session_ids = [session.id for session in sessions]
        progress_by_session = {
            item.session_id: item
            for item in Student_Session_Progress.objects.filter(
                student=student,
                session_id__in=session_ids,
            )
        }
        status_by_session = {
            item.session_id: item
            for item in StudentSessionStatus.objects.filter(
                student=student,
                session_id__in=session_ids,
            )
        }
        response_by_progress = {}
        for response in DoubtResponse.objects.filter(
            doubt_id__in=[item.id for item in progress_by_session.values()]
        ).order_by('doubt_id', '-created_at'):
            response_by_progress.setdefault(response.doubt_id, response)

        for session in sessions:
            progress = progress_by_session.get(session.id)
            status_obj = status_by_session.get(session.id)

            student_status = 'not_started'
            doubt_response = None
            has_response = False
            response_date = None

            # progress takes priority over status_obj
            if progress:
                student_status = progress.student_status
                latest_response = response_by_progress.get(progress.id)
                if latest_response:
                    has_response = True
                    doubt_response = latest_response.message
                    response_date = latest_response.created_at
            elif status_obj:
                student_status = status_obj.student_status

            # Trainer completion must only come from the trainer-owned session
            # record. A historical daily audit and a student confirmation must
            # never automatically tick a trainer session as complete.
            student_progress_staff_done = bool(session.staff_completed)

            # The trainer record controls the displayed state; reads must not
            # rewrite saved student progress or completion timestamps.
            if student_progress_staff_done:
                if student_status == 'not_started':
                    student_status = 'pending'

            data.append({
                'id': session.id,
                'session_number': session.session_number,
                'title': session.title,
                'topics': session.topics,
                'staff_completed': student_progress_staff_done,
                'student_status': student_status,
                'has_response': has_response,
                'doubt_response': doubt_response,
                'response_date': response_date,
                'student_confirmed_at': status_obj.student_confirmed_at if status_obj else None,
                'completed_date': session.completed_date,
                'completed_by_name': getattr(session.completed_by, 'first_name', None),
                'batch_id': batch.id,
                'batch_number': batch.batch_number,
                'batch_code': batch.batch_code,
            })

        return Response({'results': data, 'batch': BatchSerializer(batch, context={'request': request}).data})

    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_batches(request):
    try:
        student = Students.objects.get(user=request.user)
        results = []
        seen_batches = set()
        reassignment_records = list(ReassignedStudentRecord.objects.filter(student=student).select_related(
            'source_batch',
            'source_batch__course_name',
            'target_batch',
            'target_batch__course_name',
            'previous_trainer',
            'reassigned_trainer',
        ).order_by('-reassigned_at'))
        current_target_ids = {
            record.target_batch_id
            for record in reassignment_records
            if record.target_batch_id
        }
        previous_source_ids = {
            record.source_batch_id
            for record in reassignment_records
            if record.source_batch_id
        }

        completed_batch_ids = {
            batch.id for batch in _student_completed_enrollment_batches(student)
        }

        for batch in _student_learning_batches(student):
            if not batch or batch.id in seen_batches:
                continue
            if batch.id in previous_source_ids and batch.id not in current_target_ids and batch.id != student.assigned_batch_id:
                continue
            seen_batches.add(batch.id)
            data = BatchSerializer(batch, context={'request': request}).data
            total_sessions = CourseSession.objects.filter(batch=batch).count()
            completed_sessions = Student_Session_Progress.objects.filter(
                student=student,
                session__batch=batch,
                staff_completed=True,
            ).values('session_id').distinct().count()
            related_record = next((record for record in reassignment_records if record.target_batch_id == batch.id), None)
            is_completed_course = batch.id in completed_batch_ids
            data.update({
                'course_group': False,
                'course_id': batch.course_name_id,
                'course_name_display': batch.course_name.course_name if batch.course_name else data.get('course_name_display'),
                'batch_ids': [batch.id],
                'batch_count': 1,
                'total_sessions': total_sessions,
                'completed_sessions': completed_sessions,
                'progress_percentage': round((completed_sessions / total_sessions * 100) if total_sessions else 0, 1),
                'assignment_role': 'current',
                'trainer_status': 'Course Completed' if is_completed_course else 'Current Trainer',
                'assignment_status': 'Completed / Learning Access' if is_completed_course else 'Active / Current Assignment',
                'status': 'Completed' if is_completed_course else 'Active',
                'is_completed_course': is_completed_course,
                'is_current_assignment': not is_completed_course,
                'is_previous_assignment': False,
            })
            if related_record:
                previous_staff_completed_sessions = CourseSession.objects.filter(
                    batch=related_record.source_batch,
                    staff_completed=True,
                ).count()
                previous_staff_total_sessions = CourseSession.objects.filter(
                    batch=related_record.source_batch,
                ).count()
                data.update({
                    'trainer_status': 'Current Trainer',
                    'assignment_status': 'Reassigned / Previous Progress Retained',
                    'reassigned_at': related_record.reassigned_at,
                    'previous_batch_number': related_record.source_batch_number,
                    'previous_trainer_name': related_record.previous_trainer_name,
                    'reassigned_trainer_name': related_record.reassigned_trainer_name,
                    'previous_trainer_completed_sessions': previous_staff_completed_sessions,
                    'previous_trainer_total_sessions': previous_staff_total_sessions,
                })
            results.append(data)

        for record in reassignment_records:
            batch = record.source_batch
            # The receiving batch already represents this reassigned course.
            # Do not render a second historical batch card for the student.
            if record.target_batch_id:
                continue
            if not batch or batch.id in seen_batches:
                continue
            seen_batches.add(batch.id)
            total_sessions = CourseSession.objects.filter(batch=batch).count() or record.total_sessions
            completed_sessions = Student_Session_Progress.objects.filter(
                student=student,
                session__batch=batch,
                staff_completed=True,
            ).values('session_id').distinct().count() or record.completed_sessions
            data = BatchSerializer(batch, context={'request': request}).data
            data.update({
                'course_group': False,
                'course_id': batch.course_name_id,
                'course_name_display': batch.course_name.course_name if batch.course_name else record.course_name or data.get('course_name_display'),
                'batch_ids': [batch.id],
                'batch_count': 1,
                'total_sessions': total_sessions,
                'completed_sessions': completed_sessions,
                'progress_percentage': round((completed_sessions / total_sessions * 100) if total_sessions else record.completion_percentage or 0, 1),
                'assignment_role': 'previous',
                'trainer_status': 'Previous Trainer / Reassigned From',
                'assignment_status': 'Reassigned / Previous Assignment',
                'status': 'Reassigned',
                'is_current_assignment': False,
                'is_previous_assignment': True,
                'reassigned_at': record.reassigned_at,
                'target_batch_number': record.target_batch_number,
                'previous_trainer_name': record.previous_trainer_name,
                'reassigned_trainer_name': record.reassigned_trainer_name,
                'trainer_names': [record.previous_trainer_name] if record.previous_trainer_name else data.get('trainer_names', []),
                'faculty_name': record.previous_trainer_name or data.get('faculty_name'),
            })
            results.append(data)

        return Response({'results': results})
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)

        
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_batch_sessions_with_logsheet(request, batch_id):
    try:
        batch = Batches.objects.get(id=batch_id)
        emp = _get_employee_for_request(request)
        is_previous_trainer = bool(emp and _is_previous_trainer_for_batch(batch, emp) and not _is_batch_trainer(batch, emp))
        sessions = CourseSession.objects.filter(batch=batch).order_by('session_number')

        sessions_data = []
        for session in sessions:
            session_dict = CourseSessionSerializer(session).data

            # Do not treat the historical daily audit as a completion switch.
            # Only the explicit trainer action updates CourseSession.
            session_dict['staff_completed'] = bool(session.staff_completed)

            sessions_data.append(session_dict)

        # Completion actions are allowed only after each individual student
        # confirms every session. Keep this server-calculated so the UI cannot
        # enable a reassignment/completion action for an incomplete student.
        total_sessions = sessions.count()
        student_completion = []
        for student in active_students_for_batch(batch).order_by('first_name', 'last_name'):
            completed_sessions = Student_Session_Progress.objects.filter(
                student=student,
                session__batch=batch,
            ).filter(
                Q(completed=True) | Q(student_status='completed')
            ).values('session_id').distinct().count()
            student_completion.append({
                'student_id': student.id,
                'completed_sessions': completed_sessions,
                'total_sessions': total_sessions,
                'eligible_for_final_action': bool(total_sessions and completed_sessions >= total_sessions),
            })

        return Response({
            'batch': BatchSerializer(batch).data,
            'access': 'previous' if is_previous_trainer else 'active',
            'can_update_logsheet': not is_previous_trainer,
            'logsheet_url': (
                batch.course_name.course_logsheet.url
                if batch.course_name and batch.course_name.course_logsheet
                else batch.course_logsheet.url if batch.course_logsheet else None
            ),
            'sessions': sessions_data,
            'student_completion': student_completion,
        })
    except Batches.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def staff_mark_session_complete(request, session_id):
    """Staff marks a session as completed - creates pending status for students"""
    try:
        emp = Employee.objects.get(user=request.user)
        session = CourseSession.objects.get(id=session_id)

        if not _is_batch_trainer(session.batch, emp):
            return Response({'error': 'You are not assigned to this batch.'}, status=403)
        if not _has_active_batch_control(session.batch, emp):
            return Response({'error': 'This batch was reassigned. Previous trainers can view history but cannot update logsheet progress.'}, status=403)

        with transaction.atomic():
            targets = _complete_batch_session(session, emp, request.user)
        source_session = next((target for target in targets if target.pk == session.pk), session)
        notified_students = sum(
            active_students_for_batch(target.batch).count()
            for target in targets
        )

        return Response({
            'success': True,
            'message': (
                f'Session {session.session_number} marked complete in this batch. '
                f'{notified_students} students notified.'
            ),
            'session': CourseSessionSerializer(source_session).data,
            'shared_batch_ids': [target.batch_id for target in targets],
        })
    except (Employee.DoesNotExist, CourseSession.DoesNotExist):
        return Response({'error': 'Not found'}, status=404)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def staff_unmark_session(request, session_id):
    from .models import BatchSessionProgress

    try:
        emp = Employee.objects.get(user=request.user)
        session = CourseSession.objects.get(id=session_id)
        if not _has_active_batch_control(session.batch, emp):
            return Response({'error': 'This batch was reassigned. Previous trainers can view history but cannot update logsheet progress.'}, status=403)
        with transaction.atomic():
            batch_ids = {session.batch_id}
            targets = CourseSession.objects.select_for_update().filter(pk=session.pk)
            ids = list(targets.values_list('pk', flat=True))
            targets.update(staff_completed=False, completed_date=None, completed_by=None)
            DailySessionCompletion.objects.filter(session_id__in=ids).update(completed=False, completed_at=None)
            StudentSessionStatus.objects.filter(session_id__in=ids).update(
                staff_completed=False, staff_completed_at=None,
                student_status='pending', student_confirmed_at=None,
            )
            Student_Session_Progress.objects.filter(session_id__in=ids).update(
                staff_completed=False, staff_completed_at=None,
                completed=False, completed_date=None,
                student_status='not_started', student_confirmed_at=None,
            )
            for progress in BatchSessionProgress.objects.filter(batch_id__in=batch_ids):
                progress.update_progress()
            session.refresh_from_db()
        return Response({
            'success': True,
            'message': 'Session unmarked.',
            'session': CourseSessionSerializer(session).data,
        })
    except CourseSession.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)



@api_view(['POST'])
@permission_classes([IsAuthenticated])
def student_mark_completed(request):
    try:
        student = Students.objects.get(user=request.user)
        session = CourseSession.objects.get(id=request.data.get('session_id'))
        enrolled_batch_ids = {batch.id for batch in _student_enrolled_batches(student)}
        if session.batch_id not in enrolled_batch_ids:
            return Response({'error': 'You are not assigned to this session batch.'}, status=403)

        # Update StudentSessionStatus
        status_obj, _ = StudentSessionStatus.objects.get_or_create(
            student=student, session=session
        )
        
        progress, _ = Student_Session_Progress.objects.get_or_create(
            student=student, session=session
        )
        trainer_completed = session.staff_completed
        if not trainer_completed:
            return Response({'error': 'Trainer has not completed this session yet.'}, status=400)

        # Mark as completed by student
        status_obj.staff_completed = True
        status_obj.staff_completed_at = status_obj.staff_completed_at or progress.staff_completed_at or session.completed_date or timezone.now()
        status_obj.student_status = 'completed'
        status_obj.student_confirmed_at = status_obj.student_confirmed_at or timezone.now()
        status_obj.save()

        # Update Student_Session_Progress
        progress.staff_completed = True
        progress.staff_completed_at = progress.staff_completed_at or status_obj.staff_completed_at or session.completed_date or timezone.now()
        progress.completed = True
        progress.completed_date = progress.completed_date or timezone.now()
        progress.student_status = 'completed'
        progress.student_confirmed_at = progress.student_confirmed_at or status_obj.student_confirmed_at
        progress.save()

        # ========== CHECK IF ALL SESSIONS ARE COMPLETED ==========
        total_sessions = CourseSession.objects.filter(batch=session.batch).count()
        completed_sessions = Student_Session_Progress.objects.filter(
            student=student,
            session__batch=session.batch,
            completed=True
        ).count()

        is_course_completed = (total_sessions > 0 and completed_sessions == total_sessions)

        if is_course_completed:
            return Response({
                'success': True, 
                'message': 'All sessions confirmed. Your mentor will complete or request reassignment.',
                'course_completed': True
            })
        
        return Response({
            'success': True, 
            'message': 'Session marked as completed!',
            'course_completed': False
        })
    
    except (Students.DoesNotExist, CourseSession.DoesNotExist):
        return Response({'error': 'Not found'}, status=404)
    except Exception as e:
        print(f"Error in student_mark_completed: {e}")
        import traceback
        traceback.print_exc()
        return Response({'error': str(e)}, status=400)
    
    
    
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def student_raise_doubt(request):
    try:
        student = Students.objects.get(user=request.user)
        session = CourseSession.objects.get(id=request.data.get('session_id'))
        doubt_text = request.data.get('doubt_text', '').strip()

        if not doubt_text:
            return Response({'error': 'Please describe your doubt.'}, status=400)

        status_obj, _ = StudentSessionStatus.objects.get_or_create(
            student=student, session=session
        )
        status_obj.status = 'doubt'
        status_obj.save()

        progress, _ = Student_Session_Progress.objects.get_or_create(
            student=student, session=session
        )
        progress.has_doubt = True
        progress.doubt_description = doubt_text
        progress.doubt_raised_at = timezone.now()
        progress.doubt_resolved = False
        progress.student_status = 'doubt'
        progress.save()

        emp = session.batch.faculty
        if emp and emp.user:
            SessionNotification.objects.create(
                session=session,
                from_user=request.user,
                to_user=emp.user,
                notification_type='doubt_raised',
                message=f"{student.first_name} {student.last_name or ''} raised a doubt on Session {session.session_number}: '{session.title}'. Doubt: {doubt_text}",
                title=f"Doubt Raised — Session {session.session_number}",
                requires_action=True
            )

        return Response({'success': True, 'message': 'Doubt raised. Your trainer has been notified.'})
    
    except (Students.DoesNotExist, CourseSession.DoesNotExist):
        return Response({'error': 'Not found'}, status=404)



@api_view(['POST'])
@permission_classes([IsAuthenticated])
def staff_reply_doubt(request, progress_id):
    try:
        emp = Employee.objects.get(user=request.user)
        progress = Student_Session_Progress.objects.get(id=progress_id)
        reply_text = request.data.get('reply', '').strip()

        if not reply_text:
            return Response({'error': 'Reply cannot be empty.'}, status=400)

        # Create doubt response
        doubt_response = DoubtResponse.objects.create(
            doubt=progress,
            staff=emp,
            message=reply_text
        )
        
        print(f"? Doubt response saved with ID: {doubt_response.id}")

        # CRITICAL: Update progress - mark doubt as resolved
        progress.doubt_resolved = True
        progress.doubt_resolved_at = timezone.now()
        # IMPORTANT: Change status to 'pending' so student sees the response
        # DO NOT set completed = True
        # DO NOT set student_status = 'completed'
        progress.student_status = 'pending'  # ? This should be 'pending', NOT 'completed'
        progress.save()

        # Update StudentSessionStatus
        status_obj, _ = StudentSessionStatus.objects.get_or_create(
            student=progress.student, 
            session=progress.session
        )
        status_obj.student_status = 'pending'  # ? This should be 'pending'
        status_obj.save()

        # Send notification to student
        if progress.student.user:
            notification = SessionNotification.objects.create(
                session=progress.session,
                from_user=request.user,
                to_user=progress.student.user,
                notification_type='doubt_resolved',
                title=f"Doubt Resolved - Session {progress.session.session_number}",
                message=f"Your doubt has been answered: {reply_text}\n\nPlease review and click 'Mark as Completed'.",
                requires_action=True,
                is_read=False
            )
            queue_student_push(
                [progress.student.user_id], 'Doubt resolved',
                f'Your trainer answered your doubt for Session {progress.session.session_number}. Review the reply in Student Desk.',
                '/studentdesk',
            )
            print(f"? Notification sent to student: {notification.id}")

        return Response({
            'success': True, 
            'message': 'Reply sent. Student must manually click Mark as Completed.'
        })
        
    except Employee.DoesNotExist:
        return Response({'error': 'Staff not found'}, status=404)
    except Student_Session_Progress.DoesNotExist:
        return Response({'error': 'Doubt not found'}, status=404)
    except Exception as e:
        print(f"Error in staff_reply_doubt: {e}")
        import traceback
        traceback.print_exc()
        return Response({'error': str(e)}, status=500)
    

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_staff_doubts_detail(request):
    try:
        emp = Employee.objects.get(user=request.user)
        my_batches = Batches.objects.filter(faculty=emp)
        doubts = Student_Session_Progress.objects.filter(
            session__batch__in=my_batches,
            has_doubt=True
        ).select_related('student', 'session').order_by('-doubt_raised_at')

        data = []
        for d in doubts:
            replies = DoubtResponse.objects.filter(doubt=d).values('message', 'created_at', 'staff__first_name')
            data.append({
                'id': d.id,
                'student_name': f"{d.student.first_name} {d.student.last_name or ''}",
                'student_id': d.student.student_id,
                'session_number': d.session.session_number,
                'session_title': d.session.title,
                'doubt_text': d.doubt_description,
                'raised_at': d.doubt_raised_at.strftime('%d %b %Y, %H:%M') if d.doubt_raised_at else '',
                'is_resolved': d.doubt_resolved,
                'replies': list(replies),
            })
        return Response(data)
    except Employee.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def student_push_token(request):
    from .models import PracticePushDelivery, PublicPushToken, StudentPushToken

    if not Students.objects.filter(user=request.user).exists():
        return Response({'error': 'Enrolled student account required.'}, status=403)
    token = str(request.data.get('token') or '').strip()
    if not EXPO_TOKEN_RE.fullmatch(token):
        return Response({'error': 'Invalid Expo push token.'}, status=400)
    if request.method == 'DELETE':
        StudentPushToken.objects.filter(user=request.user, token=token).delete()
        return Response(status=204)
    platform = str(request.data.get('platform') or '')
    if platform not in ('android', 'ios'):
        return Response({'error': 'Invalid device platform.'}, status=400)
    previous_student = StudentPushToken.objects.filter(token=token).first()
    previous_public = PublicPushToken.objects.filter(token=token).first()
    if (previous_student and previous_student.user_id != request.user.id) or previous_public:
        PracticePushDelivery.objects.filter(token=token).delete()
    StudentPushToken.objects.update_or_create(
        token=token, defaults={'user': request.user, 'platform': platform},
    )
    PublicPushToken.objects.filter(token=token).delete()
    if request.data.get('welcome_on_login') is True:
        queue_student_push([request.user.id], 'Welcome to IIE Pulse',
                           'Welcome back! Your learning journey continues here.', '/welcome')
    return Response({'registered': True})


@api_view(['POST', 'DELETE'])
@permission_classes([AllowAny])
def public_push_token(request):
    from .models import PracticePushDelivery, PublicPushToken, StudentPushToken

    try:
        proof = signing.loads(str(request.data.get('public_session') or ''), salt='public-session', max_age=30 * 86400)
        public_user = PublicUser.objects.get(pk=proof.get('id'))
        expected = salted_hmac('public-session', public_user.password).hexdigest()
        if proof.get('credential') != expected or public_user.enrolled_student_id:
            raise ValueError('Invalid public session')
    except (signing.BadSignature, PublicUser.DoesNotExist, ValueError, AttributeError, TypeError):
        return Response({'error': 'A valid public session is required.'}, status=403)

    token = str(request.data.get('token') or '').strip()
    if not EXPO_TOKEN_RE.fullmatch(token):
        return Response({'error': 'Invalid Expo push token.'}, status=400)
    if request.method == 'DELETE':
        PublicPushToken.objects.filter(public_user=public_user, token=token).delete()
        return Response(status=204)
    platform = str(request.data.get('platform') or '')
    if platform not in ('android', 'ios'):
        return Response({'error': 'Invalid device platform.'}, status=400)
    previous_public = PublicPushToken.objects.filter(token=token).first()
    previous_student = StudentPushToken.objects.filter(token=token).first()
    if (previous_public and previous_public.public_user_id != public_user.id) or previous_student:
        PracticePushDelivery.objects.filter(token=token).delete()
    PublicPushToken.objects.update_or_create(
        token=token, defaults={'public_user': public_user, 'platform': platform},
    )
    StudentPushToken.objects.filter(token=token).delete()
    if request.data.get('welcome_on_login') is True:
        queue_public_push([public_user.id], 'Welcome to IIE Pulse',
                          'Welcome back! Explore skillset practice, events, and updates.',
                          '/welcome')
    return Response({'registered': True})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_student_notifications(request):
    try:
        sync_key = 'notifications_long_absence_sync'
        if not cache.get(sync_key):
            _sync_long_absence_notifications()
            cache.set(sync_key, True, 300)
        notifs = SessionNotification.objects.filter(to_user=request.user)
        employee = Employee.objects.filter(user=request.user).first()
        if employee:
            notifs = notifs.exclude(notification_type='session_completed')
        notifs = notifs.order_by('-created_at')[:50]
        data = []
        for n in notifs:
            message = n.message
            if n.notification_type == 'batch_duration_exceeded':
                batch = _batch_from_duration_notification(n)
                if batch:
                    message = _batch_duration_exceeded_message(batch, batch.faculty)
                    if n.message != message:
                        n.message = message
                        n.save(update_fields=['message'])
            data.append({
                'id': n.id,
                'type': n.notification_type,
                'title': n.title or '',
                'message': message,
                'is_read': n.is_read,
                'requires_action': n.requires_action,
                'created_at': n.created_at.strftime('%d %b %Y, %H:%M'),
                'session_id': n.session.id if n.session else None,
                'action_url': _notification_action_url(n, request.user),
            })
        return Response(data)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_notification_read(request, notif_id):
    try:
        notif = SessionNotification.objects.get(id=notif_id, to_user=request.user)
        notif.is_read = True
        notif.save()
        return Response({'success': True})
    except SessionNotification.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_all_notifications_read(request):
    updated = SessionNotification.objects.filter(to_user=request.user, is_read=False).update(is_read=True)
    return Response({'success': True, 'updated': updated})


# -- COMPLETED STUDENTS --------------------------------------------------------

class CompletedStudentListView(generics.ListAPIView):
    queryset = CompletedStudent.objects.all().order_by('-completion_date')
    serializer_class = CompletedStudentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset().filter(completion_type='full')
        user = self.request.user

        normalize_param = lambda value: re.sub(r'\s+', ' ', value or '').strip().lower()
        branch_param = normalize_param(self.request.query_params.get('branch', ''))
        batch_param = normalize_param(self.request.query_params.get('batch', ''))
        course_param = normalize_param(self.request.query_params.get('course', ''))
        search_param = self.request.query_params.get('search', '').strip()
        date_from = parse_date(self.request.query_params.get('dateFrom') or self.request.query_params.get('date_from') or '')
        date_to = parse_date(self.request.query_params.get('dateTo') or self.request.query_params.get('date_to') or '')

        if branch_param:
            qs = qs.annotate(_branch_norm=Lower(Trim('branch'))).filter(_branch_norm=branch_param)
        if batch_param:
            qs = qs.annotate(_batch_norm=Lower(Trim('batch_number'))).filter(_batch_norm=batch_param)
        if course_param:
            qs = qs.annotate(
                _course_name_norm=Lower(Trim('course_name')),
                _course_norm=Lower(Trim('course')),
            ).filter(Q(_course_name_norm=course_param) | Q(_course_norm=course_param))
        if date_from:
            qs = qs.filter(completion_date__date__gte=date_from)
        if date_to:
            qs = qs.filter(completion_date__date__lte=date_to)
        if search_param:
            qs = qs.filter(
                Q(first_name__icontains=search_param) |
                Q(last_name__icontains=search_param) |
                Q(student_id__icontains=search_param) |
                Q(course_name__icontains=search_param) |
                Q(course__icontains=search_param) |
                Q(batch_number__icontains=search_param) |
                Q(branch__icontains=search_param) |
                Q(faculty_name__icontains=search_param)
            )

        if user.is_superuser or user.is_staff:
            return counselor_ready_completed_students(qs)

        emp = Employee.objects.filter(user=user).first()
        if emp and emp.designation.lower() == 'counselor':
            if emp.branch:
                return counselor_ready_completed_students(qs).annotate(_counselor_branch_norm=Lower(Trim('branch'))).filter(
                    _counselor_branch_norm=normalize_param(emp.branch)
                )
            return qs.none()
        if emp:
            staff_completed_ids = completed_students_for_staff(emp).values_list('id', flat=True)
            return qs.filter(id__in=staff_completed_ids).distinct()

        student = Students.objects.filter(user=user).first()
        if student:
            return qs.filter(original_student_id=student.student_id)

        return qs.none()

    def list(self, request, *args, **kwargs):
        try:
            queryset = self.filter_queryset(self.get_queryset())
            page = self.paginate_queryset(queryset)
            completed_rows = list(page if page is not None else queryset)

            numeric_original_ids = []
            student_codes = []
            for row in completed_rows:
                original_id = str(row.original_student_id or '').strip()
                if original_id.isdigit():
                    numeric_original_ids.append(int(original_id))
                if original_id:
                    student_codes.append(original_id)
                if row.student_id:
                    student_codes.append(str(row.student_id).strip())

            students = Students.objects.filter(
                Q(id__in=numeric_original_ids) | Q(student_id__in=student_codes)
            ).only('id', 'student_id')
            student_by_pk = {student.id: student for student in students}
            student_by_code = {student.student_id: student for student in students}

            student_ids = [student.id for student in students]
            attendance_by_student = {}
            if student_ids:
                attendance_qs = StudentAttendance.objects.filter(student_id__in=student_ids).select_related(
                    'batch',
                    'batch__course_name',
                ).only(
                    'student_id',
                    'batch_id',
                    'date',
                    'status',
                    'batch__course_name_id',
                    'batch__course_name__course_name',
                )
                for attendance in attendance_qs:
                    attendance_by_student.setdefault(attendance.student_id, []).append(attendance)

            for row in completed_rows:
                original_id = str(row.original_student_id or '').strip()
                student = student_by_pk.get(int(original_id)) if original_id.isdigit() else None
                student = student or student_by_code.get(original_id) or student_by_code.get(str(row.student_id or '').strip())
                row._original_student_db_id = student.id if student else None
                if not student:
                    continue

                records = attendance_by_student.get(student.id, [])
                course_name = re.sub(r'\s+', ' ', (row.course_name or row.course or '')).strip().lower()
                course_records = [
                    record for record in records
                    if record.batch and record.batch.course_name and
                    re.sub(r'\s+', ' ', record.batch.course_name.course_name or '').strip().lower() == course_name
                ] if course_name else []
                summary = _attendance_day_summary(course_records or records)
                row.attendance_percentage = summary['attendance_percentage']
                row._present_count = summary['present_count']
                row._total_attendance = summary['total_attendance']
                row._absent_count = summary['absent_count']

            serializer = self.get_serializer(completed_rows, many=True)
            data = serializer.data
            certificate_requests = CertificateGenerationRequest.objects.filter(
                completed_student_id__in=[row.id for row in completed_rows]
            ).select_related('counselor').in_bulk(field_name='completed_student_id')
            for row, payload in zip(completed_rows, data):
                payload['present_count'] = getattr(row, '_present_count', 0)
                payload['total_attendance'] = getattr(row, '_total_attendance', 0)
                payload['absent_count'] = getattr(row, '_absent_count', 0)
                certificate_request = certificate_requests.get(row.id)
                payload['certificate_request'] = ({
                    'id': certificate_request.id,
                    'requested_at': certificate_request.requested_at,
                    'processed_at': certificate_request.processed_at,
                    'counselor_name': certificate_request.counselor.first_name,
                } if certificate_request else None)
            if page is not None:
                return self.get_paginated_response(data)
            return Response(data)
        except Exception as e:
            logger.exception("Unhandled exception in CompletedStudentListView.list")
            return Response({
                'error': 'Completed students retrieval failed',
                'details': str(e),
                'view': 'CompletedStudentListView.list'
            }, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def completed_students_pdf(request):
    qs = CompletedStudentListView()
    qs.request = request
    students_qs = qs.get_queryset()

    normalize_param = lambda value: re.sub(r'\s+', ' ', value or '').strip().lower()
    branch = normalize_param(request.query_params.get('branch'))
    batch = normalize_param(request.query_params.get('batch'))
    course = normalize_param(request.query_params.get('course'))
    trainer = request.query_params.get('trainer')
    search = request.query_params.get('search')
    date_from = parse_date(request.query_params.get('dateFrom') or request.query_params.get('date_from') or '')
    date_to = parse_date(request.query_params.get('dateTo') or request.query_params.get('date_to') or '')

    if branch:
        students_qs = students_qs.annotate(_pdf_branch_norm=Lower(Trim('branch'))).filter(_pdf_branch_norm=branch)
    if batch:
        students_qs = students_qs.annotate(_pdf_batch_norm=Lower(Trim('batch_number'))).filter(_pdf_batch_norm=batch)
    if course:
        students_qs = students_qs.annotate(
            _pdf_course_name_norm=Lower(Trim('course_name')),
            _pdf_course_norm=Lower(Trim('course')),
        ).filter(Q(_pdf_course_name_norm=course) | Q(_pdf_course_norm=course))
    if trainer:
        students_qs = students_qs.filter(Q(faculty_name__iexact=trainer) | Q(graduated_from_trainer__first_name__icontains=trainer) | Q(graduated_from_trainer__last_name__icontains=trainer))
    if date_from:
        students_qs = students_qs.filter(completion_date__date__gte=date_from)
    if date_to:
        students_qs = students_qs.filter(completion_date__date__lte=date_to)
    if search:
        students_qs = students_qs.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(student_id__icontains=search) |
            Q(course_name__icontains=search) |
            Q(course__icontains=search) |
            Q(batch_number__icontains=search) |
            Q(branch__icontains=search) |
            Q(faculty_name__icontains=search)
        )

    rows = []
    for item in students_qs.order_by('-completion_date'):
        rows.append({
            'student': f"{item.first_name} {item.last_name or ''}".strip(),
            'student_id': item.student_id,
            'branch': item.branch,
            'batch': item.batch_number,
            'course': item.course_name or item.course,
            'trainer': item.faculty_name,
            'sessions': f"{item.completed_sessions_count}/{item.total_sessions_count}",
            'completion_date': item.completion_date,
            'attendance': f"{item.attendance_percentage}%",
            'avg_score': f"{item.average_test_score}%",
        })

    return build_monitoring_pdf_response(
        'IIE Completed Students',
        'Completed students report',
        [
            ('Student', 'student'),
            ('Student ID', 'student_id'),
            ('Branch', 'branch'),
            ('Batch', 'batch'),
            ('Course', 'course'),
            ('Trainer', 'trainer'),
            ('Sessions', 'sessions'),
            ('Completed', 'completion_date'),
            ('Attendance', 'attendance'),
            ('Avg Score', 'avg_score'),
        ],
        rows,
        'completed_students_report.pdf',
    )


# -- COMPLETION REQUESTS -------------------------------------------------------

def _completed_student_defaults(student, trainer, completed_sessions, total_sessions, batch=None):
    # A student may study more than one course.  Always snapshot the exact
    # course batch being completed instead of the mutable primary assignment.
    batch = batch or student.assigned_batch
    attendance_summary = _attendance_summary_for_student(
        student,
        batch.course_name_id if batch and batch.course_name_id else None,
    )
    att_pct = attendance_summary['attendance_percentage']

    test_results_qs = TestResult.objects.filter(student=student)
    avg_score = round(
        sum(t.percentage for t in test_results_qs) / test_results_qs.count(), 1
    ) if test_results_qs.count() > 0 else 0

    trainer_name = f"{trainer.first_name} {trainer.last_name or ''}".strip() if trainer else 'N/A'

    return {
        'student_id': student.student_id,
        'email': student.email,
        'first_name': student.first_name,
        'last_name': student.last_name or '',
        'mobile_no': student.mobile_no,
        'date_of_birth': student.date_of_birth,
        'city': student.city,
        'state': student.state,
        'qualification': student.qualification,
        'course': batch.course_name.course_name if batch and batch.course_name else student.course,
        'gender': student.gender,
        'branch': student.branch,
        'batch_number': batch.batch_number if batch else 'N/A',
        'batch_id': str(batch.id) if batch else 'N/A',
        'batch_start_date': batch.start_date if batch else timezone.now().date(),
        'batch_end_date': batch.end_date if batch else timezone.now().date(),
        'faculty_name': trainer_name,
        'course_name': batch.course_name.course_name if batch and batch.course_name else student.course,
        'certificate_course': batch.course_name if batch and batch.course_name_id else None,
        'completed_sessions_count': completed_sessions,
        'total_sessions_count': total_sessions,
        'attendance_percentage': att_pct,
        'average_test_score': avg_score,
        'completion_type': 'full',
        'completion_percentage': 100,
    }


def _completed_student_lookup(student, batch):
    identity_filter = Q(original_student_id=str(student.id)) | Q(original_student_id=student.student_id)
    qs = CompletedStudent.objects.filter(completion_type='full').filter(identity_filter)
    if batch and batch.course_name:
        # Parallel batches share one course completion.  Match by course so a
        # second trainer/batch cannot create a duplicate certificate.
        course_name = batch.course_name.course_name
        return qs.filter(
            Q(certificate_course_id=batch.course_name_id) |
            (Q(certificate_course__isnull=True) & (Q(course_name__iexact=course_name) | Q(course__iexact=course_name)))
        ).first()
    if batch:
        return qs.filter(Q(batch_id=str(batch.id)) | Q(batch_number=batch.batch_number)).first()
    return qs.first()


def _completion_batch_for_student(student, requested_batch_id=None):
    """Resolve an active student batch that identifies the course to close."""
    if requested_batch_id:
        batch = Batches.objects.filter(id=requested_batch_id).select_related('course_name', 'faculty').first()
        if not batch:
            return None
        is_enrolled = StudentBatchEnrollment.objects.filter(
            student=student,
            batch=batch,
            is_active=True,
        ).exists()
        if not is_enrolled and student.assigned_batch_id != batch.id:
            return None
        return batch
    return student.assigned_batch


def _course_completion_counts(student, batch):
    sessions = list(CourseSession.objects.filter(batch=batch).values_list('id', 'staff_completed'))
    confirmed_ids = set(Student_Session_Progress.objects.filter(
        student=student, session_id__in=[session_id for session_id, _ in sessions],
        staff_completed=True, completed=True, student_status='completed',
    ).values_list('session_id', flat=True))
    total = len(sessions)
    completed = sum(1 for session_id, trainer_done in sessions if trainer_done and session_id in confirmed_ids)
    return completed, total


def _close_completed_course_enrollments(student, batch):
    """Close only the completed course and retain every other active course."""
    if not batch or not batch.course_name_id:
        return

    StudentBatchEnrollment.objects.filter(
        student=student,
        batch__course_name_id=batch.course_name_id,
        is_active=True,
    ).update(is_active=False)
    StudentCourseEnrollment.objects.filter(
        student=student,
        course_id=batch.course_name_id,
        is_active=True,
    ).update(is_active=False)

    remaining_assignment = StudentBatchEnrollment.objects.filter(
        student=student,
        is_active=True,
    ).select_related('batch', 'batch__faculty').order_by('-assigned_at').first()
    active_courses = StudentCourseEnrollment.objects.filter(
        student=student,
        is_active=True,
    ).select_related('course').order_by('course__course_name')

    student.assigned_batch = remaining_assignment.batch if remaining_assignment else None
    student.assigned_staff = (
        remaining_assignment.batch.faculty
        if remaining_assignment and remaining_assignment.batch
        else None
    )
    if active_courses.exists():
        student.course = ', '.join(enrollment.course.course_name for enrollment in active_courses)
    student.save(update_fields=['assigned_batch', 'assigned_staff', 'course', 'updated_at'])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_student_completed_by_admin_or_counselor(request, student_id):
    try:
        student = Students.objects.select_related('assigned_batch', 'assigned_staff').get(id=student_id)
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)

    actor_employee = Employee.objects.filter(user=request.user).first()
    is_admin = is_admin_user(request.user) or request.user.is_staff or request.user.is_superuser
    is_counselor = bool(actor_employee and (actor_employee.designation or '').strip().lower() == 'counselor')

    if not is_admin and not is_counselor:
        return Response({'error': 'Only admin or counselor can mark students completed.'}, status=403)

    if is_counselor and not is_admin:
        student_branch = (student.branch or '').strip().lower()
        counselor_branch = (actor_employee.branch or '').strip().lower()
        if student_branch != counselor_branch:
            return Response({'error': 'You can only complete students from your branch.'}, status=403)

    batch = _completion_batch_for_student(student, request.data.get('batch_id'))
    if not batch:
        return Response({'error': 'Select an active course batch before completing this student.'}, status=400)

    already_completed = _completed_student_lookup(student, batch)
    if already_completed:
        with transaction.atomic():
            already_completed = CompletedStudent.objects.select_for_update().get(pk=already_completed.pk)
            if already_completed.counselor_handoff_required and not already_completed.counselor_handoff_at:
                already_completed.counselor_handoff_at = timezone.now()
                already_completed.counselor_handoff_by = request.user
                already_completed.save(update_fields=['counselor_handoff_at', 'counselor_handoff_by'])
            _close_completed_course_enrollments(student, batch)
        return Response({
            'success': True,
            'message': 'Student is already completed.',
            'completed_student_id': already_completed.id,
        })

    completed_sessions, total_sessions = _course_completion_counts(student, batch)
    if not total_sessions or completed_sessions != total_sessions:
        return Response({
            'error': 'All trainer sessions and student confirmations must be completed before graduation.'
        }, status=400)
    trainer = batch.faculty or student.assigned_staff or actor_employee
    defaults = _completed_student_defaults(student, trainer, completed_sessions, total_sessions, batch=batch)

    with transaction.atomic():
        completed_student = _completed_student_lookup(student, batch)
        if completed_student:
            for key, value in defaults.items():
                setattr(completed_student, key, value)
            completed_student.graduated_from_trainer = student.assigned_staff
            completed_student.save()
        else:
            completed_student = CompletedStudent.objects.create(
                original_student_id=str(student.id),
                graduated_from_trainer=student.assigned_staff,
                **defaults,
            )

        old_batch = batch
        _close_completed_course_enrollments(student, batch)

        if completed_student.report_snapshot is None:
            completed_student.report_snapshot = _completion_report_payload(
                completed_student, student=student, batch=batch, snapshot=False,
            )
            completed_student.save(update_fields=['report_snapshot'])

        # Keep the progress history after graduation.  Completed students no
        # longer appear in active-batch queries, while their completion report
        # can still show the exact trainer and student completion timeline.

    return Response({
        'success': True,
        'message': f'{student.first_name} moved to completed students.',
        'completed_student_id': completed_student.id,
        'previous_batch': old_batch.batch_number if old_batch else None,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def complete_student_by_trainer(request, student_id):
    try:
        trainer = Employee.objects.get(user=request.user)
        student = Students.objects.select_related('assigned_batch', 'assigned_staff').get(id=student_id)
    except Employee.DoesNotExist:
        return Response({'error': 'Employee not found'}, status=404)
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)

    batch = _completion_batch_for_student(student, request.data.get('batch_id'))
    if not batch:
        return Response({'error': 'Student is not assigned to an active course batch.'}, status=400)

    if not _is_batch_trainer(batch, trainer) and not (request.user.is_staff or request.user.is_superuser):
        return Response({'error': 'Only a trainer assigned to this batch can complete this student.'}, status=403)

    student_completed, total_sessions = _course_completion_counts(student, batch)

    if total_sessions == 0:
        return Response({'error': 'No sessions found for this batch.'}, status=400)
    if student_completed < total_sessions:
        return Response({
            'error': 'Complete all mentor sessions and wait for student confirmation before moving to completed.'
        }, status=400)

    defaults = _completed_student_defaults(student, trainer, student_completed, total_sessions, batch=batch)

    with transaction.atomic():
        try:
            completed_student = _completed_student_lookup(student, batch)
            created = completed_student is None
            if created:
                completed_student = CompletedStudent.objects.create(
                    original_student_id=str(student.id),
                    graduated_from_trainer=trainer,
                    counselor_handoff_required=True,
                    **defaults,
                )
        except DatabaseError:
            logger.exception("Database error creating CompletedStudent; retrying without optional completion fields")
            defaults.pop('completion_type', None)
            defaults.pop('completion_percentage', None)
            completed_student = _completed_student_lookup(student, batch)
            created = completed_student is None
            if created:
                completed_student = CompletedStudent.objects.create(
                    original_student_id=str(student.id),
                    graduated_from_trainer=trainer,
                    completion_type='full',
                    completion_percentage=100,
                    counselor_handoff_required=True,
                    **defaults,
                )

        if not created:
            for key, value in defaults.items():
                setattr(completed_student, key, value)
            completed_student.graduated_from_trainer = trainer
            completed_student.save()

        old_batch = batch
        _close_completed_course_enrollments(student, batch)

        if completed_student.report_snapshot is None:
            completed_student.report_snapshot = _completion_report_payload(
                completed_student, student=student, batch=batch, snapshot=False,
            )
            completed_student.save(update_fields=['report_snapshot'])

        # Keep the progress history after graduation.  It is used by both the
        # graduate report and the student's own Reports module.

    return Response({
        'success': True,
        'message': f"{student.first_name} moved to My Graduates.",
        'completed_student_id': completed_student.id,
        'previous_batch': old_batch.batch_number if old_batch else None,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_completion(request, student_id):
    try:
        emp = Employee.objects.get(user=request.user)
        student = Students.objects.get(id=student_id)
        counselor = Employee.objects.get(id=request.data.get('counselor_id'))
        batch = _completion_batch_for_student(student, request.data.get('batch_id'))
        if not batch:
            return Response({'error': 'Student is not assigned to an active course batch.'}, status=400)
        req = SessionCompletionRequest.objects.create(
            student=student, batch=batch,
            trainer=emp, counselor=counselor,
            topics_covered=request.data.get('topics_covered', ''),
            sessions_completed=request.data.get('sessions_completed', 0),
            total_sessions=request.data.get('total_sessions', 0),
            message=request.data.get('message', ''),
        )
        return Response({'message': 'Request submitted.', 'id': req.id}, status=201)
    except (Employee.DoesNotExist, Students.DoesNotExist):
        return Response({'error': 'Not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_pending_requests(request):
    try:
        counselor = Employee.objects.get(user=request.user)
        reqs = SessionCompletionRequest.objects.filter(
            counselor=counselor, 
            status='pending'
        ).select_related('student', 'batch', 'batch__course_name', 'trainer')
        
        data = []
        for req in reqs:
            # If batch is None, try to get from student's assigned_batch
            batch = req.batch
            if not batch and req.student.assigned_batch:
                batch = req.student.assigned_batch
                # Also check if that batch has a course_name
                if batch and not hasattr(batch, 'course_name_obj'):
                    batch.course_name_obj = batch.course_name
            
            data.append({
                'id': req.id,
                'student_pk': req.student.id,
                'student_name': f"{req.student.first_name} {req.student.last_name or ''}".strip(),
                'student_id': req.student.student_id,
                'trainer_id': req.trainer.id if req.trainer else None,
                'trainer_name': f"{req.trainer.first_name} {req.trainer.last_name or ''}".strip(),
                'batch_id': batch.id if batch else None,
                # Display batch code in the counselor workflow; the database
                # primary key remains internal only.
                'batch_code': batch.batch_code if batch and batch.batch_code else (batch.batch_number if batch else None),
                'batch_number': batch.batch_number if batch else req.student.assigned_batch.batch_number if req.student.assigned_batch else 'N/A',
                'course_name': batch.course_name.course_name if batch and batch.course_name else req.student.course if req.student.course else 'N/A',
                'course_id': batch.course_name.id if batch and batch.course_name else None,
                'course_type': batch.course_type if batch else 'N/A',
                'batch_timing': batch.batch_timing if batch else 'N/A',
                'branch': batch.branch if batch else req.student.branch,
                'counselor_id': req.counselor.id if req.counselor else None,
                'counselor_branch': req.counselor.branch if req.counselor else req.student.branch,
                'sessions_completed': req.sessions_completed,
                'total_sessions': req.total_sessions,
                'topics_covered': req.topics_covered,
                'message': req.message,
                'created_at': req.created_at,
                'status': req.status,
            })
        
        return Response(data)
        
    except Employee.DoesNotExist:
        return Response({'error': 'Counselor not found'}, status=404)


# In api_views.py
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_approved_requests(request):
    try:
        counselor = Employee.objects.get(user=request.user)
        # Get both approved and reassigned requests
        reqs = SessionCompletionRequest.objects.filter(
            counselor=counselor
        ).exclude(status='pending').order_by('-reviewed_at')
        
        data = []
        for req in reqs:
            # For reassigned requests, show the new trainer name
            trainer_name = ""
            if req.status == 'reassigned' and req.new_trainer:
                trainer_name = f"{req.new_trainer.first_name} {req.new_trainer.last_name or ''}".strip()
            else:
                trainer_name = f"{req.trainer.first_name} {req.trainer.last_name or ''}".strip()
            
            data.append({
                'id': req.id,
                'student_name': f"{req.student.first_name} {req.student.last_name or ''}".strip(),
                'trainer_name': trainer_name,
                'old_trainer_name': f"{req.trainer.first_name} {req.trainer.last_name or ''}".strip() if req.status == 'reassigned' else None,
                'sessions_completed': req.sessions_completed,
                'total_sessions': req.total_sessions,
                'topics_covered': req.topics_covered,
                'message': req.message,
                'status': req.status,
                'counselor_notes': req.counselor_notes,
                'created_at': req.created_at,
                'reviewed_at': req.reviewed_at,
                'reassigned_at': req.reassigned_at if hasattr(req, 'reassigned_at') else None,
            })
        return Response(data)
    except Employee.DoesNotExist:
        return Response({'error': 'Counselor not found'}, status=404)

@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def process_completion_request(request, pk):
    try:
        req = SessionCompletionRequest.objects.get(id=pk)
        req.status = request.data.get('status', req.status)
        req.counselor_notes = request.data.get('notes', req.counselor_notes)
        req.reviewed_at = timezone.now()
        req.reviewed_by = request.user
        req.save()
        return Response(SessionCompletionRequestSerializer(req).data)
    except SessionCompletionRequest.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_batch_students(request, batch_id):
    try:
        batch = Batches.objects.get(id=batch_id)
    except Batches.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)
    students = active_students_for_batch(batch).select_related('assigned_batch', 'assigned_staff')
    rows = [dict(_student_detail_payload(student), batch_status='active') for student in students]
    if request.query_params.get('include_reassigned') == 'true':
        employee = _get_employee_for_request(request)
        if not (is_admin_user(request.user) or _is_batch_trainer(batch, employee) or _is_previous_trainer_for_batch(batch, employee)):
            return Response({'error': 'You do not have access to this batch'}, status=403)
        pending_ids = set(SessionCompletionRequest.objects.filter(
            batch=batch, status='pending'
        ).values_list('student_id', flat=True))
        for row in rows:
            row['reassignment_pending'] = row['id'] in pending_ids
        active_ids = {student.id for student in students}
        historical = Students.objects.filter(
            id__in=ReassignedStudentRecord.objects.filter(source_batch=batch).values('student_id')
        ).exclude(id__in=active_ids).select_related('assigned_batch', 'assigned_staff').distinct()
        rows.extend(dict(_student_detail_payload(student), batch_status='reassigned') for student in historical)
    return Response(rows)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_trainers(request):
    branch = request.query_params.get('branch')
    qs = Employee.objects.filter(designation__in=['trainer', 'mentor'])
    if branch:
        qs = qs.filter(branch=branch)
    return Response(EmployeeSerializer(qs, many=True).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trainer_batches(request, trainer_id):
    batches = Batches.objects.filter(
        Q(faculty__id=trainer_id) | Q(trainer_assignments__trainer_id=trainer_id)
    ).distinct()
    return Response(BatchSerializer(batches, many=True).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_student_details(request):
    try:
        counselor = Employee.objects.get(user=request.user)
        students = active_students_for_branch(counselor.branch).select_related('assigned_batch', 'assigned_staff')
    except Employee.DoesNotExist:
        students = active_students_queryset().select_related('assigned_batch', 'assigned_staff')
    return Response(StudentSerializer(students, many=True).data)


def _student_detail_payload(student):
    att_qs = list(StudentAttendance.objects.filter(student=student).select_related('batch', 'staff').order_by('-date')[:50])
    total_att = len(att_qs)
    present_att = len([a for a in att_qs if str(a.status).lower() == 'present'])
    test_qs = list(TestResult.objects.filter(student=student).select_related('test').order_by('-submitted_at'))
    quiz_qs = list(QuizAttempt.objects.filter(student=student, quiz__quiz_scope='staff_batch').select_related('quiz').order_by('-submitted_at'))
    content_batches = _student_current_content_batches(student)
    assigned_quiz_qs = Quiz.objects.filter(
        Q(assigned_batches__in=content_batches) | Q(batch__in=content_batches),
        quiz_scope='staff_batch', is_published=True
    ).distinct().prefetch_related('questions').order_by('-created_at') if content_batches else Quiz.objects.none()
    leave_qs = list(StudentLeaveApplication.objects.filter(student=student).order_by('-applied_at'))
    progress_qs = Student_Session_Progress.objects.filter(student=student)
    total_sessions = progress_qs.count()
    sessions_completed = progress_qs.filter(completed=True).count()
    base = StudentSerializer(student).data
    base.update({
        'attendance_records': [{
            'date': str(a.date),
            'status': a.status,
            'batch_number': a.batch.batch_number if a.batch else '',
            'batch_code': a.batch.batch_code if a.batch else '',
            'remarks': a.remarks or '-',
            'marked_by': f"{a.staff.first_name} {a.staff.last_name}" if a.staff else '-',
        } for a in att_qs],
        'attendance_total': total_att,
        'attendance_present': present_att,
        'attendance_percentage': round((present_att / total_att * 100) if total_att else 0, 1),
        'test_results': [{
            'test_name': t.test.title if t.test else '',
            'score': t.score,
            'percentage': t.percentage,
            'submitted_at': str(t.submitted_at)[:10] if t.submitted_at else '',
        } for t in test_qs],
        'test_count': len(test_qs),
        'average_score': round(sum(t.percentage for t in test_qs) / len(test_qs), 1) if test_qs else 0,
        'quiz_results': [{
            'quiz_title': a.quiz.title if a.quiz else '—',
            'score': a.score or 0,
            'total_marks': a.quiz.total_marks if a.quiz else 0,
            'percentage': float(a.percentage or 0),
            'passing_marks': a.quiz.passing_marks if a.quiz else 50,
            'submitted_at': str(a.submitted_at)[:10] if a.submitted_at else '',
        } for a in quiz_qs],
        'quiz_count': assigned_quiz_qs.count(),
        'quiz_attempt_count': len(quiz_qs),
        'assigned_quizzes': [{
            'id': q.id,
            'quiz_title': q.title,
            'total_questions': q.questions.count(),
            'passing_marks': q.passing_marks,
            'duration_minutes': q.duration_minutes,
            'status': 'completed' if any(a.quiz_id == q.id for a in quiz_qs) else 'assigned',
        } for q in assigned_quiz_qs],
        'leave_requests': [{
            'leave_type': l.leave_type,
            'start_date': str(l.start_date),
            'end_date': str(l.end_date),
            'status': l.status,
            'reason': l.reason,
        } for l in leave_qs],
        'leaves_count': len(leave_qs),
        'sessions_completed': sessions_completed,
        'total_sessions': total_sessions,
        'progress_percentage': round((sessions_completed / total_sessions * 100) if total_sessions else 0, 1),
        'doubts_count': progress_qs.filter(has_doubt=True).count(),
        'resolved_doubts': progress_qs.filter(doubt_resolved=True).count(),
    })
    return base


def _reassignment_employee_name(employee):
    if not employee:
        return ''
    return f"{employee.first_name} {employee.last_name or ''}".strip() or employee.staff_id or ''


def _reassignment_student_name(student):
    return f"{student.first_name} {student.last_name or ''}".strip()


def _build_reassignment_snapshot(completion_req, student, source_batch, target_batch, previous_trainer, new_trainer, reassigned_at, reason=''):
    progress_qs = Student_Session_Progress.objects.filter(
        student=student,
        session__batch=source_batch,
    ).select_related('session').order_by('session__session_number')
    total_sessions = CourseSession.objects.filter(batch=source_batch).count()
    completed_progress = progress_qs.filter(completed=True)
    completed_sessions = completed_progress.count()
    completed_details = [
        {
            'session_number': progress.session.session_number,
            'title': progress.session.title,
            'topics': progress.session.topics,
            'completed_date': progress.completed_date.isoformat() if progress.completed_date else None,
            'staff_completed_at': progress.staff_completed_at.isoformat() if progress.staff_completed_at else None,
        }
        for progress in completed_progress
    ]

    attendance_qs = StudentAttendance.objects.filter(
        student=student,
        batch=source_batch,
    ).filter(
        Q(staff=previous_trainer) | Q(date__lte=reassigned_at.date())
    ).select_related('batch', 'staff').order_by('-date', '-created_at')
    attendance_total = attendance_qs.count()
    present_days = attendance_qs.filter(status__iexact='Present').count()
    absent_days = attendance_qs.filter(status__iexact='Absent').count()
    attendance_summary = [
        {
            'date': record.date.isoformat() if record.date else '',
            'status': record.status,
            'batch_number': record.batch.batch_number if record.batch else '',
            'marked_by': _reassignment_employee_name(record.staff),
            'remarks': record.remarks or '',
        }
        for record in attendance_qs
    ]

    return {
        'completion_request': completion_req,
        'student': student,
        'previous_trainer': previous_trainer,
        'reassigned_trainer': new_trainer,
        'source_batch': source_batch,
        'target_batch': target_batch,
        'student_name': _reassignment_student_name(student),
        'student_code': student.student_id,
        'course_name': source_batch.course_name.course_name if source_batch and source_batch.course_name else student.course,
        'source_batch_number': source_batch.batch_number if source_batch else '',
        'target_batch_number': target_batch.batch_number if target_batch else '',
        'previous_trainer_name': _reassignment_employee_name(previous_trainer),
        'reassigned_trainer_name': _reassignment_employee_name(new_trainer),
        'reassignment_reason': reason or '',
        'reassigned_at': reassigned_at,
        'total_sessions': total_sessions,
        'completed_sessions': completed_sessions,
        'completion_percentage': round((completed_sessions / total_sessions * 100) if total_sessions else 0, 1),
        'completed_session_details': completed_details,
        'attendance_total': attendance_total,
        'present_days': present_days,
        'absent_days': absent_days,
        'attendance_percentage': round((present_days / attendance_total * 100) if attendance_total else 0, 1),
        'attendance_summary': attendance_summary,
    }


def _upsert_reassignment_record(completion_req, student, source_batch, target_batch, previous_trainer, new_trainer, reassigned_at, reason=''):
    defaults = _build_reassignment_snapshot(
        completion_req,
        student,
        source_batch,
        target_batch,
        previous_trainer,
        new_trainer,
        reassigned_at,
        reason,
    )
    record, _ = ReassignedStudentRecord.objects.update_or_create(
        completion_request=completion_req,
        defaults=defaults,
    )
    return record


def _reassignment_attendance_queryset(record):
    if not record.student:
        return StudentAttendance.objects.none()

    reassigned_cutoff = record.reassigned_at or timezone.now()
    source_batch = record.source_batch
    previous_trainer = record.previous_trainer
    attendance_filter = Q(date__lte=reassigned_cutoff.date())
    scope_filter = Q()
    if source_batch:
        scope_filter |= Q(batch=source_batch)
    if previous_trainer:
        scope_filter |= Q(staff=previous_trainer)
    if not scope_filter:
        return StudentAttendance.objects.none()
    return StudentAttendance.objects.filter(
        Q(student=record.student) & attendance_filter & scope_filter
    ).select_related('batch', 'staff', 'session').distinct().order_by('-date', '-created_at')


def _reassignment_test_queryset(record):
    if not record.student:
        return TestResult.objects.none()

    reassigned_cutoff = record.reassigned_at or timezone.now()
    source_batch = record.source_batch
    previous_trainer = record.previous_trainer
    test_qs = TestResult.objects.filter(
        student=record.student,
        submitted_at__lte=reassigned_cutoff,
    ).select_related('test').order_by('-submitted_at')
    if previous_trainer or source_batch:
        test_filter = Q()
        if previous_trainer:
            test_filter |= Q(test__created_by=previous_trainer)
        if source_batch:
            test_filter |= Q(test__assignedtest__batch=source_batch)
        test_qs = test_qs.filter(test_filter).distinct()
    return test_qs


def _reassignment_material_count(record):
    source_batch = record.source_batch
    previous_trainer = record.previous_trainer
    if not source_batch or not previous_trainer:
        return 0

    reassigned_cutoff = record.reassigned_at or timezone.now()
    direct_material_ids = StudyMaterial.objects.filter(
        uploaded_by=previous_trainer,
        batch=source_batch,
        uploaded_at__lte=reassigned_cutoff,
    ).values_list('id', flat=True)
    assigned_material_ids = StudyMaterialAssignment.objects.filter(
        assigned_by=previous_trainer,
        batch=source_batch,
        assigned_at__lte=reassigned_cutoff,
    ).values_list('material_id', flat=True)
    return StudyMaterial.objects.filter(
        id__in=set(list(direct_material_ids) + list(assigned_material_ids))
    ).count()


def _reassignment_record_payload(record, include_details=False):
    student = record.student
    attendance_qs = _reassignment_attendance_queryset(record)
    attendance_total = attendance_qs.count()
    present_days = attendance_qs.filter(status__iexact='Present').count()
    absent_days = attendance_qs.filter(status__iexact='Absent').count()
    attendance_percentage = round((present_days / attendance_total * 100) if attendance_total else 0, 1)
    if not attendance_total:
        attendance_total = record.attendance_total
        present_days = record.present_days
        absent_days = record.absent_days
        attendance_percentage = record.attendance_percentage

    test_qs = _reassignment_test_queryset(record)
    material_uploads_count = _reassignment_material_count(record)
    test_results_count = test_qs.count()
    average_test_percentage = round(
        sum(result.percentage for result in test_qs) / test_results_count,
        1,
    ) if test_results_count else 0

    payload = {
        'id': record.id,
        'student_name': record.student_name,
        'student_id': record.student_code,
        'student_pk': record.student.id if record.student else None,
        'course_name': record.course_name,
        'batch_number': record.source_batch_number,
        'target_batch_number': record.target_batch_number,
        'previous_trainer': record.previous_trainer_name,
        'reassigned_trainer': record.reassigned_trainer_name,
        'reassigned_at': record.reassigned_at,
        'reassignment_reason': record.reassignment_reason,
        'progress_percentage': record.completion_percentage,
        'completed_sessions': record.completed_sessions,
        'total_sessions': record.total_sessions,
        'attendance_total': attendance_total,
        'present_days': present_days,
        'absent_days': absent_days,
        'attendance_percentage': attendance_percentage,
        'test_results_count': test_results_count,
        'average_test_percentage': average_test_percentage,
        'material_uploads_count': material_uploads_count,
    }
    if include_details:
        live_attendance_summary = [{
            'date': attendance.date.isoformat() if attendance.date else '',
            'status': attendance.status,
            'batch_number': attendance.batch.batch_number if attendance.batch else '',
            'marked_by': _reassignment_employee_name(attendance.staff),
            'session': f"Session {attendance.session.session_number}: {attendance.session.title}" if attendance.session else '',
            'remarks': attendance.remarks or '',
        } for attendance in attendance_qs]
        payload.update({
            'completed_session_details': record.completed_session_details or [],
            'attendance_summary': live_attendance_summary or record.attendance_summary or [],
            'test_results': [{
                'test_name': result.test.title if result.test else '',
                'score': result.score,
                'total_questions': result.total_questions,
                'percentage': result.percentage,
                'submitted_at': result.submitted_at.isoformat() if result.submitted_at else None,
            } for result in test_qs],
            'source_batch_id': record.source_batch_id,
            'target_batch_id': record.target_batch_id,
            'previous_trainer_id': record.previous_trainer_id,
            'reassigned_trainer_id': record.reassigned_trainer_id,
        })
    return payload


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_student_detail(request, student_id):
    try:
        counselor = Employee.objects.get(user=request.user, designation__iexact='counselor')
        student = Students.objects.select_related('assigned_batch', 'assigned_staff').get(id=student_id, branch=counselor.branch)
        return Response(_student_detail_payload(student))
    except Employee.DoesNotExist:
        return Response({'error': 'Counselor access required.'}, status=403)
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trainer_reassigned_students(request):
    try:
        trainer = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Trainer not found'}, status=404)

    records = ReassignedStudentRecord.objects.filter(previous_trainer=trainer).select_related(
        'student',
        'previous_trainer',
        'reassigned_trainer',
        'source_batch',
        'target_batch',
        'completion_request',
    ).order_by('-reassigned_at')
    return Response([_reassignment_record_payload(record) for record in records])


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trainer_reassigned_student_report(request, record_id):
    try:
        trainer = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Trainer not found'}, status=404)

    try:
        record = ReassignedStudentRecord.objects.select_related(
            'student',
            'previous_trainer',
            'reassigned_trainer',
            'source_batch',
            'target_batch',
            'completion_request',
        ).get(id=record_id, previous_trainer=trainer)
    except ReassignedStudentRecord.DoesNotExist:
        return Response({'error': 'Reassigned student record not found'}, status=404)

    return Response(_reassignment_record_payload(record, include_details=True))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trainer_reassigned_student_report_pdf(request, record_id):
    try:
        trainer = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Trainer not found'}, status=404)

    try:
        record = ReassignedStudentRecord.objects.select_related(
            'student',
            'previous_trainer',
            'reassigned_trainer',
            'source_batch',
            'target_batch',
            'completion_request',
        ).get(id=record_id, previous_trainer=trainer)
    except ReassignedStudentRecord.DoesNotExist:
        return Response({'error': 'Reassigned student record not found'}, status=404)

    try:
        from io import BytesIO
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except Exception as exc:
        return Response({'error': f'PDF dependency error: {exc}'}, status=500)

    report = _reassignment_record_payload(record, include_details=True)

    def display(value):
        return '-' if value is None or value == '' else str(value)

    def safe_filename(value):
        return re.sub(r'[^\w\s-]', '', display(value)).strip().replace(' ', '_') or 'student'

    navy = colors.HexColor('#0f1b2d')
    amber = colors.HexColor('#f4a940')
    light = colors.HexColor('#f8fafc')
    border = colors.HexColor('#e8e6e1')
    slate = colors.HexColor('#58677a')

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    width = A4[0] - 32 * mm
    title_style = ParagraphStyle('Title', fontName='Helvetica-Bold', fontSize=18, textColor=colors.white, alignment=TA_LEFT)
    subtitle_style = ParagraphStyle('Subtitle', fontName='Helvetica', fontSize=9, textColor=colors.HexColor('#fff4d6'), alignment=TA_LEFT)
    section_style = ParagraphStyle('Section', fontName='Helvetica-Bold', fontSize=12, textColor=navy, spaceBefore=10, spaceAfter=6)
    label_style = ParagraphStyle('Label', fontName='Helvetica-Bold', fontSize=8, textColor=slate)
    value_style = ParagraphStyle('Value', fontName='Helvetica', fontSize=9, textColor=navy)
    body_style = ParagraphStyle('Body', fontName='Helvetica', fontSize=9, leading=13, textColor=navy)
    small_style = ParagraphStyle('Small', fontName='Helvetica', fontSize=8, leading=11, textColor=slate)

    logo_path = Path(settings.BASE_DIR) / 'connect' / 'assets' / 'IIE.png'
    logo = RLImage(str(logo_path), width=26 * mm, height=18 * mm) if logo_path.exists() else Paragraph('IIE Pulse', title_style)
    header = Table(
        [[logo, Paragraph('Reassigned Student Completion Report', title_style), Paragraph(display(report.get('reassigned_at'))[:10], subtitle_style)]],
        colWidths=[width * 0.18, width * 0.62, width * 0.20],
    )
    header.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), navy),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
    ]))

    def info_table(rows):
        table = Table(
            [[Paragraph(label, label_style), Paragraph(display(value), value_style)] for label, value in rows],
            colWidths=[width * 0.30, width * 0.70],
        )
        table.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.35, border),
            ('BACKGROUND', (0, 0), (0, -1), light),
            ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, light]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ]))
        return table

    story = [header, Spacer(1, 10)]
    story.append(info_table([
        ('Student', f"{display(report.get('student_name'))} ({display(report.get('student_id'))})"),
        ('Course', report.get('course_name')),
        ('Source Batch', report.get('batch_number')),
        ('Target Batch', report.get('target_batch_number')),
        ('Previous Trainer', report.get('previous_trainer')),
        ('Reassigned Trainer', report.get('reassigned_trainer')),
        ('Reason', report.get('reassignment_reason')),
    ]))

    story.append(Paragraph('Summary', section_style))
    story.append(info_table([
        ('Sessions Completed', f"{report.get('completed_sessions', 0)} / {report.get('total_sessions', 0)} ({report.get('progress_percentage', 0)}%)"),
        ('Attendance', f"{report.get('present_days', 0)} present, {report.get('absent_days', 0)} absent ({report.get('attendance_percentage', 0)}%)"),
        ('Average Test Result', f"{report.get('average_test_percentage', 0)}% from {report.get('test_results_count', 0)} tests"),
        ('Materials Uploaded', report.get('material_uploads_count', 0)),
    ]))

    story.append(Paragraph('Completed Sessions', section_style))
    completed_sessions = report.get('completed_session_details') or []
    if completed_sessions:
        for session in completed_sessions:
            text = (
                f"<b>Session {display(session.get('session_number'))}: {display(session.get('title'))}</b><br/>"
                f"{display(session.get('topics'))}<br/>"
                f"<font color='#58677a'>Completed: {display(session.get('staff_completed_at') or session.get('completed_date'))}</font>"
            )
            story.append(Paragraph(text, body_style))
            story.append(Spacer(1, 6))
    else:
        story.append(Paragraph('No completed sessions recorded.', small_style))

    story.append(Paragraph('Attendance History', section_style))
    attendance_rows = [[
        Paragraph('Date', label_style),
        Paragraph('Status', label_style),
        Paragraph('Batch', label_style),
        Paragraph('Marked By', label_style),
        Paragraph('Session / Remarks', label_style),
    ]]
    for attendance in report.get('attendance_summary') or []:
        detail = attendance.get('session') or attendance.get('remarks') or '-'
        attendance_rows.append([
            Paragraph(display(attendance.get('date')), value_style),
            Paragraph(display(attendance.get('status')), value_style),
            Paragraph(display(attendance.get('batch_number')), value_style),
            Paragraph(display(attendance.get('marked_by')), value_style),
            Paragraph(display(detail), value_style),
        ])
    if len(attendance_rows) == 1:
        story.append(Paragraph('No attendance history recorded.', small_style))
    else:
        table = Table(attendance_rows, colWidths=[width * 0.15, width * 0.14, width * 0.18, width * 0.22, width * 0.31], repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), amber),
            ('GRID', (0, 0), (-1, -1), 0.35, border),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(table)

    doc.build(story)
    pdf = buf.getvalue()
    buf.close()
    filename = f"{safe_filename(report.get('student_name'))}_Reassigned_Completion_Report.pdf"
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response



@api_view(['POST'])
@permission_classes([IsAuthenticated])
def counselor_reassign_student(request, request_id):
    """Counselor reassigns a completion request/student to staff and a batch."""
    try:
        counselor = Employee.objects.get(user=request.user)
        completion_req = SessionCompletionRequest.objects.get(id=request_id, counselor=counselor)
        target_counselor_id = request.data.get('target_counselor_id') or counselor.id
        new_trainer_id = request.data.get('new_trainer_id')
        batch_mode = request.data.get('batch_mode', 'existing')
        batch_id = request.data.get('batch_id')
        counselor_notes = request.data.get('notes', '')

        try:
            target_counselor = Employee.objects.get(id=target_counselor_id, designation__iexact='counselor')
        except Employee.DoesNotExist:
            return Response({'error': 'Selected counselor not found'}, status=404)

        if not new_trainer_id:
            return Response({'error': 'Please select a staff member'}, status=400)

        try:
            new_trainer = Employee.objects.get(id=new_trainer_id)
        except Employee.DoesNotExist:
            return Response({'error': 'Selected staff not found'}, status=404)

        if (new_trainer.designation or '').lower() not in ('trainer', 'mentor'):
            return Response({'error': 'Selected employee must be a staff/mentor'}, status=400)
        if new_trainer.branch != target_counselor.branch:
            return Response({'error': 'Selected staff must be from the selected counselor branch'}, status=400)

        student = completion_req.student
        source_batch = completion_req.batch or student.assigned_batch
        if not source_batch:
            return Response({'error': 'Original batch not found for this request'}, status=400)

        if batch_mode not in ('new', 'existing'):
            return Response({'error': 'Invalid batch option'}, status=400)

        def copy_student_progress_to_batch(target_batch, copy_batch_sessions=False):
            source_sessions = CourseSession.objects.filter(batch=source_batch).order_by('session_number')
            source_state = _student_session_state_by_number(student, source_batch)
            source_state.update(_student_session_state_lookup(student, source_batch, source_state))

            if copy_batch_sessions:
                for source_session in source_sessions:
                    CourseSession.objects.get_or_create(
                        batch=target_batch,
                        session_number=source_session.session_number,
                        defaults={
                            'title': source_session.title,
                            'topics': source_session.topics,
                            'staff_completed': source_session.staff_completed,
                            'session_enabled': source_session.session_enabled,
                            'completed_date': source_session.completed_date,
                        }
                    )

            # A reassignment continues the same course logsheet.  Carry the
            # trainer's explicit completion state to matching target sessions
            # so the receiving trainer does not start from a blank logsheet.
            target_by_number = {
                session.session_number: session
                for session in CourseSession.objects.filter(batch=target_batch)
            }
            session_updates = []
            for source_session in source_sessions:
                target_session = target_by_number.get(source_session.session_number)
                if not target_session or not source_session.staff_completed or target_session.staff_completed:
                    continue
                target_session.staff_completed = True
                target_session.completed_date = source_session.completed_date or reassigned_at
                target_session.completed_by = source_session.completed_by or completion_req.trainer
                session_updates.append(target_session)
            if session_updates:
                CourseSession.objects.bulk_update(
                    session_updates,
                    ['staff_completed', 'completed_date', 'completed_by'],
                )

            _apply_student_session_state_to_batch(student, target_batch, source_state)

        with transaction.atomic():
            reassigned_at = timezone.now()
            if batch_mode == 'new':
                new_batch = Batches.objects.create(
                    batch_number=generate_batch_number(new_trainer.branch),
                    batch_code=generate_batch_code(
                        source_batch.course_name,
                        new_trainer,
                        source_batch.start_date,
                        source_batch.batch_timing,
                    ),
                    course_type=source_batch.course_type,
                    course_name=source_batch.course_name,
                    faculty=new_trainer,
                    start_date=source_batch.start_date,
                    end_date=source_batch.end_date,
                    batch_timing=source_batch.batch_timing,
                    branch=new_trainer.branch,
                )
                copy_student_progress_to_batch(new_batch, copy_batch_sessions=True)
                target_batch = new_batch
            else:
                if not batch_id:
                    return Response({'error': 'Please select a batch'}, status=400)
                try:
                    target_batch = Batches.objects.get(id=batch_id, faculty=new_trainer)
                except Batches.DoesNotExist:
                    return Response({'error': 'Selected batch not found for this staff'}, status=404)
                copy_student_progress_to_batch(target_batch, copy_batch_sessions=False)

            # Move the active student enrollment to the receiving batch.
            # Keep the source enrollment as history, but do not let it create
            # a second "My Batches" card or remain in staff active lists.
            source_enrollment = StudentBatchEnrollment.objects.filter(
                student=student,
                batch=source_batch,
            ).select_related('course_enrollment').first()
            course_enrollment = (
                source_enrollment.course_enrollment
                if source_enrollment and source_enrollment.course_enrollment_id
                else StudentCourseEnrollment.objects.filter(
                    student=student,
                    course=source_batch.course_name,
                ).first()
            )
            if not course_enrollment:
                course_enrollment = StudentCourseEnrollment.objects.create(
                    student=student,
                    course=source_batch.course_name,
                    enrolled_by=request.user,
                    is_active=True,
                )
            if source_batch.id != target_batch.id:
                StudentBatchEnrollment.objects.filter(
                    student=student,
                    batch=source_batch,
                ).update(is_active=False)
            StudentBatchEnrollment.objects.update_or_create(
                student=student,
                batch=target_batch,
                defaults={
                    'course_enrollment': course_enrollment,
                    'assigned_by': request.user,
                    'is_active': True,
                },
            )

            student.previous_trainer = completion_req.trainer
            student.previous_batch = source_batch
            student.is_transferred = True
            student.branch = target_batch.branch
            student.assigned_staff = new_trainer
            student.assigned_batch = target_batch
            student.transfer_date = reassigned_at
            student.save()

            # Pending leave applications follow the student to the current
            # trainer, so a previous trainer cannot see or process them.
            pending_leaves = list(
                StudentLeaveApplication.objects.filter(student=student, status='pending')
                .exclude(assigned_staff=new_trainer)
            )
            if pending_leaves:
                StudentLeaveApplication.objects.filter(
                    id__in=[leave.id for leave in pending_leaves]
                ).update(assigned_staff=new_trainer)
                if new_trainer.user:
                    for leave in pending_leaves:
                        _queue_user_notification(
                            new_trainer.user,
                            student.user,
                            'leave_application',
                            'Pending Leave Application',
                            f"Leave Application: {student.first_name} {student.last_name or ''} has a pending leave request from {leave.start_date} to {leave.end_date}.",
                            True,
                        )

            completion_req.new_trainer = new_trainer
            completion_req.counselor_notes = counselor_notes
            completion_req.status = 'reassigned'
            completion_req.reviewed_at = reassigned_at
            completion_req.reviewed_by = request.user
            completion_req.reassigned_at = reassigned_at
            completion_req.save()
            _upsert_reassignment_record(
                completion_req,
                student,
                source_batch,
                target_batch,
                completion_req.trainer,
                new_trainer,
                reassigned_at,
                counselor_notes,
            )

        student.refresh_from_db()
        if student.user_id:
            queue_student_push(
                [student.user_id], 'Batch reassigned',
                f'You have been reassigned to {target_batch.batch_code or target_batch.batch_number}. Open your dashboard for details.',
                '/home',
            )

        return Response({
            'success': True,
            'message': 'Student reassigned successfully',
            'details': {
                'student_name': f"{student.first_name} {student.last_name or ''}".strip(),
                'student_id': student.student_id,
                'receiving_counselor': f"{target_counselor.first_name} {target_counselor.last_name or ''}".strip(),
                'receiving_staff': f"{new_trainer.first_name} {new_trainer.last_name or ''}".strip(),
                'receiving_batch': target_batch.batch_code or target_batch.batch_number,
                'receiving_branch': target_batch.branch,
                'batch_created': batch_mode == 'new',
            }
        })

    except SessionCompletionRequest.DoesNotExist:
        return Response({'error': 'Request not found'}, status=404)
    except Employee.DoesNotExist:
        return Response({'error': 'Employee not found'}, status=404)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def quiz_staff_results_view(request):
    try:
        emp = Employee.objects.get(user=request.user)
        batches = Batches.objects.filter(faculty=emp)
        attempts = QuizAttempt.objects.filter(
            Q(quiz__assigned_batches__in=batches) | Q(quiz__batch__in=batches),
            quiz__quiz_scope='staff_batch',
            is_completed=True,
        ).distinct().order_by('-submitted_at')
        return Response(QuizAttemptSerializer(attempts, many=True).data)
    except Employee.DoesNotExist:
        return Response([])


# -- ADMIN: BRANCH-WISE ATTENDANCE OVERVIEW ------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_employee_monitoring(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=status.HTTP_403_FORBIDDEN)

    params = request.query_params
    qs = UserActivity.objects.filter(user_type='employee').select_related('user', 'employee')
    qs = prepare_activity_monitoring_queryset(qs)
    qs = apply_activity_date_filters(qs, params)

    branch = params.get('branch')
    designation = params.get('designation')
    search = params.get('search')

    if branch:
        qs = qs.filter(employee__branch=branch)
    if designation:
        qs = qs.filter(employee__designation=designation)
    if search:
        qs = qs.filter(
            Q(employee__first_name__icontains=search) |
            Q(employee__last_name__icontains=search) |
            Q(employee__email__icontains=search) |
            Q(employee__staff_id__icontains=search) |
            Q(user__username__icontains=search)
        )

    records = [format_employee_activity(activity) for activity in qs.order_by('-login_time')]
    return Response({
        'results': records,
        'filters': {
            'branches': list(Employee.objects.exclude(branch__isnull=True).exclude(branch='').values_list('branch', flat=True).distinct().order_by('branch')),
            'designations': list(Employee.objects.exclude(designation__isnull=True).exclude(designation='').values_list('designation', flat=True).distinct().order_by('designation')),
        },
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_employee_monitoring_pdf(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=status.HTTP_403_FORBIDDEN)

    params = request.query_params
    qs = UserActivity.objects.filter(user_type='employee').select_related('user', 'employee')
    qs = prepare_activity_monitoring_queryset(qs)
    qs = apply_activity_date_filters(qs, params)

    branch = params.get('branch')
    designation = params.get('designation')
    search = params.get('search')

    if branch:
        qs = qs.filter(employee__branch=branch)
    if designation:
        qs = qs.filter(employee__designation=designation)
    if search:
        qs = qs.filter(
            Q(employee__first_name__icontains=search) |
            Q(employee__last_name__icontains=search) |
            Q(employee__email__icontains=search) |
            Q(employee__staff_id__icontains=search) |
            Q(user__username__icontains=search)
        )

    records = [format_employee_activity(activity) for activity in qs.order_by('-login_time')]
    columns = [
        ('Name', 'name'),
        ('Email / Staff ID', 'email'),
        ('Designation', 'designation'),
        ('Branch', 'branch'),
        ('Login Time', 'login_time'),
        ('Logout Time', 'logout_time'),
        ('Last Seen', 'last_seen'),
    ]
    for record in records:
        if record.get('staff_id'):
            record['email'] = f"{record.get('email') or '-'} / {record['staff_id']}"
        if not record.get('logout_time'):
            record['logout_time'] = 'Still active'

    return build_monitoring_pdf_response(
        'Employee Monitoring Report',
        'Login, logout, and last-seen activity for employees and counselors',
        columns,
        records,
        'employee_monitoring_report.pdf',
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_student_monitoring(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=status.HTTP_403_FORBIDDEN)

    params = request.query_params
    qs = UserActivity.objects.filter(user_type='student').select_related('user', 'student', 'student__assigned_staff')
    qs = prepare_activity_monitoring_queryset(qs)
    qs = apply_activity_date_filters(qs, params)

    branch = params.get('branch')
    staff = params.get('staff')
    search = params.get('search')

    if branch:
        qs = qs.filter(student__branch=branch)
    if staff and str(staff).isdigit():
        qs = qs.filter(student__assigned_staff_id=staff)
    if search:
        qs = qs.filter(
            Q(student__first_name__icontains=search) |
            Q(student__last_name__icontains=search) |
            Q(student__email__icontains=search) |
            Q(student__student_id__icontains=search) |
            Q(user__username__icontains=search)
        )

    staff_members = Employee.objects.order_by('first_name', 'last_name')
    records = [format_student_activity(activity) for activity in qs.order_by('-login_time')]
    return Response({
        'results': records,
        'filters': {
            'branches': list(Students.objects.exclude(branch__isnull=True).exclude(branch='').values_list('branch', flat=True).distinct().order_by('branch')),
            'staff': [
                {
                    'id': staff_member.id,
                    'name': f"{staff_member.first_name} {staff_member.last_name or ''}".strip(),
                    'branch': staff_member.branch,
                    'designation': staff_member.designation,
                }
                for staff_member in staff_members
            ],
        },
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_student_monitoring_pdf(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=status.HTTP_403_FORBIDDEN)

    params = request.query_params
    qs = UserActivity.objects.filter(user_type='student').select_related('user', 'student', 'student__assigned_staff')
    qs = prepare_activity_monitoring_queryset(qs)
    qs = apply_activity_date_filters(qs, params)

    branch = params.get('branch')
    staff = params.get('staff')
    search = params.get('search')

    if branch:
        qs = qs.filter(student__branch=branch)
    if staff and str(staff).isdigit():
        qs = qs.filter(student__assigned_staff_id=staff)
    if search:
        qs = qs.filter(
            Q(student__first_name__icontains=search) |
            Q(student__last_name__icontains=search) |
            Q(student__email__icontains=search) |
            Q(student__student_id__icontains=search) |
            Q(user__username__icontains=search)
        )

    records = [format_student_activity(activity) for activity in qs.order_by('-login_time')]
    columns = [
        ('Student', 'name'),
        ('Email / Student ID', 'email'),
        ('Branch', 'branch'),
        ('Staff Name', 'staff_name'),
        ('Login Time', 'login_time'),
        ('Logout Time', 'logout_time'),
        ('Last Seen', 'last_seen'),
    ]
    for record in records:
        if record.get('student_id'):
            record['email'] = f"{record.get('email') or '-'} / {record['student_id']}"
        if not record.get('logout_time'):
            record['logout_time'] = 'Still active'

    return build_monitoring_pdf_response(
        'Student Monitoring Report',
        'Login, logout, and last-seen activity for students',
        columns,
        records,
        'student_monitoring_report.pdf',
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def mentor_student_monitoring(request):
    try:
        mentor = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Mentor access required.'}, status=status.HTTP_403_FORBIDDEN)

    if mentor.designation.lower() == 'counselor':
        return Response({'error': 'Mentor access required.'}, status=status.HTTP_403_FORBIDDEN)

    params = request.query_params
    # A student can be connected to a mentor through one of several active
    # batch enrollments, without ``assigned_staff`` being populated.  Use the
    # common staff/student mapping so login history matches My Batches.
    mentor_student_ids = active_students_for_staff(mentor).values_list('id', flat=True)
    qs = UserActivity.objects.filter(
        user_type='student',
        student_id__in=mentor_student_ids,
    ).select_related('user', 'student', 'student__assigned_staff')
    qs = prepare_activity_monitoring_queryset(qs)
    qs = apply_activity_date_filters(qs, params)

    search = params.get('search')
    if search:
        qs = qs.filter(
            Q(student__first_name__icontains=search) |
            Q(student__last_name__icontains=search) |
            Q(student__email__icontains=search) |
            Q(student__student_id__icontains=search) |
            Q(user__username__icontains=search)
        )

    records = [format_student_activity(activity) for activity in qs.order_by('-login_time')]
    return Response({
        'results': records,
        'filters': {
            'branches': [mentor.branch] if mentor.branch else [],
        },
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def mentor_student_monitoring_pdf(request):
    try:
        mentor = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Mentor access required.'}, status=status.HTTP_403_FORBIDDEN)

    if mentor.designation.lower() == 'counselor':
        return Response({'error': 'Mentor access required.'}, status=status.HTTP_403_FORBIDDEN)

    params = request.query_params
    mentor_student_ids = active_students_for_staff(mentor).values_list('id', flat=True)
    qs = UserActivity.objects.filter(
        user_type='student',
        student_id__in=mentor_student_ids,
    ).select_related('user', 'student', 'student__assigned_staff')
    qs = prepare_activity_monitoring_queryset(qs)
    qs = apply_activity_date_filters(qs, params)

    search = params.get('search')
    if search:
        qs = qs.filter(
            Q(student__first_name__icontains=search) |
            Q(student__last_name__icontains=search) |
            Q(student__email__icontains=search) |
            Q(student__student_id__icontains=search) |
            Q(user__username__icontains=search)
        )

    records = [format_student_activity(activity) for activity in qs.order_by('-login_time')]
    columns = [
        ('Student', 'name'),
        ('Email / Student ID', 'email'),
        ('Branch', 'branch'),
        ('Login Time', 'login_time'),
        ('Logout Time', 'logout_time'),
        ('Last Seen', 'last_seen'),
    ]
    for record in records:
        if record.get('student_id'):
            record['email'] = f"{record.get('email') or '-'} / {record['student_id']}"
        if not record.get('logout_time'):
            record['logout_time'] = 'Still active'

    return build_monitoring_pdf_response(
        'Student Login Records Report',
        'Login, logout, and last-seen activity for assigned students',
        columns,
        records,
        'student_login_records_report.pdf',
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_branch_attendance(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)
    from django.db.models import Q, Avg
    branch = request.query_params.get('branch')
    staff_id = request.query_params.get('staff_id')

    branches = list(Employee.objects.values_list('branch', flat=True).distinct().order_by('branch'))
    branch_stats = {}
    for b in branches:
        branch_stats[b] = {
            'staff_count': Employee.objects.filter(branch=b).count(),
            'staff_with_batches': Employee.objects.filter(branch=b, batches__isnull=False).distinct().count(),
        }

    if not branch and not staff_id:
        total_staff = Employee.objects.count()
        staff_with_batches = Employee.objects.filter(batches__isnull=False).distinct().count()
        return Response({
            'view_mode': 'branches',
            'branches': branches,
            'branch_stats': branch_stats,
            'total_staff': total_staff,
            'staff_with_batches': staff_with_batches,
            'total_branches': len(branches),
            'total_students': active_students_queryset().count(),
            'total_batches': Batches.objects.count(),
            'total_attendance': StudentAttendance.objects.count(),
        })

    if branch and not staff_id:
        staff_list = Employee.objects.filter(branch=branch).order_by('first_name')
        attendance_data = []
        for staff in staff_list:
            batches = Batches.objects.filter(faculty=staff)
            if batches.exists():
                batch_data = []
                for batch in batches:
                    recent = list(StudentAttendance.objects.filter(batch=batch).select_related('student').order_by('-date')[:10])
                    batch_data.append({'batch': BatchSerializer(batch).data, 'attendance_count': len(recent)})
                attendance_data.append({
                    'staff': EmployeeSerializer(staff).data,
                    'batches': batch_data,
                    'batch_count': batches.count(),
                    'attendance_count': StudentAttendance.objects.filter(staff=staff).count(),
                })
        return Response({
            'view_mode': 'branch_staff',
            'branches': branches,
            'branch_stats': branch_stats,
            'branch_name': branch,
            'attendance_data': attendance_data,
            'staff_in_branch': staff_list.count(),
            'staff_with_batches': len(attendance_data),
        })

    if staff_id:
        try:
            staff = Employee.objects.get(id=staff_id)
            batches = Batches.objects.filter(faculty=staff)
            students = Students.objects.filter(
                Q(assigned_staff=staff) | Q(assigned_batch__faculty=staff)
            ).distinct()

            student_details = []
            for student in students:
                # -- Attendance --------------------------------------------
                att_qs = list(StudentAttendance.objects.filter(student=student).select_related('batch', 'staff').order_by('-date')[:50])
                total_att = len(att_qs)
                present_att = len([a for a in att_qs if a.status == 'Present'])
                att_pct = round((present_att / total_att * 100) if total_att > 0 else 0, 1)

                # -- Leave -------------------------------------------------
                leave_qs = list(StudentLeaveApplication.objects.filter(student=student).order_by('-applied_at'))

                # -- Support -----------------------------------------------
                support_qs = list(StudentSupportRequest.objects.filter(student=student.user).order_by('-created_at'))

                # -- Test Results ------------------------------------------
                test_qs = list(TestResult.objects.filter(student=student).select_related('test').order_by('-submitted_at'))

                # -- Quiz Results ------------------------------------------
                quiz_qs = list(QuizAttempt.objects.filter(student=student, quiz__quiz_scope='staff_batch').select_related('quiz').order_by('-submitted_at'))

                # -- Session Progress --------------------------------------
                progress_qs = Student_Session_Progress.objects.filter(student=student)
                total_sessions = progress_qs.count()
                sessions_completed = progress_qs.filter(completed=True).count()
                progress_pct = round((sessions_completed / total_sessions * 100) if total_sessions > 0 else 0, 1)
                doubts_count = progress_qs.filter(has_doubt=True).count()
                resolved_doubts = progress_qs.filter(doubt_resolved=True).count()
                last_progress = progress_qs.filter(completed=True).order_by('-completed_date').first()
                last_activity = last_progress.completed_date if last_progress else None
                # ---------------------------------------------------------

                student_details.append({
                    'student': StudentSerializer(student).data,
                    'attendance_records': [{
                        'date': str(a.date),
                        'status': a.status,
                        'batch_number': a.batch.batch_number if a.batch else '',
                        'remarks': a.remarks or '-',
                        'marked_by': f"{a.staff.first_name} {a.staff.last_name}" if a.staff else '-'
                    } for a in att_qs],
                    'attendance_total': total_att,
                    'attendance_present': present_att,
                    'attendance_percentage': att_pct,
                    'test_results': [{
                        'test_name': t.test.title if t.test else '',
                        'score': t.score,
                        'percentage': t.percentage,
                        'submitted_at': str(t.submitted_at)[:10] if t.submitted_at else ''
                    } for t in test_qs],
                    'test_count': len(test_qs),
                    'average_score': round(sum(t.percentage for t in test_qs) / len(test_qs), 1) if test_qs else 0,
                    'leave_requests': [{
                        'leave_type': l.leave_type,
                        'start_date': str(l.start_date),
                        'end_date': str(l.end_date),
                        'status': l.status,
                        'reason': l.reason
                    } for l in leave_qs],
                    'leaves_count': len(leave_qs),
                    'support_requests': [{
                        'message': s.message,
                        'status': s.status,
                        'created_at': str(s.created_at)[:10] if s.created_at else ''
                    } for s in support_qs],
                    'support_count': len(support_qs),
                    # -- Session progress fields ---------------------------
                    'sessions_completed': sessions_completed,
                    'total_sessions': total_sessions,
                    'progress_percentage': progress_pct,
                    'doubts_count': doubts_count,
                    'resolved_doubts': resolved_doubts,
                    'last_activity': last_activity,
                    # -- Quiz Results --------------------------------------
                    'quiz_results': [{
                        'quiz_title': a.quiz.title if a.quiz else '—',
                        'score': a.score or 0,
                        'total_marks': a.quiz.total_marks if a.quiz else 0,
                        'percentage': float(a.percentage or 0),
                        'passing_marks': a.quiz.passing_marks if a.quiz else 50,
                        'submitted_at': str(a.submitted_at)[:10] if a.submitted_at else '',
                    } for a in quiz_qs],
                    'quiz_count': len(quiz_qs),
                })

            all_att = StudentAttendance.objects.filter(student__in=students)
            total_att_all = all_att.count()
            present_att_all = all_att.filter(status='Present').count()

            return Response({
                'view_mode': 'staff_details',
                'branches': branches,
                'branch_stats': branch_stats,
                'branch_name': staff.branch,
                'staff': EmployeeSerializer(staff).data,
                'student_details': student_details,
                'total_batches': batches.count(),
                'total_students': students.count(),
                'total_sessions': CourseSession.objects.filter(batch__in=batches).count(),
                'overall_attendance_total': total_att_all,
                'overall_attendance_present': present_att_all,
                'overall_attendance_percentage': round((present_att_all / total_att_all * 100) if total_att_all > 0 else 0, 1),
            })
        except Employee.DoesNotExist:
            pass

    return Response({'view_mode': 'branches', 'branches': branches, 'branch_stats': branch_stats})


def _tracking_branch_values(branch):
    branch = (branch or '').strip()
    if branch in ('kuniyamuthur', 'kunniyamuthur'):
        return ['kuniyamuthur', 'kunniyamuthur']
    return [branch]


def _tracking_login_usage(staff):
    week_start = timezone.now() - timedelta(days=7)
    login_count = UserActivity.objects.filter(
        employee=staff,
        user_type='employee',
        login_time__gte=week_start,
    ).count()
    login_target = 7
    return {
        'login_usage_count': login_count,
        'login_usage_target': login_target,
        'login_usage_percentage': round(min(100, (login_count / login_target * 100) if login_target else 0), 1),
    }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def staff_batch_detail_report(request, batch_id):
    try:
        staff = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Staff profile not found'}, status=404)

    try:
        batch = Batches.objects.select_related('course_name', 'faculty').prefetch_related(
            'trainer_assignments__trainer'
        ).get(id=batch_id)
    except Batches.DoesNotExist:
        return Response({'error': 'Batch not found'}, status=404)

    is_active_trainer = _is_batch_trainer(batch, staff)
    is_previous_trainer = _is_previous_trainer_for_batch(batch, staff)
    if not (is_active_trainer or is_previous_trainer or is_admin_user(request.user)):
        return Response({'error': 'You do not have access to this batch'}, status=403)

    today = timezone.localdate()
    start_date = today - timedelta(days=29)
    start_dt = timezone.make_aware(datetime.combine(start_date, datetime.min.time()))
    end_dt = timezone.make_aware(datetime.combine(today + timedelta(days=1), datetime.min.time()))

    enrollment_qs = StudentBatchEnrollment.objects.filter(batch=batch)
    enrollment_student_ids = list(enrollment_qs.values_list('student_id', flat=True))
    reassigned_qs = ReassignedStudentRecord.objects.filter(source_batch=batch)
    reassigned_student_ids = list(reassigned_qs.exclude(student_id__isnull=True).values_list('student_id', flat=True))
    completed_qs = CompletedStudent.objects.filter(
        Q(batch_id=str(batch.id)) | Q(batch_number=batch.batch_number)
    )
    completed_student_pks = []
    completed_student_codes = []
    for original_id in completed_qs.values_list('original_student_id', flat=True):
        value = str(original_id or '').strip()
        if not value:
            continue
        completed_student_codes.append(value)
        if value.isdigit():
            completed_student_pks.append(int(value))

    batch_students_qs = Students.objects.filter(
        Q(id__in=enrollment_student_ids) |
        Q(id__in=reassigned_student_ids) |
        Q(id__in=completed_student_pks) |
        Q(student_id__in=completed_student_codes) |
        Q(assigned_batch=batch) |
        Q(previous_batch=batch)
    ).distinct().select_related('user', 'assigned_staff', 'assigned_batch')
    student_ids = list(batch_students_qs.values_list('id', flat=True))
    sessions_qs = CourseSession.objects.filter(batch=batch)
    session_ids = list(sessions_qs.values_list('id', flat=True))

    attendance_history_qs = StudentAttendance.objects.filter(
        batch=batch,
    ).select_related('student', 'staff', 'session')
    attendance_qs = attendance_history_qs.filter(
        date__gte=start_date,
        date__lte=today,
    )
    staff_attendance_qs = attendance_qs.filter(staff=staff)

    batch_materials_qs = StudyMaterial.objects.filter(
        Q(batch=batch) | Q(assignments__batch=batch),
    ).distinct().select_related('uploaded_by', 'batch')
    materials_qs = batch_materials_qs.filter(
        uploaded_at__gte=start_dt,
        uploaded_at__lt=end_dt,
    )
    quizzes_qs = Quiz.objects.filter(
        Q(assigned_batches=batch) | Q(batch=batch),
        quiz_scope='staff_batch',
        created_at__gte=start_dt,
        created_at__lt=end_dt,
    ).distinct().select_related('created_by')
    tests_qs = AssignedTest.objects.filter(
        batch=batch,
        assigned_date__gte=start_dt,
        assigned_date__lt=end_dt,
    ).select_related('test', 'test__created_by')
    staff_completion_qs = CourseSession.objects.filter(
        batch=batch,
        staff_completed=True,
        completed_date__date__gte=start_date,
        completed_date__date__lte=today,
    ).select_related('completed_by')
    student_progress_qs = Student_Session_Progress.objects.filter(
        session__batch=batch,
        updated_at__gte=start_dt,
        updated_at__lt=end_dt,
    ).filter(Q(completed=True) | Q(student_status='completed')).select_related('student', 'session')
    student_login_qs = UserActivity.objects.filter(
        student_id__in=student_ids,
        user_type='student',
        login_time__gte=start_dt,
        login_time__lt=end_dt,
    ).select_related('student')
    staff_login_qs = UserActivity.objects.filter(
        employee=staff,
        user_type='employee',
        login_time__gte=start_dt,
        login_time__lt=end_dt,
    ).order_by('-login_time')
    new_enrollment_qs = StudentBatchEnrollment.objects.filter(
        batch=batch,
        student_id__in=student_ids,
        assigned_at__gte=start_dt,
        assigned_at__lt=end_dt,
        is_active=True,
    ).select_related('student')

    def local_date(value):
        if not value:
            return None
        if isinstance(value, datetime):
            return timezone.localtime(value).date()
        return value

    day_map = {
        start_date + timedelta(days=offset): {
            'date': start_date + timedelta(days=offset),
            'attendance_marked_days': 0,
            'attendance_records': 0,
            'present_count': 0,
            'absent_count': 0,
            'quizzes_uploaded': 0,
            'tests_uploaded': 0,
            'materials_uploaded': 0,
            'student_logins': 0,
            'unique_student_logins': 0,
            'staff_completed_sessions': 0,
            'student_completed_sessions': 0,
            'new_students': 0,
        }
        for offset in range(30)
    }

    attendance_dates = set()
    for row in attendance_qs:
        item = day_map.get(row.date)
        if not item:
            continue
        attendance_dates.add(row.date)
        item['attendance_records'] += 1
        if str(row.status).lower() == 'present':
            item['present_count'] += 1
        elif str(row.status).lower() == 'absent':
            item['absent_count'] += 1
    for marked_date in attendance_dates:
        if marked_date in day_map:
            day_map[marked_date]['attendance_marked_days'] = 1

    for item in materials_qs:
        row = day_map.get(local_date(item.uploaded_at))
        if row:
            row['materials_uploaded'] += 1
    for item in quizzes_qs:
        row = day_map.get(local_date(item.created_at))
        if row:
            row['quizzes_uploaded'] += 1
    seen_test_ids_by_day = {}
    for item in tests_qs:
        day = local_date(item.assigned_date)
        if day not in day_map:
            continue
        seen_test_ids_by_day.setdefault(day, set()).add(item.test_id)
    for day, ids in seen_test_ids_by_day.items():
        day_map[day]['tests_uploaded'] = len(ids)

    unique_login_students_by_day = {}
    for item in student_login_qs:
        day = local_date(item.login_time)
        row = day_map.get(day)
        if not row:
            continue
        row['student_logins'] += 1
        unique_login_students_by_day.setdefault(day, set()).add(item.student_id)
    for day, ids in unique_login_students_by_day.items():
        day_map[day]['unique_student_logins'] = len(ids)

    staff_session_ids_by_day = {}
    for item in staff_completion_qs:
        staff_session_ids_by_day.setdefault(local_date(item.completed_date), set()).add(item.id)
    for day, ids in staff_session_ids_by_day.items():
        if day in day_map:
            day_map[day]['staff_completed_sessions'] = len(ids)

    student_done_ids_by_day = {}
    for item in student_progress_qs:
        day = local_date(item.updated_at)
        if day in day_map:
            student_done_ids_by_day.setdefault(day, set()).add((item.student_id, item.session_id))
    for day, ids in student_done_ids_by_day.items():
        day_map[day]['student_completed_sessions'] = len(ids)

    for item in new_enrollment_qs:
        day = local_date(item.assigned_at)
        if day in day_map:
            day_map[day]['new_students'] += 1

    total_sessions = sessions_qs.count()
    staff_completed_session_ids = set(sessions_qs.filter(staff_completed=True).values_list('id', flat=True))
    student_done_count = Student_Session_Progress.objects.filter(
        student_id__in=student_ids,
        session_id__in=session_ids,
    ).filter(Q(completed=True) | Q(student_status='completed')).count()
    student_progress_total = max(len(student_ids) * total_sessions, 0)

    student_login_counts = {
        row['student_id']: row['login_count']
        for row in UserActivity.objects.filter(
            student_id__in=student_ids,
            user_type='student',
            login_time__gte=start_dt,
            login_time__lt=end_dt,
        ).values('student_id').annotate(login_count=Count('id'))
    }
    attendance_counts = {
        row['student_id']: row
        for row in attendance_history_qs.filter(
            student_id__in=student_ids,
        ).values('student_id').annotate(
            total=Count('id'),
            present=Count('id', filter=Q(status='Present')),
        )
    }
    progress_counts = {
        row['student_id']: row
        for row in Student_Session_Progress.objects.filter(
            student_id__in=student_ids,
            session_id__in=session_ids,
        ).values('student_id').annotate(
            total=Count('id'),
            completed=Count('id', filter=Q(completed=True) | Q(student_status='completed')),
            staff_completed=Count('id', filter=Q(staff_completed=True)),
        )
    }
    enrollment_dates = {
        row.student_id: row.assigned_at
        for row in enrollment_qs.filter(student_id__in=student_ids)
    }
    active_enrollment_ids = set(enrollment_qs.filter(is_active=True).values_list('student_id', flat=True))
    reassigned_ids = set(reassigned_student_ids)
    completed_ids = set(completed_student_pks)
    completed_codes = set(completed_student_codes)

    quiz_results_qs = QuizAttempt.objects.filter(
        student_id__in=student_ids,
        quiz__quiz_scope='staff_batch',
        is_completed=True,
    ).filter(
        Q(quiz__assigned_batches=batch) | Q(quiz__batch=batch),
    ).distinct().select_related('student', 'quiz').order_by('-submitted_at', '-id')
    assigned_test_ids = AssignedTest.objects.filter(batch=batch).values_list('test_id', flat=True)
    test_results_qs = TestResult.objects.filter(
        student_id__in=student_ids,
        test_id__in=assigned_test_ids,
    ).select_related('student', 'test').order_by('-submitted_at', '-id')

    student_rows = []
    for student in batch_students_qs.order_by('first_name', 'last_name'):
        att = attendance_counts.get(student.id, {})
        progress = progress_counts.get(student.id, {})
        # Keep this student-specific: trainer completion is reported separately.
        progress_done = progress.get('completed', 0) or 0
        progress_total = progress.get('total', 0) or total_sessions
        assigned_at = enrollment_dates.get(student.id)
        if student.id in completed_ids or student.student_id in completed_codes:
            batch_status = 'completed'
        elif student.id in reassigned_ids or student.previous_batch_id == batch.id:
            batch_status = 'reassigned'
        elif student.id in active_enrollment_ids or student.assigned_batch_id == batch.id:
            batch_status = 'active'
        else:
            batch_status = 'removed'
        student_rows.append({
            'id': student.id,
            'student_id': student.student_id,
            'name': f"{student.first_name} {student.last_name or ''}".strip(),
            'email': student.email,
            'mobile_no': student.mobile_no,
            'assigned_at': assigned_at,
            'is_new': bool(assigned_at and assigned_at >= start_dt),
            'batch_status': batch_status,
            'login_count': student_login_counts.get(student.id, 0),
            'attendance_total': att.get('total', 0),
            'attendance_present': att.get('present', 0),
            'attendance_percentage': round((att.get('present', 0) / att.get('total', 0) * 100) if att.get('total', 0) else 0, 1),
            'sessions_completed': progress_done,
            'total_sessions': progress_total,
            'session_percentage': round((progress_done / progress_total * 100) if progress_total else 0, 1),
        })

    trainers = []
    if batch.faculty:
        trainers.append({
            'id': batch.faculty.id,
            'name': f"{batch.faculty.first_name} {batch.faculty.last_name or ''}".strip() or batch.faculty.user.username,
            'timing': batch.batch_timing,
            'primary': True,
        })
    for assignment in batch.trainer_assignments.all():
        if assignment.trainer_id and assignment.trainer_id not in {item['id'] for item in trainers}:
            trainers.append({
                'id': assignment.trainer_id,
                'name': f"{assignment.trainer.first_name} {assignment.trainer.last_name or ''}".strip() or assignment.trainer.user.username,
                'timing': assignment.batch_timing or batch.batch_timing,
                'primary': assignment.is_primary,
            })

    recent_uploads = []
    recent_uploads.extend({
        'type': 'Material',
        'title': item.title,
        'uploaded_by': f"{item.uploaded_by.first_name} {item.uploaded_by.last_name or ''}".strip() if item.uploaded_by else '',
        'date': item.uploaded_at,
    } for item in materials_qs.order_by('-uploaded_at')[:8])
    recent_uploads.extend({
        'type': 'Quiz',
        'title': item.title,
        'uploaded_by': f"{item.created_by.first_name} {item.created_by.last_name or ''}".strip() if item.created_by else '',
        'date': item.created_at,
    } for item in quizzes_qs.order_by('-created_at')[:8])
    recent_uploads.extend({
        'type': 'Test',
        'title': item.test.title if item.test else '',
        'uploaded_by': f"{item.test.created_by.first_name} {item.test.created_by.last_name or ''}".strip() if item.test and item.test.created_by else '',
        'date': item.assigned_date,
    } for item in tests_qs.order_by('-assigned_date')[:8])
    recent_uploads = sorted(recent_uploads, key=lambda item: item['date'] or timezone.now(), reverse=True)[:12]

    login_usage = _tracking_login_usage(staff)
    last_staff_login = staff_login_qs.first()
    return Response({
        'batch': {
            'id': batch.id,
            'batch_number': batch.batch_number,
            'batch_code': batch.batch_code,
            'display_name': batch.batch_code or batch.batch_number,
            'course': batch.course_name.course_name if batch.course_name else '',
            'course_type': batch.course_type,
            'branch': batch.branch,
            'timing': batch.batch_timing,
            'start_date': batch.start_date,
            'end_date': batch.end_date,
            'created_at': batch.created_at,
            'access_status': 'previous' if is_previous_trainer and not is_active_trainer else 'active',
            'trainers': trainers,
        },
        'period': {
            'from': start_date,
            'to': today,
            'days': 30,
        },
        'staff_login': {
            **login_usage,
            'last_week_count': staff_login_qs.count(),
            'last_month_count': staff_login_qs.count(),
            'last_login': last_staff_login.login_time if last_staff_login else None,
            'records': [{
                'login_time': item.login_time,
                'logout_time': item.logout_time,
                'last_seen': item.last_seen,
            } for item in staff_login_qs],
        },
        'summary': {
            'student_count': len(student_ids),
            'new_students': new_enrollment_qs.count(),
            'attendance_marked_days': len(attendance_dates),
            'attendance_records': attendance_history_qs.count(),
            'quizzes_uploaded': quizzes_qs.count(),
            'tests_uploaded': tests_qs.values('test_id').distinct().count(),
            # Keep Materials on the same rolling 30-day window as Tests and
            # Quizzes in Batch Details.
            'materials_uploaded': materials_qs.count(),
            'student_logins': student_login_qs.count(),
            'unique_student_logins': student_login_qs.values('student_id').distinct().count(),
            'staff_completed_sessions': len(staff_completed_session_ids),
            'total_sessions': total_sessions,
            'staff_session_percentage': round((len(staff_completed_session_ids) / total_sessions * 100) if total_sessions else 0, 1),
            'student_completed_sessions': student_done_count,
            'student_total_session_slots': student_progress_total,
            'student_session_percentage': round((student_done_count / student_progress_total * 100) if student_progress_total else 0, 1),
        },
        'daily_rows': [day_map[day] for day in sorted(day_map.keys(), reverse=True)],
        'students': student_rows,
        'attendance_records': [{
            'id': item.id,
            'date': item.date,
            'student_name': f"{item.student.first_name} {item.student.last_name or ''}".strip() if item.student else '',
            'student_id': item.student.student_id if item.student else '',
            'batch_status': next((row['batch_status'] for row in student_rows if row['id'] == item.student_id), ''),
            'status': item.status,
            'marked_by': f"{item.staff.first_name} {item.staff.last_name or ''}".strip() if item.staff else '',
            'session': f"Session {item.session.session_number}" if item.session else '',
            'remarks': item.remarks or '',
        } for item in attendance_history_qs.order_by('-date', 'student__first_name', 'student__last_name')[:1000]],
        'quiz_results': [{
            'id': item.id,
            'student_db_id': item.student_id,
            'student_id': item.student.student_id if item.student else '',
            'student_name': f"{item.student.first_name} {item.student.last_name or ''}".strip() if item.student else '',
            'batch_status': next((row['batch_status'] for row in student_rows if row['id'] == item.student_id), ''),
            'quiz_title': item.quiz.title if item.quiz else '',
            'attempt_number': item.attempt_number,
            'score': item.score or 0,
            'total_marks': item.quiz.total_marks if item.quiz else 0,
            'percentage': float(item.percentage or 0),
            'is_passed': item.is_passed,
            'submitted_at': item.submitted_at,
        } for item in quiz_results_qs],
        'test_results': [{
            'id': item.id,
            'student_db_id': item.student_id,
            'student_id': item.student.student_id if item.student else '',
            'student_name': f"{item.student.first_name} {item.student.last_name or ''}".strip() if item.student else '',
            'batch_status': next((row['batch_status'] for row in student_rows if row['id'] == item.student_id), ''),
            'test_title': item.test.title if item.test else '',
            'mark': item.manual_mark if item.manual_mark is not None else item.score,
            'max_marks': item.max_marks if item.max_marks is not None else item.total_questions,
            'percentage': float(item.percentage or 0),
            'evaluated': item.manual_mark is not None,
            'submitted_at': item.submitted_at,
        } for item in test_results_qs],
        'student_login_records': [{
            'id': item.id,
            'login_time': item.login_time,
            'logout_time': item.logout_time,
            'last_seen': item.last_seen,
            'student_name': f"{item.student.first_name} {item.student.last_name or ''}".strip() if item.student else '',
            'student_id': item.student.student_id if item.student else '',
        } for item in student_login_qs.order_by('-login_time')],
        'recent_uploads': recent_uploads,
    })


def _is_counselor_staff(staff):
    return (getattr(staff, 'designation', '') or '').strip().lower() == 'counselor'


def _tracking_percent_of_target(value, target):
    return round(min(100, (value / target * 100) if target else 0), 1)


def _tracking_counselor_metrics(staff):
    now = timezone.now()
    week_since = now - timedelta(days=7)
    month_since = now - timedelta(days=30)
    branch_values = _tracking_branch_values(staff.branch)

    branch_students = active_students_for_branch(staff.branch)
    branch_batches = Batches.objects.filter(branch__in=branch_values)
    assigned_students = assigned_students_for_branch(staff.branch)
    fee_payments = FeePayment.objects.filter(student__branch__in=branch_values)
    fee_transactions = FeeTransaction.objects.filter(
        Q(collected_by=staff.user) | Q(fee_payment__student__branch__in=branch_values), voided_at__isnull=True,
    ).distinct()
    login_usage = _tracking_login_usage(staff)

    week_students_added = branch_students.filter(created_at__gte=week_since).count()
    month_students_added = branch_students.filter(created_at__gte=month_since).count()
    week_batches_added = branch_batches.filter(created_at__gte=week_since).count()
    month_batches_added = branch_batches.filter(created_at__gte=month_since).count()
    week_students_assigned = assigned_students.filter(updated_at__gte=week_since).count()
    month_students_assigned = assigned_students.filter(updated_at__gte=month_since).count()
    week_fee_managed = fee_transactions.filter(paid_at__gte=week_since).count()
    month_fee_managed = fee_transactions.filter(paid_at__gte=month_since).count()

    performance_graph = {
        'students_added': _tracking_percent_of_target(month_students_added, 30),
        'batches_added': _tracking_percent_of_target(month_batches_added, 6),
        'students_assigned': _tracking_percent_of_target(month_students_assigned, 30),
        'fee_management': _tracking_percent_of_target(month_fee_managed, 30),
        'login_usage': login_usage['login_usage_percentage'],
    }
    activity_score = round(sum(performance_graph.values()) / len(performance_graph), 1)

    return {
        'branch_students': branch_students,
        'branch_batches': branch_batches,
        'assigned_students': assigned_students,
        'fee_payments': fee_payments,
        'fee_transactions': fee_transactions,
        'login_usage': login_usage,
        'week_since': week_since,
        'month_since': month_since,
        'week_students_added': week_students_added,
        'month_students_added': month_students_added,
        'week_batches_added': week_batches_added,
        'month_batches_added': month_batches_added,
        'week_students_assigned': week_students_assigned,
        'month_students_assigned': month_students_assigned,
        'week_fee_managed': week_fee_managed,
        'month_fee_managed': month_fee_managed,
        'performance_graph': performance_graph,
        'activity_score': min(activity_score, 100),
    }


def _tracking_batch_completion(batch, staff, batch_students=None):
    sessions = list(CourseSession.objects.filter(batch=batch).order_by('session_number'))
    session_ids = [session.id for session in sessions]
    total_sessions = len(session_ids)
    if batch_students is None:
        batch_students = active_students_for_batch(batch)
    student_ids = list(batch_students.values_list('id', flat=True))
    student_count = len(student_ids)
    if not total_sessions or not student_count:
        return {'completed_sessions': 0, 'total_sessions': total_sessions, 'percentage': 0}

    staff_done_session_ids = set(
        CourseSession.objects.filter(id__in=session_ids, staff_completed=True).values_list('id', flat=True)
    )

    staff_progress_counts = {
        row['session_id']: row['done_count']
        for row in Student_Session_Progress.objects.filter(
            session_id__in=session_ids,
            student_id__in=student_ids,
            staff_completed=True,
        ).values('session_id').annotate(done_count=Count('student_id', distinct=True))
    }
    student_completed_counts = {
        row['session_id']: row['done_count']
        for row in Student_Session_Progress.objects.filter(
            session_id__in=session_ids,
            student_id__in=student_ids,
        ).filter(
            Q(completed=True) | Q(student_status='completed')
        ).values('session_id').annotate(done_count=Count('student_id', distinct=True))
    }

    completed_sessions = 0
    for session_id in session_ids:
        if session_id not in staff_done_session_ids:
            continue
        students_done = student_completed_counts.get(session_id, 0)
        # Older session rows only stored staff_completed. Use that data until students start confirming sessions.
        if students_done == 0 and staff_progress_counts.get(session_id, 0) == student_count:
            students_done = staff_progress_counts.get(session_id, 0)
        if students_done == student_count:
            completed_sessions += 1

    return {
        'completed_sessions': completed_sessions,
        'total_sessions': total_sessions,
        'percentage': round((completed_sessions / total_sessions * 100) if total_sessions else 0, 1),
    }


def _tracking_staff_card_summary(staff):
    if _is_counselor_staff(staff):
        metrics = _tracking_counselor_metrics(staff)
        login_qs = UserActivity.objects.filter(employee=staff, user_type='employee').order_by('-login_time')
        last_login = login_qs.first()
        return {
            'staff': EmployeeSerializer(staff).data,
            'tracking_type': 'counselor',
            'batch_count': metrics['branch_batches'].count(),
            'student_count': metrics['branch_students'].count(),
            'assigned_students_count': metrics['assigned_students'].count(),
            'completed_students_count': completed_students_for_branch(staff.branch).count(),
            'attendance_marked_count': 0,
            'attendance_days_count': 0,
            'sessions_completed': 0,
            'total_sessions': 0,
            'session_completion_percentage': 0,
            'materials_uploaded': 0,
            'materials_assigned': 0,
            'material_batch_count': 0,
            'tests_created': 0,
            'tests_assigned': 0,
            'quizzes_created': 0,
            'quiz_attempts': 0,
            'new_batches_count': metrics['month_batches_added'],
            'new_students_count': metrics['month_students_added'],
            'week_students_added': metrics['week_students_added'],
            'month_students_added': metrics['month_students_added'],
            'week_batches_added': metrics['week_batches_added'],
            'month_batches_added': metrics['month_batches_added'],
            'week_students_assigned': metrics['week_students_assigned'],
            'month_students_assigned': metrics['month_students_assigned'],
            'week_fee_managed': metrics['week_fee_managed'],
            'month_fee_managed': metrics['month_fee_managed'],
            'fee_records_count': metrics['fee_payments'].count(),
            'fee_transactions_count': metrics['fee_transactions'].count(),
            'login_count': login_qs.count(),
            'login_usage_count': metrics['login_usage']['login_usage_count'],
            'login_usage_target': metrics['login_usage']['login_usage_target'],
            'last_login': last_login.login_time if last_login else None,
            'last_seen': last_login.last_seen if last_login else None,
            'performance_graph': metrics['performance_graph'],
            'activity_score': metrics['activity_score'],
        }

    batches = Batches.objects.filter(faculty=staff)
    batch_count = batches.count()
    students = active_students_for_staff(staff)
    sessions_total = CourseSession.objects.filter(batch__in=batches).count()
    sessions_completed = CourseSession.objects.filter(
        batch__in=batches,
        staff_completed=True,
    ).count()
    login_qs = UserActivity.objects.filter(employee=staff, user_type='employee').order_by('-login_time')
    last_login = login_qs.first()
    login_usage = _tracking_login_usage(staff)
    materials_uploaded = StudyMaterial.objects.filter(uploaded_by=staff).count()
    quizzes_created = Quiz.objects.filter(created_by=staff).count()
    batch_completion_percentage = round((sessions_completed / sessions_total * 100) if sessions_total else 0, 1)
    score_parts = [
        batch_completion_percentage,
        min((quizzes_created / max(batch_count, 1)) * 100, 100),
        min((materials_uploaded / max(batch_count, 1)) * 100, 100),
        login_usage['login_usage_percentage'],
    ]
    activity_score = round(sum(score_parts) / len(score_parts), 1)
    return {
        'staff': EmployeeSerializer(staff).data,
        'batch_count': batch_count,
        'student_count': students.count(),
        'completed_students_count': completed_students_for_staff(staff).count(),
        'attendance_marked_count': StudentAttendance.objects.filter(staff=staff).count(),
        'attendance_days_count': StudentAttendance.objects.filter(staff=staff).values('date').distinct().count(),
        'sessions_completed': sessions_completed,
        'total_sessions': sessions_total,
        'session_completion_percentage': batch_completion_percentage,
        'materials_uploaded': materials_uploaded,
        'materials_assigned': 0,
        'material_batch_count': 0,
        'tests_created': QuizTest.objects.filter(created_by=staff).count(),
        'tests_assigned': 0,
        'quizzes_created': quizzes_created,
        'quiz_attempts': 0,
        'new_batches_count': batches.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
        'new_students_count': students.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
        'login_count': login_qs.count(),
        'login_usage_count': login_usage['login_usage_count'],
        'login_usage_target': login_usage['login_usage_target'],
        'last_login': last_login.login_time if last_login else None,
        'last_seen': last_login.last_seen if last_login else None,
        'performance_graph': {},
        'activity_score': min(activity_score, 100),
    }


def _tracking_staff_summary(staff):
    if _is_counselor_staff(staff):
        metrics = _tracking_counselor_metrics(staff)
        login_qs = UserActivity.objects.filter(employee=staff, user_type='employee').order_by('-login_time')
        last_login = login_qs.first()
        return {
            'staff': EmployeeSerializer(staff).data,
            'tracking_type': 'counselor',
            'batch_count': metrics['branch_batches'].count(),
            'completed_batch_count': 0,
            'student_count': metrics['branch_students'].count(),
            'assigned_students_count': metrics['assigned_students'].count(),
            'completed_students_count': completed_students_for_branch(staff.branch).count(),
            'attendance_marked_count': 0,
            'attendance_days_count': 0,
            'sessions_completed': 0,
            'total_sessions': 0,
            'session_completion_percentage': 0,
            'materials_uploaded': 0,
            'materials_assigned': 0,
            'material_batch_count': 0,
            'tests_created': 0,
            'tests_assigned': 0,
            'quizzes_created': 0,
            'quiz_attempts': 0,
            'new_batches_count': metrics['month_batches_added'],
            'new_students_count': metrics['month_students_added'],
            'week_students_added': metrics['week_students_added'],
            'month_students_added': metrics['month_students_added'],
            'week_batches_added': metrics['week_batches_added'],
            'month_batches_added': metrics['month_batches_added'],
            'week_students_assigned': metrics['week_students_assigned'],
            'month_students_assigned': metrics['month_students_assigned'],
            'week_fee_managed': metrics['week_fee_managed'],
            'month_fee_managed': metrics['month_fee_managed'],
            'fee_records_count': metrics['fee_payments'].count(),
            'fee_transactions_count': metrics['fee_transactions'].count(),
            'login_count': login_qs.count(),
            'login_usage_count': metrics['login_usage']['login_usage_count'],
            'login_usage_target': metrics['login_usage']['login_usage_target'],
            'last_login': last_login.login_time if last_login else None,
            'last_seen': last_login.last_seen if last_login else None,
            'performance_graph': metrics['performance_graph'],
            'activity_score': metrics['activity_score'],
        }

    new_since = timezone.now() - timedelta(days=7)
    batches = Batches.objects.filter(faculty=staff)
    batch_count = batches.count()
    students = active_students_for_staff(staff)
    attendance_total = StudentAttendance.objects.filter(staff=staff).count()
    attendance_dates = StudentAttendance.objects.filter(staff=staff).values('date').distinct().count()
    batch_completion_stats = [_tracking_batch_completion(batch, staff) for batch in batches]
    sessions_total = sum(item['total_sessions'] for item in batch_completion_stats)
    sessions_completed = sum(item['completed_sessions'] for item in batch_completion_stats)
    completed_batch_count = sum(
        1 for item in batch_completion_stats
        if item['total_sessions'] > 0 and item['completed_sessions'] == item['total_sessions']
    )
    login_qs = UserActivity.objects.filter(employee=staff, user_type='employee').order_by('-login_time')
    last_login = login_qs.first()
    login_usage = _tracking_login_usage(staff)
    materials_uploaded = StudyMaterial.objects.filter(uploaded_by=staff).count()
    material_assignments = StudyMaterialAssignment.objects.filter(assigned_by=staff)
    materials_assigned = material_assignments.count()
    material_batch_count = material_assignments.values('batch_id').distinct().count()
    quizzes_created = Quiz.objects.filter(created_by=staff).count()
    quiz_attempts = QuizAttempt.objects.filter(
        Q(quiz__assigned_batches__in=batches) | Q(quiz__batch__in=batches),
        quiz__quiz_scope='staff_batch',
        is_completed=True,
    ).distinct().count()
    completed_students = completed_students_for_staff(staff).count()

    def percent_of_target(value, target):
        return round(min(100, (value / target * 100) if target else 0), 1)

    batch_completion_percentage = round((completed_batch_count / batch_count * 100) if batch_count else 0, 1)
    performance_graph = {
        'batch_completion': batch_completion_percentage,
        'quiz_upload': percent_of_target(quizzes_created, max(batch_count, 1)),
        'material_upload': percent_of_target(materials_uploaded, max(batch_count, 1)),
        'login_usage': login_usage['login_usage_percentage'],
    }
    activity_score = round(sum(performance_graph.values()) / len(performance_graph), 1)

    return {
        'staff': EmployeeSerializer(staff).data,
        'batch_count': batch_count,
        'completed_batch_count': completed_batch_count,
        'student_count': students.count(),
        'completed_students_count': completed_students,
        'attendance_marked_count': attendance_total,
        'attendance_days_count': attendance_dates,
        'sessions_completed': sessions_completed,
        'total_sessions': sessions_total,
        'session_completion_percentage': batch_completion_percentage,
        'materials_uploaded': materials_uploaded,
        'materials_assigned': materials_assigned,
        'material_batch_count': material_batch_count,
        'tests_created': 0,
        'tests_assigned': 0,
        'quizzes_created': quizzes_created,
        'quiz_attempts': quiz_attempts,
        'new_batches_count': batches.filter(created_at__gte=new_since).count(),
        'new_students_count': students.filter(created_at__gte=new_since).count(),
        'login_count': login_qs.count(),
        'login_usage_count': login_usage['login_usage_count'],
        'login_usage_target': login_usage['login_usage_target'],
        'last_login': last_login.login_time if last_login else None,
        'last_seen': last_login.last_seen if last_login else None,
        'performance_graph': performance_graph,
        'activity_score': min(activity_score, 100),
    }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_employee_tracking(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)

    branch = request.query_params.get('branch')
    staff_id = request.query_params.get('staff_id')

    raw_branches = Employee.objects.exclude(branch__isnull=True).exclude(branch='').values_list('branch', flat=True).distinct()
    branch_order = ['100ft', 'hopes', 'kuniyamuthur']

    def canonical_branch(value):
        value = (value or '').strip()
        if value == 'kunniyamuthur':
            return 'kuniyamuthur'
        return value

    branches = sorted(
        {canonical_branch(item) for item in raw_branches if canonical_branch(item)},
        key=lambda value: (branch_order.index(value) if value in branch_order else len(branch_order), value),
    )

    branch_cards = []
    for item in branches:
        values = _tracking_branch_values(item)
        staff_qs = Employee.objects.filter(branch__in=values)
        branch_batches = Batches.objects.filter(branch__in=values)
        branch_students = get_active_students_queryset().filter(branch__in=values).distinct()
        branch_attendance = StudentAttendance.objects.filter(staff__branch__in=values).count()
        branch_daily_sessions = DailySessionCompletion.objects.filter(
            faculty__branch__in=values,
            completed=True,
        ).values('session_id').distinct().count()
        branch_direct_sessions = CourseSession.objects.filter(batch__branch__in=values, staff_completed=True).count()
        branch_progress_sessions = Student_Session_Progress.objects.filter(
            session__batch__branch__in=values,
            staff_completed=True,
        ).values('session_id').distinct().count()
        branch_sessions_completed = max(branch_daily_sessions, branch_direct_sessions, branch_progress_sessions)
        branch_material_uploads = StudyMaterial.objects.filter(uploaded_by__branch__in=values).count()
        branch_material_assignments = StudyMaterialAssignment.objects.filter(assigned_by__branch__in=values).count()
        branch_quizzes_created = Quiz.objects.filter(created_by__branch__in=values).count()
        branch_login_days = UserActivity.objects.filter(
            user_type='employee',
            employee__branch__in=values,
            login_time__gte=timezone.now() - timedelta(days=7),
        ).count()
        branch_score_parts = [
            min(branch_sessions_completed * 2, 30),
            min((branch_material_uploads + branch_material_assignments) * 3, 25),
            min(branch_quizzes_created * 4, 25),
            min(branch_login_days * 3, 20),
        ]
        branch_cards.append({
            'branch': item,
            'staff_count': staff_qs.count(),
            'student_count': branch_students.count(),
            'batch_count': branch_batches.count(),
            'attendance_marked_count': branch_attendance,
            'sessions_completed': branch_sessions_completed,
            'materials_count': branch_material_uploads + branch_material_assignments,
            'tests_count': 0,
            'quizzes_count': branch_quizzes_created,
            'login_count': UserActivity.objects.filter(user_type='employee', employee__branch__in=values).count(),
            'activity_score': min(round(sum(branch_score_parts), 1), 100),
        })

    if not branch and not staff_id:
        return Response({
            'view_mode': 'branches',
            'branches': branches,
            'branch_cards': branch_cards,
            'totals': {
                'branches': len(branches),
                'staff': Employee.objects.count(),
                'students': active_students_queryset().count(),
                'batches': Batches.objects.count(),
            },
        })

    if branch and not staff_id:
        staff_qs = Employee.objects.filter(branch__in=_tracking_branch_values(branch)).order_by('first_name', 'last_name')
        staff_summaries = [_tracking_staff_card_summary(staff) for staff in staff_qs]
        return Response({
            'view_mode': 'branch_staff',
            'branch': canonical_branch(branch),
            'branches': branches,
            'branch_cards': branch_cards,
            'staff': staff_summaries,
            'totals': {
                'staff': staff_qs.count(),
                'students': sum(item['student_count'] for item in staff_summaries),
                'batches': sum(item['batch_count'] for item in staff_summaries),
                'completed_students': sum(item['completed_students_count'] for item in staff_summaries),
            },
        })

    if staff_id:
        try:
            staff = Employee.objects.get(id=staff_id)
        except Employee.DoesNotExist:
            return Response({'error': 'Staff not found'}, status=404)

        summary = _tracking_staff_summary(staff)
        new_since = timezone.now() - timedelta(days=7)
        if summary.get('tracking_type') == 'counselor':
            branch_values = _tracking_branch_values(staff.branch)
            month_since = timezone.now() - timedelta(days=30)
            students = active_students_for_branch(staff.branch).select_related('assigned_batch', 'assigned_staff').order_by('first_name', 'last_name')
            last_month_students = students.filter(created_at__gte=month_since).order_by('-created_at')
            fee_transactions_qs = FeeTransaction.objects.filter(
                Q(collected_by=staff.user) | Q(fee_payment__student__branch__in=branch_values), voided_at__isnull=True,
            ).select_related('fee_payment__student', 'fee_payment__batch').distinct().order_by('-paid_at')
            login_records = UserActivity.objects.filter(employee=staff, user_type='employee').order_by('-login_time')[:20]
            weekly_login_records = UserActivity.objects.filter(
                employee=staff,
                user_type='employee',
                login_time__gte=timezone.now() - timedelta(days=7),
            ).order_by('-login_time')
            student_rows = [{
                'id': student.id,
                'student_id': student.student_id,
                'name': f"{student.first_name} {student.last_name or ''}".strip(),
                'email': student.email,
                'mobile_no': student.mobile_no,
                'batch': student.assigned_batch.batch_number if student.assigned_batch else '',
                'assigned_staff': f"{student.assigned_staff.first_name} {student.assigned_staff.last_name or ''}".strip() if student.assigned_staff else '',
                'assigned': bool(student.assigned_batch_id or student.assigned_staff_id),
                'is_new': student.created_at >= new_since,
                'created_at': student.created_at,
                'updated_at': student.updated_at,
            } for student in students[:100]]
            last_month_student_rows = [{
                'id': student.id,
                'student_id': student.student_id,
                'name': f"{student.first_name} {student.last_name or ''}".strip(),
                'email': student.email,
                'mobile_no': student.mobile_no,
                'batch': student.assigned_batch.batch_number if student.assigned_batch else '',
                'assigned_staff': f"{student.assigned_staff.first_name} {student.assigned_staff.last_name or ''}".strip() if student.assigned_staff else '',
                'created_at': student.created_at,
            } for student in last_month_students[:100]]

            return Response({
                'view_mode': 'staff_detail',
                'branch': canonical_branch(staff.branch),
                'branches': branches,
                'branch_cards': branch_cards,
                'staff': summary,
                'charts': {
                    'students_added': summary['performance_graph']['students_added'],
                    'batches_added': summary['performance_graph']['batches_added'],
                    'students_assigned': summary['performance_graph']['students_assigned'],
                    'fee_management': summary['performance_graph']['fee_management'],
                    'login_usage': summary['performance_graph']['login_usage'],
                    'activity_score': summary['activity_score'],
                    'content_total': 0,
                },
                'highlights': {
                    'new_batches': summary['new_batches_count'],
                    'new_students': summary['new_students_count'],
                    'new_since': month_since,
                    'last_month_students_count': summary['month_students_added'],
                    'week_students_added': summary['week_students_added'],
                    'month_students_added': summary['month_students_added'],
                    'week_batches_added': summary['week_batches_added'],
                    'month_batches_added': summary['month_batches_added'],
                    'week_students_assigned': summary['week_students_assigned'],
                    'month_students_assigned': summary['month_students_assigned'],
                    'week_fee_managed': summary['week_fee_managed'],
                    'month_fee_managed': summary['month_fee_managed'],
                },
                'batches': [],
                'batch_details': [],
                'students': student_rows,
                'last_month_added_students': last_month_student_rows,
                'fee_transactions': [{
                    'student': f"{item.fee_payment.student.first_name} {item.fee_payment.student.last_name or ''}".strip() if item.fee_payment and item.fee_payment.student else '',
                    'student_id': item.fee_payment.student.student_id if item.fee_payment and item.fee_payment.student else '',
                    'batch': item.fee_payment.batch.batch_number if item.fee_payment and item.fee_payment.batch else '',
                    'amount': item.amount,
                    'payment_mode': item.payment_mode,
                    'paid_at': item.paid_at,
                    'bill_generated': item.bill_generated,
                } for item in fee_transactions_qs[:30]],
                'recent_attendance': [],
                'session_completions': [],
                'materials': [],
                'tests': [],
                'quizzes': [],
                'login_records': [{
                    'login_time': item.login_time,
                    'logout_time': item.logout_time,
                    'last_seen': item.last_seen,
                } for item in login_records],
                'weekly_login_records': [{
                    'login_time': item.login_time,
                    'logout_time': item.logout_time,
                    'last_seen': item.last_seen,
                } for item in weekly_login_records],
            })

        batches = Batches.objects.filter(faculty=staff).select_related('course_name').order_by('-created_at')
        students = Students.objects.filter(
            Q(assigned_staff=staff) | Q(assigned_batch__faculty=staff)
        ).select_related('assigned_batch').distinct().order_by('first_name', 'last_name')

        attendance_qs = StudentAttendance.objects.filter(staff=staff).select_related('student', 'batch').order_by('-date', '-created_at')
        attendance_total = attendance_qs.count()
        attendance_present = attendance_qs.filter(status='Present').count()
        session_completions = DailySessionCompletion.objects.filter(
            faculty=staff,
            session__batch__in=batches,
        ).select_related('session', 'session__batch').order_by('-completion_date')[:20]
        login_records = UserActivity.objects.filter(employee=staff, user_type='employee').order_by('-login_time')[:20]
        materials = StudyMaterial.objects.filter(uploaded_by=staff).select_related('batch').order_by('-uploaded_at')[:15]
        tests = QuizTest.objects.filter(created_by=staff).order_by('-created_at')[:15]
        quizzes = Quiz.objects.filter(created_by=staff).select_related('batch').order_by('-created_at')[:15]
        weekly_login_records = UserActivity.objects.filter(
            employee=staff,
            user_type='employee',
            login_time__gte=timezone.now() - timedelta(days=7),
        ).order_by('-login_time')

        student_rows = []
        for student in students[:80]:
            student_att = StudentAttendance.objects.filter(student=student, batch=student.assigned_batch)
            student_present = student_att.filter(status='Present').count()
            progress_qs = Student_Session_Progress.objects.filter(student=student, session__batch=student.assigned_batch)
            total_progress = progress_qs.count()
            done_progress = progress_qs.filter(Q(completed=True) | Q(student_status='completed')).count()
            if done_progress == 0:
                done_progress = progress_qs.filter(staff_completed=True).count()
            student_rows.append({
                'id': student.id,
                'student_id': student.student_id,
                'name': f"{student.first_name} {student.last_name or ''}".strip(),
                'email': student.email,
                'mobile_no': student.mobile_no,
                'batch': student.assigned_batch.batch_number if student.assigned_batch else '',
                'attendance_total': student_att.count(),
                'attendance_present': student_present,
                'attendance_percentage': round((student_present / student_att.count() * 100) if student_att.count() else 0, 1),
                'sessions_completed': done_progress,
                'total_sessions': total_progress,
                'session_percentage': round((done_progress / total_progress * 100) if total_progress else 0, 1),
                'is_new': student.created_at >= new_since,
                'created_at': student.created_at,
            })

        batch_details = []
        for batch in batches:
            batch_students = Students.objects.filter(
                Q(assigned_staff=staff) | Q(assigned_batch=batch),
                assigned_batch=batch,
            ).distinct().order_by('first_name', 'last_name')
            completion = _tracking_batch_completion(batch, staff, batch_students)
            total_sessions = completion['total_sessions']
            completed_sessions = completion['completed_sessions']
            batch_attendance = StudentAttendance.objects.filter(batch=batch, staff=staff)
            batch_attendance_total = batch_attendance.count()
            batch_attendance_present = batch_attendance.filter(status='Present').count()
            batch_material_uploads = StudyMaterial.objects.filter(uploaded_by=staff, batch=batch)
            batch_materials = StudyMaterialAssignment.objects.filter(assigned_by=staff, batch=batch)
            batch_material_ids = set(batch_material_uploads.values_list('id', flat=True))
            batch_material_ids.update(
                StudyMaterialAssignment.objects.filter(
                    material__uploaded_by=staff,
                    batch=batch,
                ).values_list('material_id', flat=True)
            )
            batch_uploaded_materials = StudyMaterial.objects.filter(id__in=batch_material_ids)
            batch_tests = AssignedTest.objects.filter(batch=batch, test__created_by=staff)
            batch_quizzes = Quiz.objects.filter(
                Q(assigned_batches=batch) | Q(batch=batch),
                created_by=staff,
                quiz_scope='staff_batch',
            ).distinct()

            batch_student_rows = []
            for student in batch_students:
                student_att = StudentAttendance.objects.filter(student=student, batch=batch)
                student_att_total = student_att.count()
                student_att_present = student_att.filter(status='Present').count()
                student_progress = Student_Session_Progress.objects.filter(student=student, session__batch=batch)
                student_sessions_total = student_progress.count() or total_sessions
                student_sessions_done = student_progress.filter(Q(completed=True) | Q(student_status='completed')).count()
                if student_sessions_done == 0:
                    student_sessions_done = student_progress.filter(staff_completed=True).count()
                batch_student_rows.append({
                    'id': student.id,
                    'student_id': student.student_id,
                    'name': f"{student.first_name} {student.last_name or ''}".strip(),
                    'mobile_no': student.mobile_no,
                    'email': student.email,
                    'created_at': student.created_at,
                    'is_new': student.created_at >= new_since,
                    'attendance_total': student_att_total,
                    'attendance_present': student_att_present,
                    'attendance_percentage': round((student_att_present / student_att_total * 100) if student_att_total else 0, 1),
                    'sessions_completed': student_sessions_done,
                    'total_sessions': student_sessions_total,
                    'session_percentage': round((student_sessions_done / student_sessions_total * 100) if student_sessions_total else 0, 1),
                })

            batch_details.append({
                'id': batch.id,
                'batch_number': batch.batch_number,
                'batch_code': batch.batch_code,
                'display_name': batch.batch_code or batch.batch_number,
                'course': batch.course_name.course_name if batch.course_name else '',
                'course_type': batch.course_type,
                'timing': batch.batch_timing,
                'branch': batch.branch,
                'start_date': batch.start_date,
                'end_date': batch.end_date,
                'created_at': batch.created_at,
                'is_new': batch.created_at >= new_since,
                'student_count': batch_students.count(),
                'new_student_count': batch_students.filter(created_at__gte=new_since).count(),
                'total_sessions': total_sessions,
                'sessions_completed': completed_sessions,
                'session_percentage': completion['percentage'],
                'attendance_total': batch_attendance_total,
                'attendance_present': batch_attendance_present,
                'attendance_percentage': round((batch_attendance_present / batch_attendance_total * 100) if batch_attendance_total else 0, 1),
                'materials_uploaded': batch_uploaded_materials.count(),
                'materials_assigned': batch_materials.count(),
                'tests_uploaded': batch_tests.values('test_id').distinct().count(),
                'tests_assigned': batch_tests.count(),
                'quizzes_uploaded': batch_quizzes.count(),
                'content_upload_total': batch_uploaded_materials.count() + batch_quizzes.count(),
                'recent_uploads': (
                    [{
                        'kind': 'Material',
                        'title': item.title,
                        'date': item.uploaded_at,
                    } for item in batch_uploaded_materials.order_by('-uploaded_at')[:5]] +
                    [{
                        'kind': 'Test',
                        'title': item.test.title if item.test else '',
                        'date': item.assigned_date,
                    } for item in batch_tests.select_related('test').order_by('-assigned_date')[:5]] +
                    [{
                        'kind': 'Quiz',
                        'title': item.title,
                        'date': item.created_at,
                    } for item in batch_quizzes.order_by('-created_at')[:5]]
                )[:8],
                'students': batch_student_rows,
            })

        return Response({
            'view_mode': 'staff_detail',
            'branch': canonical_branch(staff.branch),
            'branches': branches,
            'branch_cards': branch_cards,
            'staff': summary,
            'charts': {
                'batch_completion': summary['performance_graph']['batch_completion'],
                'quiz_upload': summary['performance_graph']['quiz_upload'],
                'material_upload': summary['performance_graph']['material_upload'],
                'login_usage': summary['performance_graph']['login_usage'],
                'activity_score': summary['activity_score'],
                'content_total': summary['materials_uploaded'] + summary['quizzes_created'],
            },
            'highlights': {
                'new_batches': summary['new_batches_count'],
                'new_students': summary['new_students_count'],
                'new_since': new_since,
            },
            'batches': [{
                'id': batch.id,
                'batch_number': batch.batch_number,
                'course': batch.course_name.course_name if batch.course_name else '',
                'course_type': batch.course_type,
                'timing': batch.batch_timing,
                'start_date': batch.start_date,
                'end_date': batch.end_date,
                'student_count': active_students_for_batch(batch).count(),
                'session_count': CourseSession.objects.filter(batch=batch).count(),
                'is_new': batch.created_at >= new_since,
            } for batch in batches],
            'batch_details': batch_details,
            'students': student_rows,
            'recent_attendance': [{
                'date': row.date,
                'student': f"{row.student.first_name} {row.student.last_name or ''}".strip() if row.student else '',
                'student_id': row.student.student_id if row.student else '',
                'batch': row.batch.batch_number if row.batch else '',
                'status': row.status,
                'remarks': row.remarks or '',
            } for row in attendance_qs[:30]],
            'session_completions': [{
                'date': item.completion_date,
                'session': item.session.title if item.session else '',
                'session_number': item.session.session_number if item.session else '',
                'batch': item.session.batch.batch_number if item.session and item.session.batch else '',
                'completed': item.completed,
                'topics_covered': item.topics_covered or '',
            } for item in session_completions],
            'materials': [{
                'title': item.title,
                'batch': item.batch.batch_number if item.batch else 'Library',
                'uploaded_at': item.uploaded_at,
                'is_library': item.is_library,
            } for item in materials],
            'tests': [{
                'title': item.title,
                'created_at': item.created_at,
                'assigned_count': AssignedTest.objects.filter(test=item).count(),
            } for item in tests],
            'quizzes': [{
                'title': item.title,
                'batch': item.batch.batch_number if item.batch else '',
                'created_at': item.created_at,
                'published': item.is_published,
                'attempts': item.attempts.filter(is_completed=True).count(),
            } for item in quizzes],
            'login_records': [{
                'login_time': item.login_time,
                'logout_time': item.logout_time,
                'last_seen': item.last_seen,
            } for item in login_records],
            'weekly_login_records': [{
                'login_time': item.login_time,
                'logout_time': item.logout_time,
                'last_seen': item.last_seen,
            } for item in weekly_login_records],
        })

    return Response({'error': 'Invalid tracking request'}, status=400)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_employee_tracking_pdf(request):
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)

    staff_id = request.query_params.get('staff_id')
    if not staff_id:
        return Response({'error': 'staff_id is required'}, status=400)

    try:
        staff = Employee.objects.get(id=staff_id)
    except Employee.DoesNotExist:
        return Response({'error': 'Staff not found'}, status=404)

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.graphics.shapes import Circle, Drawing, Rect, String, Wedge
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    def pdf_text(value):
        if value is None or value == '':
            return '-'
        if hasattr(value, 'isoformat'):
            try:
                value = timezone.localtime(value)
            except Exception:
                pass
            return value.strftime('%d %b %Y, %I:%M %p')
        return str(value)

    def display_branch(value):
        labels = {
            '100ft': '100ft',
            'hopes': 'Hopes',
            'kuniyamuthur': 'Kuniyamuthur',
            'kunniyamuthur': 'Kuniyamuthur',
        }
        return labels.get(value, value or '-')

    summary = _tracking_staff_summary(staff)
    is_counselor_report = summary.get('tracking_type') == 'counselor'
    batches = (
        Batches.objects.filter(branch__in=_tracking_branch_values(staff.branch)).select_related('course_name').order_by('batch_number')
        if is_counselor_report
        else Batches.objects.filter(faculty=staff).select_related('course_name').order_by('batch_number')
    )
    attendance_qs = StudentAttendance.objects.filter(staff=staff)
    attendance_total = attendance_qs.count()
    attendance_present = attendance_qs.filter(status__iexact='Present').count()
    attendance_absent = attendance_qs.filter(status__iexact='Absent').count()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('StaffReportTitle', parent=styles['Title'], fontName='Helvetica-Bold', fontSize=18, alignment=TA_CENTER, textColor=colors.HexColor('#0f172a'), spaceAfter=4)
    subtitle_style = ParagraphStyle('StaffReportSubtitle', parent=styles['Normal'], fontSize=9, alignment=TA_CENTER, textColor=colors.HexColor('#64748b'), spaceAfter=8)
    section_style = ParagraphStyle('StaffReportSection', parent=styles['Heading2'], fontName='Helvetica-Bold', fontSize=11, textColor=colors.HexColor('#0f172a'), spaceBefore=10, spaceAfter=6)
    cell_style = ParagraphStyle('StaffReportCell', parent=styles['Normal'], fontSize=7.5, leading=9.5, textColor=colors.HexColor('#0f172a'))
    header_style = ParagraphStyle('StaffReportHeader', parent=cell_style, fontName='Helvetica-Bold', textColor=colors.white)

    def make_table(columns, rows, widths=None):
        data = [[Paragraph(escape(label), header_style) for label, _ in columns]]
        for row in rows:
            data.append([Paragraph(escape(pdf_text(row.get(key))), cell_style) for _, key in columns])
        if len(data) == 1:
            data.append([Paragraph('No records found', cell_style)] + [''] * (len(columns) - 1))
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1572e8')),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#d9e2ec')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        return table

    def progress_bar(value, color_hex):
        pct = max(0, min(100, float(value or 0)))
        width = 58 * mm
        height = 8 * mm
        drawing = Drawing(width, height)
        drawing.add(Rect(0, 2 * mm, width, 4 * mm, fillColor=colors.HexColor('#e2e8f0'), strokeColor=None, rx=2 * mm, ry=2 * mm))
        drawing.add(Rect(0, 2 * mm, width * pct / 100, 4 * mm, fillColor=colors.HexColor(color_hex), strokeColor=None, rx=2 * mm, ry=2 * mm))
        drawing.add(String(width + 4, 2 * mm, f'{pct:g}%', fontName='Helvetica-Bold', fontSize=8, fillColor=colors.HexColor('#0f172a')))
        return drawing

    def donut_chart(value, color_hex, label='', size=30 * mm):
        pct = max(0, min(100, float(value or 0)))
        drawing = Drawing(size, size + 9 * mm)
        center = size / 2
        radius = size * 0.42
        inner_radius = size * 0.27
        drawing.add(Circle(center, center + 6 * mm, radius, fillColor=colors.HexColor('#e2e8f0'), strokeColor=None))
        if pct > 0:
            arc_pct = min(pct, 99.9)
            drawing.add(Wedge(center, center + 6 * mm, radius, 90, 90 - (arc_pct * 3.6), fillColor=colors.HexColor(color_hex), strokeColor=None))
        drawing.add(Circle(center, center + 6 * mm, inner_radius, fillColor=colors.white, strokeColor=None))
        drawing.add(String(center, center + 4.5 * mm, f'{pct:g}%', textAnchor='middle', fontName='Helvetica-Bold', fontSize=10, fillColor=colors.HexColor(color_hex)))
        if label:
            drawing.add(String(center, 1.5 * mm, label, textAnchor='middle', fontName='Helvetica-Bold', fontSize=6.7, fillColor=colors.HexColor('#475569')))
        return drawing

    def metric_icon(color_hex):
        drawing = Drawing(18 * mm, 18 * mm)
        drawing.add(Rect(3 * mm, 3 * mm, 12 * mm, 12 * mm, fillColor=colors.HexColor(color_hex), strokeColor=None, rx=3 * mm, ry=3 * mm))
        drawing.add(Circle(9 * mm, 9 * mm, 2.4 * mm, fillColor=colors.white, strokeColor=None))
        return drawing

    def metric_card(label, value, subtext, color_hex):
        return Table(
            [[
                [
                    Paragraph(escape(str(value)), ParagraphStyle('MetricValue', parent=cell_style, fontName='Helvetica-Bold', fontSize=16, leading=18, textColor=colors.HexColor('#0f172a'))),
                    Paragraph(escape(label), ParagraphStyle('MetricLabel', parent=cell_style, fontName='Helvetica-Bold', fontSize=7.5, textColor=colors.HexColor('#64748b'))),
                    Paragraph(escape(subtext), ParagraphStyle('MetricSub', parent=cell_style, fontSize=6.5, textColor=colors.HexColor('#94a3b8'))),
                ],
                metric_icon(color_hex),
            ]],
            colWidths=[36 * mm, 31 * mm],
            rowHeights=[24 * mm],
            style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
                ('BOX', (0, 0), (-1, -1), 0.45, colors.HexColor('#d9e2ec')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 7),
                ('RIGHTPADDING', (0, 0), (-1, -1), 7),
                ('TOPPADDING', (0, 0), (-1, -1), 6),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ]),
        )

    def make_staff_hero():
        staff_title = f"{staff_name}"
        staff_meta = f"{staff.designation or 'Staff'} | {display_branch(staff.branch)} | Last login {pdf_text(summary.get('last_login'))}"
        badges = f"{summary['student_count']} students handled    {summary['batch_count']} batches    {summary['new_students_count']} new students"
        return Table(
            [[
                [
                    Paragraph(escape(staff_title), ParagraphStyle('HeroName', parent=cell_style, fontName='Helvetica-Bold', fontSize=17, leading=19, textColor=colors.white)),
                    Paragraph(escape(staff_meta), ParagraphStyle('HeroMeta', parent=cell_style, fontName='Helvetica-Bold', fontSize=7.5, textColor=colors.HexColor('#dbeafe'))),
                    Paragraph(escape(badges), ParagraphStyle('HeroBadges', parent=cell_style, fontName='Helvetica-Bold', fontSize=7, textColor=colors.white)),
                ],
                donut_chart(summary['performance_graph']['login_usage'], '#f59e0b', 'Login usage', 36 * mm),
                progress_bar(summary['performance_graph']['login_usage'], '#f59e0b'),
            ]],
            colWidths=[150 * mm, 42 * mm, 76 * mm],
            rowHeights=[33 * mm],
            style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#123047')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('BOX', (0, 0), (-1, -1), 0.45, colors.HexColor('#123047')),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 6),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ]),
        )

    def make_performance_table(rows):
        data = [[
            Paragraph('Metric', header_style),
            Paragraph('Count', header_style),
            Paragraph('Graph Percentage', header_style),
        ]]
        for row in rows:
            data.append([
                Paragraph(escape(pdf_text(row['metric'])), cell_style),
                Paragraph(escape(pdf_text(row['count'])), cell_style),
                progress_bar(row['percentage'], row['color']),
            ])
        table = Table(data, colWidths=[52 * mm, 44 * mm, 82 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1572e8')),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#d9e2ec')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        return table

    def make_batch_header(batch_row):
        return Table(
            [[
                [
                    Paragraph(escape(batch_row['batch']), ParagraphStyle('BatchTitle', parent=cell_style, fontName='Helvetica-Bold', fontSize=9.5, textColor=colors.HexColor('#0f172a'))),
                    Paragraph(escape(batch_row['meta']), ParagraphStyle('BatchMeta', parent=cell_style, fontSize=7, textColor=colors.HexColor('#64748b'))),
                ],
                Paragraph(escape(f"{batch_row['students']} students    {batch_row['new_students']} new    {batch_row['uploads']} uploads    {batch_row['sessions']} sessions done"), ParagraphStyle('BatchBadges', parent=cell_style, fontName='Helvetica-Bold', fontSize=7, alignment=TA_CENTER, textColor=colors.HexColor('#0f766e'))),
                donut_chart(batch_row['session_percentage'], '#059669', 'Sessions', 30 * mm),
            ]],
            colWidths=[100 * mm, 118 * mm, 42 * mm],
            style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#ecfdf5')),
                ('BOX', (0, 0), (-1, -1), 0.45, colors.HexColor('#bbf7d0')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ]),
        )

    generated_at = timezone.localtime(timezone.now()).strftime('%d %b %Y, %I:%M %p')
    staff_name = f"{staff.first_name or ''} {staff.last_name or ''}".strip() or staff.username or 'Staff'
    logo_path = Path(settings.BASE_DIR) / 'connect' / 'assets' / 'IIE.png'
    header_left = Image(str(logo_path), width=28 * mm, height=18 * mm) if logo_path.exists() else Paragraph('<b>IIE</b>', cell_style)
    header = Table(
        [[
            header_left,
            [
                Paragraph('Staff Activity Report', title_style),
                Paragraph(escape(f"{staff_name} | {staff.designation or 'Staff'} | {display_branch(staff.branch)} | Generated: {generated_at}"), subtitle_style),
            ],
            '',
        ]],
        colWidths=[35 * mm, None, 35 * mm],
    )
    header.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))

    batch_rows = []
    for batch in batches:
        completion = _tracking_batch_completion(batch, staff)
        batch_students = active_students_for_batch(batch)
        total_sessions = completion['total_sessions']
        direct_material_ids = StudyMaterial.objects.filter(uploaded_by=staff, batch=batch).values_list('id', flat=True)
        assigned_material_ids = StudyMaterialAssignment.objects.filter(
            Q(assigned_by=staff) | Q(material__uploaded_by=staff),
            batch=batch,
        ).values_list('material_id', flat=True)
        material_count = StudyMaterial.objects.filter(id__in=set(list(direct_material_ids) + list(assigned_material_ids))).count()
        batch_attendance_total = StudentAttendance.objects.filter(staff=staff, batch=batch).count()
        batch_attendance_present = StudentAttendance.objects.filter(staff=staff, batch=batch, status__iexact='Present').count()
        quiz_count = Quiz.objects.filter(
            Q(assigned_batches=batch) | Q(batch=batch),
            created_by=staff,
            quiz_scope='staff_batch',
        ).distinct().count()
        student_rows = []
        for student in batch_students.order_by('first_name', 'last_name'):
            student_att_qs = StudentAttendance.objects.filter(staff=staff, batch=batch, student=student)
            student_att_total = student_att_qs.count()
            student_att_present = student_att_qs.filter(status__iexact='Present').count()
            student_sessions_done = Student_Session_Progress.objects.filter(
                student=student,
                session__batch=batch,
            ).filter(
                Q(completed=True) | Q(student_status='completed')
            ).values('session_id').distinct().count()
            student_rows.append({
                'student': f"{student.first_name} {student.last_name or ''}".strip(),
                'student_id': student.student_id,
                'attendance': f"{student_att_present}/{student_att_total} ({round((student_att_present / student_att_total * 100) if student_att_total else 0, 1)}%)",
                'sessions': f"{student_sessions_done}/{total_sessions} ({round((student_sessions_done / total_sessions * 100) if total_sessions else 0, 1)}%)",
                'created': student.created_at.strftime('%d/%m/%Y') if student.created_at else '-',
            })
        batch_rows.append({
            'batch': batch.batch_number,
            'course': batch.course_name.course_name if batch.course_name else '-',
            'meta': f"{batch.course_name.course_name if batch.course_name else '-'} | {batch.course_type or '-'} | {batch.batch_timing or '-'}",
            'students': batch_students.count(),
            'new_students': batch_students.filter(created_at__gte=timezone.now() - timedelta(days=7)).count(),
            'sessions': f"{completion['completed_sessions']}/{completion['total_sessions']}",
            'session_percentage': completion['percentage'],
            'attendance': f"{batch_attendance_present}/{batch_attendance_total}",
            'attendance_percentage': round((batch_attendance_present / batch_attendance_total * 100) if batch_attendance_total else 0, 1),
            'materials': material_count,
            'quizzes': quiz_count,
            'uploads': material_count + quiz_count,
            'student_rows': student_rows,
        })

    weekly_login_records = UserActivity.objects.filter(
        employee=staff,
        user_type='employee',
        login_time__gte=timezone.now() - timedelta(days=7),
    ).order_by('-login_time')

    def format_duration(start, end):
        if not start:
            return '-'
        session_end = end or timezone.now()
        delta = session_end - start
        total_minutes = max(0, int(delta.total_seconds() // 60))
        hours, minutes = divmod(total_minutes, 60)
        if hours:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"

    login_history_rows = [{
        'login_time': item.login_time,
        'logout_time': item.logout_time or 'Still active',
        'last_seen': item.last_seen,
        'duration': format_duration(item.login_time, item.logout_time or item.last_seen),
    } for item in weekly_login_records]

    if is_counselor_report:
        performance_rows = [
            {'metric': 'Students Added', 'count': summary['month_students_added'], 'percentage': summary['performance_graph']['students_added'], 'color': '#0891b2'},
            {'metric': 'Batches Added', 'count': summary['month_batches_added'], 'percentage': summary['performance_graph']['batches_added'], 'color': '#7c3aed'},
            {'metric': 'Students Assigned', 'count': summary['month_students_assigned'], 'percentage': summary['performance_graph']['students_assigned'], 'color': '#059669'},
            {'metric': 'Fee Managed', 'count': summary['month_fee_managed'], 'percentage': summary['performance_graph']['fee_management'], 'color': '#dc2626'},
            {'metric': 'Login Usage', 'count': f"{summary['login_usage_count']}/{summary['login_usage_target']} logins", 'percentage': summary['performance_graph']['login_usage'], 'color': '#ca8a04'},
        ]
    else:
        performance_rows = [
            {'metric': 'Batch Completion', 'count': f"{summary['completed_batch_count']}/{summary['batch_count']} batches", 'percentage': summary['performance_graph']['batch_completion'], 'color': '#059669'},
            {'metric': 'Quiz Upload', 'count': summary['quizzes_created'], 'percentage': summary['performance_graph']['quiz_upload'], 'color': '#7c3aed'},
            {'metric': 'Material Upload', 'count': summary['materials_uploaded'], 'percentage': summary['performance_graph']['material_upload'], 'color': '#0891b2'},
            {'metric': 'Login Usage', 'count': f"{summary['login_usage_count']}/{summary['login_usage_target']} logins", 'percentage': summary['performance_graph']['login_usage'], 'color': '#ca8a04'},
        ]

    story = [
        header,
        Spacer(1, 4),
        make_staff_hero(),
        Spacer(1, 6),
        Table(
            [[
                metric_card('Students', summary['student_count'], 'students handled', '#2563eb'),
                metric_card('Batches', summary['batch_count'], 'active batches', '#059669'),
                metric_card('Materials', summary['materials_uploaded'], 'uploads count', '#0891b2'),
                metric_card('Quizzes', summary['quizzes_created'], 'upload count', '#7c3aed'),
            ]],
            colWidths=[67 * mm, 67 * mm, 67 * mm, 67 * mm],
            style=TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 2),
                ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ]),
        ),
        Paragraph('Performance Graph', section_style),
        Table(
            [[
                make_performance_table(performance_rows),
                donut_chart(summary['activity_score'], '#0f766e', 'Overall Performance', 42 * mm),
            ]],
            colWidths=[190 * mm, 70 * mm],
            style=TableStyle([
                ('BOX', (0, 0), (-1, -1), 0.45, colors.HexColor('#d9e2ec')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ]),
        ),
        Spacer(1, 5),
        Paragraph('Batch-wise Session and Student Attendance Progress', section_style),
    ]

    for batch_row in batch_rows:
        story.extend([
            make_batch_header(batch_row),
            Table(
                [[
                    metric_card('Materials Uploaded', batch_row['materials'], 'batch upload count', '#0891b2'),
                    metric_card('Quizzes Uploaded', batch_row['quizzes'], 'batch upload count', '#7c3aed'),
                ]],
                colWidths=[130 * mm, 130 * mm],
                style=TableStyle([
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 2),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ]),
            ),
            make_performance_table([
                {'metric': 'Batch session progress', 'count': batch_row['sessions'], 'percentage': batch_row['session_percentage'], 'color': '#059669'},
                {'metric': 'Batch attendance progress', 'count': batch_row['attendance'], 'percentage': batch_row['attendance_percentage'], 'color': '#2563eb'},
            ]),
            make_table(
                [('Student', 'student'), ('Student ID', 'student_id'), ('Attendance Progress', 'attendance'), ('Session Progress', 'sessions'), ('Created', 'created')],
                batch_row['student_rows'],
                widths=[62 * mm, 40 * mm, 55 * mm, 55 * mm, 35 * mm],
            ),
            Spacer(1, 6),
        ])

    story.extend([
        Paragraph('Login History (Last 7 Days)', section_style),
        make_table(
            [('Login Time', 'login_time'), ('Logout Time', 'logout_time'), ('Last Seen', 'last_seen'), ('Session Duration', 'duration')],
            login_history_rows,
            widths=[70 * mm, 70 * mm, 70 * mm, 45 * mm],
        ),
    ])

    doc.build(story)
    buffer.seek(0)
    filename = f"staff_activity_{staff_name.replace(' ', '_') or staff.id}.pdf"
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response

# -- ADMIN: STUDY MATERIALS OVERVIEW ------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_materials_overview(request):
    branch = request.query_params.get('branch')
    staff_id = request.query_params.get('staff_id')  # ADD THIS
    branches = list(Employee.objects.values_list('branch', flat=True).distinct())

    if branch and staff_id:
        # -- LEVEL 3: Materials for a specific staff member --
        try:
            staff = Employee.objects.get(id=staff_id, branch=branch)
        except Employee.DoesNotExist:
            return Response({'branches': branches, 'materials': [], 'staff': None})

        materials = StudyMaterial.objects.filter(
            uploaded_by=staff
        ).select_related('batch', 'uploaded_by').prefetch_related('assignments__batch').order_by('-uploaded_at')

        materials_data = []
        for m in materials:
            materials_data.append(StudyMaterialSerializer(m, context={'request': request}).data)

        return Response({
            'branches': branches,
            'selected_branch': branch,
            'staff': {
                'id': staff.id,
                'first_name': staff.first_name,
                'last_name': staff.last_name or '',
                'designation': staff.designation,
                'email': staff.email,
            },
            'materials': materials_data,
        })

    if branch:
        # -- LEVEL 2: Staff list for a branch --
        staff_members = Employee.objects.filter(
            branch=branch,
            designation__in=['mentor', 'trainer']
        ).order_by('first_name')

        staff_data = []
        for staff in staff_members:
            material_count = StudyMaterial.objects.filter(uploaded_by=staff).count()
            staff_data.append({
                'id': staff.id,
                'first_name': staff.first_name,
                'last_name': staff.last_name or '',
                'designation': staff.designation,
                'email': staff.email,
                'branch': staff.branch,
                'material_count': material_count,
            })

        return Response({
            'branches': branches,
            'selected_branch': branch,
            'staff_members': staff_data,
            'materials': [],
        })

    # -- LEVEL 1: Branch list --
    return Response({
        'branches': branches,
        'selected_branch': None,
        'staff_members': [],
        'materials': [],
    })

# -- ADMIN: SUPPORT REQUESTS OVERVIEW -----------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_support_overview(request):
    support_type = request.query_params.get('type', 'staff')
    status_filter = request.query_params.get('status')

    if support_type == 'staff':
        qs = SupportRequest.objects.select_related('staff').order_by('-created_at')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response({'requests': SupportRequestSerializer(qs, many=True).data, 'type': 'staff'})
    elif support_type == 'student':
        qs = StudentSupportRequest.objects.select_related('student').order_by('-created_at')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response({'requests': StudentSupportRequestSerializer(qs, many=True).data, 'type': 'student'})
    elif support_type == 'counselor':
        qs = CounselorSupportRequest.objects.select_related('counselor').order_by('-created_at')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response({'requests': CounselorSupportRequestSerializer(qs, many=True).data, 'type': 'counselor'})

    return Response({'requests': [], 'type': support_type})


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def update_support_status(request, pk):
    support_type = request.data.get('type', 'staff')
    new_status = request.data.get('status')
    try:
        if support_type == 'staff':
            obj = SupportRequest.objects.get(id=pk)
            obj.status = new_status
            obj.save()
            return Response({'success': True, 'status': obj.status})
        elif support_type == 'student':
            obj = StudentSupportRequest.objects.get(id=pk)
            previous_status = obj.status
            obj.status = new_status
            obj.save()
            if previous_status != 'resolved' and obj.status == 'resolved':
                queue_student_push(
                    [obj.student_id], 'Support request resolved',
                    'Your support request has been resolved. Open Support to review it.', '/support',
                )
            return Response({'success': True, 'status': obj.status})
        elif support_type == 'counselor':
            obj = CounselorSupportRequest.objects.get(id=pk)
            obj.status = new_status
            obj.save()
            return Response({'success': True, 'status': obj.status})
    except Exception as e:
        return Response({'error': str(e)}, status=404)


# -- ADMIN: SEPARATE SUPPORT ENDPOINTS ----------------------------------------

class AdminStaffSupportListView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        requests = SupportRequest.objects.select_related('staff').order_by('-created_at')
        data = []
        for req in requests:
            try:
                emp = Employee.objects.get(user=req.staff)
                if emp.designation.lower() != 'counselor':
                    data.append({
                        'id': req.id,
                        'staff_name': f"{emp.first_name} {emp.last_name or ''}",
                        'message': req.message,
                        'status': req.status,
                        'created_at': req.created_at,
                    })
            except Employee.DoesNotExist:
                data.append({
                    'id': req.id,
                    'staff_name': req.staff.username,
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
        return Response({'results': data})
    
    def patch(self, request, id):
        try:
            req = SupportRequest.objects.get(id=id)
            req.status = request.data.get('status', req.status)
            req.save()
            return Response({'success': True, 'status': req.status})
        except SupportRequest.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)


class AdminStaffSupportHistoryView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        requests = SupportRequest.objects.filter(status='resolved').select_related('staff').order_by('-created_at')
        data = []
        for req in requests:
            try:
                emp = Employee.objects.get(user=req.staff)
                if emp.designation.lower() != 'counselor':
                    data.append({
                        'id': req.id,
                        'staff_name': f"{emp.first_name} {emp.last_name or ''}",
                        'message': req.message,
                        'status': req.status,
                        'created_at': req.created_at,
                    })
            except Employee.DoesNotExist:
                pass
        return Response({'results': data})


class AdminCounselorSupportListView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        requests = CounselorSupportRequest.objects.select_related('counselor').order_by('-created_at')
        data = []
        for req in requests:
            try:
                emp = Employee.objects.get(user=req.counselor)
                data.append({
                    'id': req.id,
                    'counselor_name': f"{emp.first_name} {emp.last_name or ''}",
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
            except Employee.DoesNotExist:
                data.append({
                    'id': req.id,
                    'counselor_name': req.counselor.username,
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
        return Response({'results': data})
    
    def patch(self, request, id):
        try:
            req = CounselorSupportRequest.objects.get(id=id)
            req.status = request.data.get('status', req.status)
            req.save()
            return Response({'success': True, 'status': req.status})
        except CounselorSupportRequest.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)


class AdminCounselorSupportHistoryView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        requests = CounselorSupportRequest.objects.filter(status='resolved').select_related('counselor').order_by('-created_at')
        data = []
        for req in requests:
            try:
                emp = Employee.objects.get(user=req.counselor)
                data.append({
                    'id': req.id,
                    'counselor_name': f"{emp.first_name} {emp.last_name or ''}",
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
            except Employee.DoesNotExist:
                pass
        return Response({'results': data})


class AdminStudentSupportListView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        requests = StudentSupportRequest.objects.select_related('student').order_by('-created_at')
        data = []
        for req in requests:
            try:
                student = Students.objects.get(user=req.student)
                data.append({
                    'id': req.id,
                    'student_name': f"{student.first_name} {student.last_name or ''}",
                    'student_id': student.student_id,
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
            except Students.DoesNotExist:
                data.append({
                    'id': req.id,
                    'student_name': req.student.username,
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
        return Response({'results': data})
    
    def patch(self, request, id):
        try:
            req = StudentSupportRequest.objects.get(id=id)
            previous_status = req.status
            req.status = request.data.get('status', req.status)
            req.save()
            if previous_status != 'resolved' and req.status == 'resolved':
                queue_student_push(
                    [req.student_id], 'Support request resolved',
                    'Your support request has been resolved. Open Support to review it.', '/support',
                )
            return Response({'success': True, 'status': req.status})
        except StudentSupportRequest.DoesNotExist:
            return Response({'error': 'Not found'}, status=404)


class AdminStudentSupportHistoryView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        requests = StudentSupportRequest.objects.filter(status='resolved').select_related('student').order_by('-created_at')
        data = []
        for req in requests:
            try:
                student = Students.objects.get(user=req.student)
                data.append({
                    'id': req.id,
                    'student_name': f"{student.first_name} {student.last_name or ''}",
                    'student_id': student.student_id,
                    'message': req.message,
                    'status': req.status,
                    'created_at': req.created_at,
                })
            except Students.DoesNotExist:
                pass
        return Response({'results': data})


# -- ADMIN LEAVE MANAGEMENT ----------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_staff_leave(request):
    status_filter = request.query_params.get('status', '')
    history = request.query_params.get('history', 'false') == 'true'
    qs = StaffLeaveRequest.objects.select_related('staff').exclude(
        staff__designation__iexact='counselor'
    ).order_by('-applied_at')
    if status_filter:
        qs = qs.filter(status=status_filter)
    elif not history:
        qs = qs.filter(status='Pending')
    if history:
        qs = StaffLeaveRequest.objects.select_related('staff').exclude(
            staff__designation__iexact='counselor'
        ).exclude(status='Pending').order_by('-applied_at')
    data = []
    for l in qs:
        data.append({
            'id': l.id,
            'staff_name': f"{l.staff.first_name} {l.staff.last_name or ''}",
            'staff_designation': l.staff.designation,
            'staff_branch': l.staff.branch,
            'leave_type': l.leave_type,
            'start_date': str(l.start_date),
            'end_date': str(l.end_date),
            'no_of_days': l.no_of_days,
            'contact_info': l.contact_info or '',
            'reason': l.reason,
            'status': l.status,
            'applied_at': l.applied_at.strftime('%d %b %Y, %H:%M') if l.applied_at else '',
        })
    return Response(data)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def admin_process_staff_leave(request, pk):
    try:
        leave = StaffLeaveRequest.objects.get(id=pk)
        action = request.data.get('action')
        leave.status = 'Approved' if action == 'Accept' else 'Rejected'
        leave.save()
        return Response({'success': True, 'status': leave.status})
    except StaffLeaveRequest.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_counselor_leave(request):
    history = request.query_params.get('history', 'false') == 'true'
    qs = CounselorLeaveRequest.objects.select_related('counselor').order_by('-applied_at')
    if history:
        qs = qs.exclude(status='Pending')
    else:
        qs = qs.filter(status='Pending')
    data = []
    for l in qs:
        data.append({
            'id': l.id,
            'staff_name': f"{l.counselor.first_name} {l.counselor.last_name or ''}",
            'staff_designation': l.counselor.designation,
            'staff_branch': l.counselor.branch,
            'leave_type': l.leave_type,
            'start_date': str(l.start_date),
            'end_date': str(l.end_date),
            'no_of_days': l.no_of_days,
            'contact_info': l.contact_info or '',
            'reason': l.reason,
            'status': l.status,
            'applied_at': l.applied_at.strftime('%d %b %Y, %H:%M') if l.applied_at else '',
        })
    return Response(data)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def admin_process_counselor_leave(request, pk):
    try:
        leave = CounselorLeaveRequest.objects.get(id=pk)
        action = request.data.get('action')
        leave.status = 'Approved' if action == 'Accept' else 'Rejected'
        leave.save()
        return Response({'success': True, 'status': leave.status})
    except CounselorLeaveRequest.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


# -- PDF EXTRACTION -----------------------------------------------------------

def extract_pdf_text(logsheet_path):
    """
    Extract text from PDF using available libraries.
    Tries pdfplumber first, falls back to PyPDF2.
    """
    full_text = ""
    
    # Try pdfplumber first (better for tables)
    try:
        import pdfplumber
        with pdfplumber.open(logsheet_path) as pdf:
            for page in pdf.pages:
                # Try to extract tables first
                tables = page.extract_tables()
                if tables:
                    for table in tables:
                        for row in table:
                            full_text += " | ".join([str(cell or '') for cell in row]) + "\n"
                
                # Also extract regular text
                page_text = page.extract_text()
                if page_text:
                    full_text += page_text + "\n"
        
        if full_text.strip():
            return full_text
    except ImportError:
        pass  # pdfplumber not installed, will use PyPDF2
    except Exception as e:
        print(f"[EXTRACT] pdfplumber extraction failed: {e}, trying PyPDF2...")
    
    # Fallback to PyPDF2
    try:
        pdf_reader = PyPDF2.PdfReader(logsheet_path)
        for page in pdf_reader.pages:
            page_text = page.extract_text() or ''
            full_text += page_text + "\n"
    except Exception as e:
        print(f"[EXTRACT] PyPDF2 extraction failed: {e}")
        return ""
    
    return full_text


def is_valid_pdf_file(logsheet_path):
    try:
        with open(logsheet_path, 'rb') as pdf_file:
            return pdf_file.read(5) == b'%PDF-'
    except OSError:
        return False


def _existing_logsheet_path(file_field):
    """Resolve both current and pre-media-root logsheet uploads.

    Older local deployments stored `course_logsheets/` and
    `batch_logsheets/` directly beside `manage.py`.  Django now stores new
    uploads inside MEDIA_ROOT.  A database FileField keeps only the relative
    name, so support both locations rather than treating legacy uploads as
    missing.
    """
    if not file_field or not getattr(file_field, 'name', None):
        return None

    name = str(file_field.name).replace('\\', '/').lstrip('/')
    filename = Path(name).name
    candidates = []
    try:
        candidates.append(Path(file_field.path))
    except (AttributeError, NotImplementedError, ValueError):
        pass

    media_root = Path(getattr(settings, 'MEDIA_ROOT', ''))
    base_dir = Path(settings.BASE_DIR)
    for root in (media_root, base_dir / 'media', base_dir, base_dir.parent / 'media', base_dir.parent):
        if root:
            candidates.append(root / name)

    # Some earlier records lost their directory prefix during a migration.
    # Restrict the filename search to the two dedicated logsheet folders.
    for root in (media_root, base_dir / 'media', base_dir, base_dir.parent / 'media', base_dir.parent):
        if root:
            candidates.extend((root / folder / filename) for folder in ('course_logsheets', 'batch_logsheets'))

    seen = set()
    for candidate in candidates:
        try:
            candidate = candidate.resolve()
        except OSError:
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.is_file():
            return str(candidate)
    return None


def _clean_session_text(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip(' |:-\t\r\n')


def _safe_session_payload(session_number, content):
    cleaned_content = _clean_session_text(content) or 'Course Content'
    title_prefix = f"Session {session_number}: "
    title_max_length = CourseSession._meta.get_field('title').max_length or 255
    available_title_length = max(title_max_length - len(title_prefix), 20)

    title_candidate = cleaned_content
    if len(title_candidate) > available_title_length:
        title_candidate = title_candidate[:available_title_length - 3].rstrip() + '...'

    return {
        'session_number': session_number,
        'title': f"{title_prefix}{title_candidate}",
        'topics': cleaned_content[:1000],
    }


def _assign_pdf_session_number(original_number, used_numbers, last_number):
    """
    Keep the PDF number when it is usable, otherwise preserve the extra PDF row
    with the next available number. This avoids silently dropping duplicate or
    repeated session labels from logsheets.
    """
    if original_number not in used_numbers and original_number > 0:
        return original_number

    next_number = max(last_number, max(used_numbers) if used_numbers else 0) + 1
    while next_number in used_numbers:
        next_number += 1
    return next_number


def _parse_session_markers_anywhere(full_text, batch_id=None, debug=False):
    marker_pattern = re.compile(
        r'\b(?:Session|Module|Day|Chapter|Unit|Lesson)\s*[-:\s]*([0-9]{1,3})\s*[:.)-]?\s*',
        re.IGNORECASE
    )
    matches = list(marker_pattern.finditer(full_text))
    if not matches:
        return []

    sessions = []
    used_numbers = set()
    last_number = 0

    for index, match in enumerate(matches):
        original_number = int(match.group(1))
        content_start = match.end()
        content_end = matches[index + 1].start() if index + 1 < len(matches) else len(full_text)
        content = full_text[content_start:content_end]

        content = re.sub(r'\bPage\s+\d+\b', ' ', content, flags=re.IGNORECASE)
        content = _clean_session_text(content)
        if not content or content.lower() in {'session', 'module', 'day', 'chapter', 'unit', 'lesson'}:
            continue

        session_number = _assign_pdf_session_number(original_number, used_numbers, last_number)
        used_numbers.add(session_number)
        last_number = max(last_number, session_number)
        sessions.append(_safe_session_payload(session_number, content))

    if debug:
        print(
            f"[EXTRACT] Batch {batch_id}: Detected {len(matches)} session markers, "
            f"kept {len(sessions)} sessions"
        )

    return sessions


def _parse_numbered_rows(lines, batch_id=None, debug=False):
    sessions = []
    used_numbers = set()
    last_number = 0
    numbered_patterns = [
        re.compile(r'^\s*(\d{1,3})\s*\|\s*(.+)$'),
        re.compile(r'^\s*(\d{1,3})\s*[-.:)]\s+(.+)$'),
        re.compile(r'^\s*(\d{1,3})\s{2,}(.+)$'),
    ]

    for line in lines:
        for pattern in numbered_patterns:
            match = pattern.match(line)
            if not match:
                continue
            original_number = int(match.group(1))
            content = _clean_session_text(match.group(2))
            if len(content) < 3 or content.lower().startswith(('page', 'table', 'figure', 's.no')):
                break
            session_number = _assign_pdf_session_number(original_number, used_numbers, last_number)
            used_numbers.add(session_number)
            last_number = max(last_number, session_number)
            sessions.append(_safe_session_payload(session_number, content))
            break

    if debug:
        print(f"[EXTRACT] Batch {batch_id}: Numbered-row fallback kept {len(sessions)} sessions")

    return sessions


def _normalize_session_match_text(value):
    value = re.sub(r'^session\s+\d+\s*:\s*', '', str(value or ''), flags=re.IGNORECASE)
    value = re.sub(r'[^a-z0-9]+', ' ', value.lower())
    return re.sub(r'\s+', ' ', value).strip()


def _session_title_similarity(left, right):
    from difflib import SequenceMatcher

    left_norm = _normalize_session_match_text(left)
    right_norm = _normalize_session_match_text(right)
    if not left_norm or not right_norm:
        return 0

    if left_norm in right_norm or right_norm in left_norm:
        return 1

    return SequenceMatcher(None, left_norm[:220], right_norm[:220]).ratio()


def parse_sessions_from_text(full_text, batch_id=None, debug=False):
    """
    Parse session information from extracted PDF text.
    Supports multiple formats: Session 1, Session-1, Module 1, Day 1, 1. Topic, tables, etc.
    
    Args:
        full_text: Raw text extracted from PDF
        batch_id: Batch ID for debug logging
        debug: Enable debug logging
        
    Returns:
        List of dicts with session_number, title, topics
    """
    if not full_text.strip():
        return []
    
    # Log first 2000 characters for debugging
    if debug:
        preview = full_text[:2000].replace('\n', '\\n')
        print(f"[EXTRACT] Batch {batch_id}: First 2000 chars:\n{preview}\n")
    
    normalized_text = re.sub(r'\r\n?', '\n', full_text)
    sessions = _parse_session_markers_anywhere(normalized_text, batch_id=batch_id, debug=debug)
    if sessions:
        return sorted(sessions, key=lambda item: item['session_number'])

    if debug:
        print(f"[EXTRACT] Batch {batch_id}: No explicit session markers found, using numbered-row fallback")

    lines = [line.strip() for line in normalized_text.splitlines() if line.strip()]
    return sorted(_parse_numbered_rows(lines, batch_id=batch_id, debug=debug), key=lambda item: item['session_number'])


def extract_sessions_from_logsheet(batch, debug=False, prefer_course_logsheet=False):
    """
    Extract sessions from batch logsheet.
    If batch logsheet file is missing, fallback to course logsheet.
    """
    try:
        candidates = []

        def add_batch_logsheet_candidate():
            if batch.course_logsheet:
                batch_path = _existing_logsheet_path(batch.course_logsheet)

                if debug:
                    print(f"[EXTRACT] Batch {batch.id}: Checking batch.course_logsheet")
                    print(f"[EXTRACT] Batch {batch.id}: Batch field={batch.course_logsheet.name}")
                    print(f"[EXTRACT] Batch {batch.id}: Batch path={batch_path}")
                    print(f"[EXTRACT] Batch {batch.id}: Batch file exists={os.path.exists(batch_path) if batch_path else False}")

                if batch_path:
                    candidates.append((batch.course_logsheet, batch_path, "batch.course_logsheet"))

        def add_course_logsheet_candidate():
            if not (batch.course_name and batch.course_name.course_logsheet):
                return
            course_path = _existing_logsheet_path(batch.course_name.course_logsheet)

            if debug:
                print(f"[EXTRACT] Batch {batch.id}: Checking course.course_logsheet fallback")
                print(f"[EXTRACT] Batch {batch.id}: Course field={batch.course_name.course_logsheet.name}")
                print(f"[EXTRACT] Batch {batch.id}: Course path={course_path}")
                print(f"[EXTRACT] Batch {batch.id}: Course file exists={os.path.exists(course_path) if course_path else False}")

            if course_path:
                candidates.append((batch.course_name.course_logsheet, course_path, "course.course_logsheet"))

        if prefer_course_logsheet:
            add_course_logsheet_candidate()
            add_batch_logsheet_candidate()
        else:
            add_batch_logsheet_candidate()
            add_course_logsheet_candidate()

        if not candidates:
            if debug:
                print(f"[EXTRACT] Batch {batch.id}: No valid existing logsheet file found")
            batch._logsheet_extract_error = 'No uploaded logsheet file was found on disk. Please upload the PDF logsheet again.'
            return []

        last_error = ''
        for pdf_field, logsheet_path, source in candidates:

            if debug:
                print(f"[EXTRACT] Batch {batch.id}: Selected Source={source}")
                print(f"[EXTRACT] Batch {batch.id}: Selected Field name={pdf_field.name}")
                print(f"[EXTRACT] Batch {batch.id}: Selected Path={logsheet_path}")

            if not logsheet_path or not is_valid_pdf_file(logsheet_path):
                last_error = f'{pdf_field.name} is not a valid PDF file. Please re-upload the original PDF logsheet.'
                if debug:
                    print(f"[EXTRACT] Batch {batch.id}: {last_error}")
                continue

            full_text = extract_pdf_text(logsheet_path)

            if not full_text.strip():
                last_error = f'Could not read text from {pdf_field.name}. The PDF may be scanned, image-only, or corrupted.'
                if debug:
                    print(f"[EXTRACT] Batch {batch.id}: No text extracted from PDF")
                continue

            if debug:
                print(f"[EXTRACT] Batch {batch.id}: Extracted {len(full_text)} chars from PDF")
                print(f"[EXTRACT] Batch {batch.id}: First 1000 chars:\n{full_text[:1000]}")

            sessions_data = parse_sessions_from_text(full_text, batch_id=batch.id, debug=debug)
            if sessions_data:
                return sessions_data

            last_error = f'No session rows could be detected in {pdf_field.name}. Please check the logsheet format.'

        batch._logsheet_extract_error = last_error or 'Could not extract sessions from the uploaded logsheet.'
        return []

    except Exception as e:
        print(f"[EXTRACT] ERROR Batch {batch.id}: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()
        return []


def sync_missing_sessions_from_logsheet(batch, debug=False, prefer_course_logsheet=True):
    """
    Non-destructively align DB sessions with the PDF logsheet.
    Existing progress rows are preserved by updating CourseSession rows in-place.
    """
    sessions_data = extract_sessions_from_logsheet(
        batch,
        debug=debug,
        prefer_course_logsheet=prefer_course_logsheet
    )
    if not sessions_data:
        source_batch = (
            Batches.objects.filter(course_name=batch.course_name)
            .exclude(pk=batch.pk)
            .annotate(session_count=Count('coursesession'))
            .filter(session_count__gt=0)
            .order_by('-start_date', '-id')
            .first()
        )
        if not source_batch:
            return 0

        template_sessions = list(
            CourseSession.objects.filter(batch=source_batch).order_by('session_number')
        )
        new_sessions = []
        for template in template_sessions:
            session, created = CourseSession.objects.get_or_create(
                batch=batch,
                session_number=template.session_number,
                defaults={
                    'title': template.title,
                    'topics': template.topics,
                    'staff_completed': False,
                    'session_enabled': template.session_enabled,
                },
            )
            if created:
                new_sessions.append(session)
        if new_sessions:
            _ensure_student_session_rows(batch, new_sessions)
        if debug:
            print(
                f"[SESSION_SYNC] Batch {batch.id}: reused {len(new_sessions)} sessions "
                f"from batch {source_batch.id} because the course logsheet was unavailable"
            )
        return len(new_sessions)

    title_max_length = CourseSession._meta.get_field('title').max_length or 255
    for item in sessions_data:
        title = item.get('title', '')
        if len(title) > title_max_length:
            title = title[:title_max_length - 3].rstrip() + '...'
        item['title'] = title

    existing_sessions = list(CourseSession.objects.filter(batch=batch).order_by('session_number'))
    if not existing_sessions:
        new_sessions = [
            CourseSession.objects.create(
                batch=batch,
                session_number=item.get('session_number'),
                title=item.get('title', ''),
                topics=item.get('topics', ''),
                staff_completed=False,
                session_enabled=True
            )
            for item in sessions_data
        ]
        _ensure_student_session_rows(batch, new_sessions)
        return len(new_sessions)

    existing_by_number = {session.session_number: session for session in existing_sessions}
    new_sessions = []
    for item in sessions_data:
        session_number = item.get('session_number')
        existing_session = existing_by_number.get(session_number)
        if existing_session:
            if existing_session.staff_completed:
                continue
            update_fields = []
            for field in ('title', 'topics'):
                value = item.get(field, '')
                if getattr(existing_session, field) != value:
                    setattr(existing_session, field, value)
                    update_fields.append(field)
            if update_fields:
                existing_session.save(update_fields=update_fields)
            continue
        session = CourseSession.objects.create(
            batch=batch,
            session_number=session_number,
            title=item.get('title', ''),
            topics=item.get('topics', ''),
            staff_completed=False,
            session_enabled=True,
        )
        existing_by_number[session_number] = session
        new_sessions.append(session)

    if new_sessions:
        _ensure_student_session_rows(batch, new_sessions)
    return len(new_sessions)


def _complete_batch_session(source_session, employee, actor_user):
    """Complete only the selected batch-owned session, never course peers."""
    completed_at = timezone.now()
    targets = list(CourseSession.objects.select_for_update().filter(
        pk=source_session.pk,
    ).select_related('batch'))

    # A course session sheet is created when the batch/logsheet is created.
    # Do not parse PDFs here: a missing legacy session is an extraction issue,
    # not something a trainer should wait for while ticking a checkbox.
    if source_session not in targets:
        targets.append(source_session)

    newly_completed = [target for target in targets if not target.staff_completed]
    target_ids = [target.id for target in newly_completed]
    CourseSession.objects.filter(id__in=target_ids).update(
        staff_completed=True,
        completed_date=completed_at,
        completed_by=employee,
    )
    for target in newly_completed:
        target.staff_completed = True
        target.completed_date = completed_at
        target.completed_by = employee

    daily_existing = {
        item.session_id: item
        for item in DailySessionCompletion.objects.filter(
            session_id__in=target_ids,
            faculty=employee,
            completion_date=completed_at.date(),
        )
    }
    daily_create = []
    daily_update = []
    for target in newly_completed:
        completion = daily_existing.get(target.id)
        if completion:
            completion.completed = True
            completion.completed_at = completed_at
            daily_update.append(completion)
        else:
            daily_create.append(DailySessionCompletion(
                session=target,
                faculty=employee,
                completion_date=completed_at.date(),
                completed=True,
                completed_at=completed_at,
            ))
    if daily_create:
        DailySessionCompletion.objects.bulk_create(daily_create)
    if daily_update:
        DailySessionCompletion.objects.bulk_update(daily_update, ['completed', 'completed_at'])

    target_students = []
    for target in newly_completed:
        target_students.extend((target, student) for student in active_students_for_batch(target.batch).select_related('user'))

    existing_statuses = {
        (item.session_id, item.student_id): item
        for item in StudentSessionStatus.objects.filter(
            session_id__in=target_ids,
            student_id__in=[student.id for _, student in target_students],
        )
    }
    existing_progress = {
        (item.session_id, item.student_id): item
        for item in Student_Session_Progress.objects.filter(
            session_id__in=target_ids,
            student_id__in=[student.id for _, student in target_students],
        )
    }
    statuses_to_create, statuses_to_update = [], []
    progress_to_create, progress_to_update = [], []
    notifications = []

    for target, student in target_students:
        key = (target.id, student.id)
        status_obj = existing_statuses.get(key)
        if status_obj:
            status_obj.staff_completed = True
            status_obj.staff_completed_at = status_obj.staff_completed_at or target.completed_date
            if status_obj.student_status != 'completed':
                status_obj.student_status = 'pending'
            statuses_to_update.append(status_obj)
        else:
            statuses_to_create.append(StudentSessionStatus(
                student=student,
                session=target,
                staff_completed=True,
                staff_completed_at=completed_at,
                student_status='pending',
            ))

        progress = existing_progress.get(key)
        if progress:
            progress.staff_completed = True
            progress.staff_completed_at = progress.staff_completed_at or target.completed_date
            if progress.student_status == 'not_started':
                progress.student_status = 'pending'
            progress_to_update.append(progress)
        else:
            progress_to_create.append(Student_Session_Progress(
                student=student,
                session=target,
                staff_completed=True,
                staff_completed_at=completed_at,
                completed=False,
                student_status='pending',
            ))

        if student.user_id:
            notifications.append((student.user_id, target))

    if statuses_to_create:
        StudentSessionStatus.objects.bulk_create(statuses_to_create)
    if statuses_to_update:
        StudentSessionStatus.objects.bulk_update(
            statuses_to_update,
            ['staff_completed', 'staff_completed_at', 'student_status'],
        )
    if progress_to_create:
        Student_Session_Progress.objects.bulk_create(progress_to_create)
    if progress_to_update:
        Student_Session_Progress.objects.bulk_update(
            progress_to_update,
            ['staff_completed', 'staff_completed_at', 'student_status', 'updated_at'],
        )

    # Batch-create only notifications not already sent for this session today.
    if notifications:
        user_ids = [user_id for user_id, _ in notifications]
        existing_notifications = set(SessionNotification.objects.filter(
            to_user_id__in=user_ids,
            notification_type='session_completed',
            created_at__date=timezone.localdate(),
        ).values_list('to_user_id', 'message'))
        notification_rows = []
        pending_notification_keys = set()
        for user_id, target in notifications:
            title = f'Session {target.session_number} Completed'
            message = f"Session {target.session_number}: '{target.title}' has been completed by your trainer. Open Student Desk and mark it as complete."
            notification_key = (user_id, message)
            if notification_key not in existing_notifications and notification_key not in pending_notification_keys:
                notification_rows.append(SessionNotification(
                    from_user=actor_user,
                    to_user_id=user_id,
                    user_id=user_id,
                    notification_type='session_completed',
                    title=title,
                    message=message,
                    requires_action=True,
                ))
                pending_notification_keys.add(notification_key)
        if notification_rows:
            SessionNotification.objects.bulk_create(notification_rows)
            push_groups = {}
            for notification in notification_rows:
                key = (notification.title, notification.message)
                push_groups.setdefault(key, set()).add(notification.to_user_id)
            for (title, message), user_ids in push_groups.items():
                queue_student_push(user_ids, title, message, '/studentdesk')

    return targets


def _ensure_student_session_rows(batch, sessions):
    students = active_students_for_batch(batch)
    for student in students:
        for session in sessions:
            Student_Session_Progress.objects.get_or_create(
                student=student,
                session=session,
                defaults={
                    'completed': False,
                    'staff_completed': False,
                    'student_status': 'not_started',
                    'has_doubt': False,
                    'doubt_resolved': False,
                }
            )
            StudentSessionStatus.objects.get_or_create(
                student=student,
                session=session,
                defaults={
                    'staff_completed': False,
                    'student_status': 'pending',
                }
            )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def extract_and_store_sessions(request, batch_id):
    """
    Extract sessions from batch/course logsheet and store in database.
    Automatically uses course_logsheet if batch_logsheet is empty.
    Existing staff completion ticks, student session progress, doubts, and
    notifications are preserved.
    """
    try:
        print(f"\n{'='*60}")
        print(f"[SESSION_EXTRACT] START: batch_id={batch_id}")
        print(f"{'='*60}")
        
        batch = Batches.objects.get(id=batch_id)
        print(f"[SESSION_EXTRACT] Batch {batch.id}: {batch.batch_number}")
        print(f"[SESSION_EXTRACT] Batch.course_logsheet: {batch.course_logsheet.name if batch.course_logsheet else 'EMPTY'}")
        print(f"[SESSION_EXTRACT] Course.course_logsheet: {batch.course_name.course_logsheet.name if batch.course_name and batch.course_name.course_logsheet else 'EMPTY'}")
        
        # Validate that a logsheet exists (batch or course)
        if not batch.course_logsheet and (not batch.course_name or not batch.course_name.course_logsheet):
            return Response({
                'error': 'No logsheet uploaded for this batch or course. Please upload a PDF logsheet first.'
            }, status=400)

        before_count = CourseSession.objects.filter(batch=batch).count()
        added_count = sync_missing_sessions_from_logsheet(batch, debug=True)
        sessions = CourseSession.objects.filter(batch=batch).order_by('session_number')

        if not sessions.exists():
            specific_error = getattr(batch, '_logsheet_extract_error', '')
            error_msg = (
                (specific_error + ' ') if specific_error else ''
            ) + (
                'Could not extract any sessions from the PDF logsheet. '
                'Supported formats: "Session 1", "Module-1", "Day 1", "1. Topic", "1) Topic", '
                '"1 - Topic", "1: Topic", "Session 61: WEB ARCHITECTURE", or table format with numbers. '
                'Check deployment logs for first 2000 characters of extracted PDF text.'
            )
            print(f"[SESSION_EXTRACT] ERROR: {error_msg}")
            return Response({'error': error_msg}, status=400)
        
        students_count = active_students_for_batch(batch).count()
        
        print(f"\n[SESSION_EXTRACT] COMPLETE:")
        print(f"  ? Sessions available: {sessions.count()}")
        print(f"  ? Existing sessions before sync: {before_count}")
        print(f"  ? Missing sessions added: {added_count}")
        print(f"  ? Total sessions now: {sessions.count()}")
        print(f"  ? Staff/student progress preserved")
        print(f"{'='*60}\n")
        
        return Response({
            'success': True,
            'message': f'Session sheet synced safely. {added_count} missing sessions added; existing staff completion ticks were preserved.',
            'sessions': CourseSessionSerializer(sessions, many=True).data,
            'total_sessions': sessions.count(),
            'students_updated': students_count,
            'preserved_progress': True,
        })
        
    except Batches.DoesNotExist:
        print(f"[SESSION_EXTRACT] ERROR: Batch {batch_id} not found")
        return Response({'error': 'Batch not found.'}, status=404)
    except Exception as e:
        print(f"[SESSION_EXTRACT] ERROR: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()
        return Response({'error': str(e)}, status=500)

# -- ADMIN: MENTORS LIST -------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_view_mentors(request):
    designation = request.query_params.get('designation')
    branch = request.query_params.get('branch')
    qs = Employee.objects.all().order_by('first_name')
    if designation:
        qs = qs.filter(designation__iexact=designation)
    if branch:
        qs = qs.filter(branch=branch)
    return Response(EmployeeSerializer(qs, many=True).data)


# -- STAFF STUDENT LEAVE MANAGEMENT -------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def staff_student_leave_requests(request):
    """Staff views leave requests from their assigned students"""
    try:
        staff = Employee.objects.get(user=request.user)
        leaves = StudentLeaveApplication.objects.filter(
            assigned_staff=staff,
            student__assigned_staff=staff,
        ).order_by('-applied_at')
        
        data = []
        for l in leaves:
            data.append({
                'id': l.id,
                'student_name': f"{l.student.first_name} {l.student.last_name or ''}",
                'student_id': l.student.student_id,
                'leave_type': l.leave_type,
                'start_date': l.start_date.strftime('%Y-%m-%d'),
                'end_date': l.end_date.strftime('%Y-%m-%d'),
                'number_of_days': l.number_of_days,
                'reason': l.reason,
                'contact_info': l.contact_info,
                'status': l.status,
                'applied_at': l.applied_at,
            })
        return Response({'results': data})
    except Employee.DoesNotExist:
        return Response({'error': 'Staff not found'}, status=404)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def staff_process_student_leave(request, pk):
    """Staff approves or rejects student leave request"""
    try:
        staff = Employee.objects.get(user=request.user)
        leave = StudentLeaveApplication.objects.get(
            id=pk,
            assigned_staff=staff,
            student__assigned_staff=staff,
        )
        
        new_status = request.data.get('status')
        remarks = request.data.get('remarks', '')
        
        if new_status not in ['approved', 'rejected']:
            return Response({'error': 'Invalid status'}, status=400)
        
        previous_status = leave.status
        leave.status = new_status
        leave.staff_remarks = remarks
        leave.processed_at = timezone.now()
        leave.save()
        
        # Update student's used leave days if approved
        if new_status == 'approved':
            leave.student.update_used_leave_days()
        if previous_status != new_status and leave.student.user_id:
            queue_student_push(
                [leave.student.user_id], 'Leave request updated',
                f'Your leave request was {new_status} by your mentor.', '/leavehistory',
            )
        
        return Response({'success': True, 'status': leave.status})
    except Employee.DoesNotExist:
        return Response({'error': 'Staff not found'}, status=404)
    except StudentLeaveApplication.DoesNotExist:
        return Response({'error': 'Leave request not found'}, status=404)



@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_quizzes(request):
    """Get quizzes available for the logged-in student with ALL options"""
    try:
        _publish_due_quizzes()
        student = Students.objects.get(user=request.user)
        student_batches_list = _student_current_content_batches(student)
        student_batch_ids = list({batch.id for batch in student_batches_list if batch and batch.id})
        if not student_batch_ids:
            return Response({'results': []})
        
        # Use the complete active enrollment ID set. A student can belong to
        # more than one course or parallel batch, and each batch can receive a
        # different staff quiz. Filtering through the legacy primary batch
        # would silently hide quizzes from the student's other active batches.
        quizzes = Quiz.objects.filter(
            Q(assigned_batches__id__in=student_batch_ids) | Q(batch_id__in=student_batch_ids),
            quiz_scope='staff_batch', is_published=True
        ).select_related('batch', 'batch__course_name').prefetch_related('assigned_batches').distinct().order_by('-created_at')
        
        data = []
        for quiz in quizzes:
            timed_windows = [v for k,v in quiz.batch_schedules.items() if int(k) in student_batch_ids and v.get('duration_minutes')]
            active_window = next((v for v in timed_windows if _two_day_window(v['test_date'], v.get('assigned_at'))[0] <= timezone.now() < _two_day_window(v['test_date'], v.get('assigned_at'))[1]), None)
            visible_schedules = {}
            for key, value in quiz.batch_schedules.items():
                if int(key) in student_batch_ids:
                    available_from, expires_at = _quiz_availability_window(quiz, value)
                    visible_schedules[key] = {**value, 'available_from': available_from, 'expires_at': expires_at}
            quiz_window = _quiz_availability_window(quiz) if not quiz.batch_schedules else (None, None)
            attempts = QuizAttempt.objects.filter(student=student, quiz=quiz)
            completed_attempts = attempts.filter(is_completed=True)
            best_score = attempts.filter(is_completed=True).order_by('-percentage').first()
            is_completed = completed_attempts.exists()
            
            questions = quiz.questions.all().order_by('question_number')
            questions_data = []
            total_marks = 0
            for q in questions:
                questions_data.append({
                    'id': q.id,
                    'question_text': q.question_text,
                    'option_a': q.option_a or '',
                    'option_b': q.option_b or '',
                    'option_c': q.option_c or '',
                    'option_d': q.option_d or '',
                    'marks': q.marks,
                })
                total_marks += q.marks
            
            # If no questions, use default
            if total_marks == 0 and questions.count() > 0:
                total_marks = questions.count()
            
            data.append({
                'id': quiz.id,
                'title': quiz.title,
                'description': quiz.description,
                'total_questions': questions.count(),
                'total_marks': total_marks,  # Send calculated total_marks
                'two_day_window': bool(active_window or timed_windows),
                'availability_hours': 48,
                'available_from': quiz_window[0],
                'expires_at': quiz_window[1],
                'duration_minutes': (active_window or next(iter(timed_windows), {})).get('duration_minutes', quiz.duration_minutes),
                'passing_marks': quiz.passing_marks,
                'max_attempts': quiz.max_attempts,
                'user_attempts': attempts.count(),
                'best_score': best_score.percentage if best_score else None,
                'status': 'completed' if is_completed else _student_quiz_window_status(quiz, student),
                'batch_schedules': visible_schedules,
                'start_date': quiz.start_date,
                'end_date': quiz.end_date,
                'last_attempt_id': best_score.id if best_score else None,
                'completed_at': best_score.submitted_at if best_score else None,
                'batch_id': quiz.batch_id or next((batch.id for batch in quiz.assigned_batches.all() if batch.id in student_batch_ids), None),
                'batch_number': quiz.batch.batch_number if quiz.batch else ', '.join(batch.batch_number for batch in quiz.assigned_batches.all()),
                'course_name': quiz.batch.course_name.course_name if quiz.batch and quiz.batch.course_name else '',
                'questions': questions_data
            })
        
        return Response({'results': data})
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def student_take_quiz(request, quiz_id):
    """Student submits quiz answers"""
    try:
        student = Students.objects.get(user=request.user)
        quiz = Quiz.objects.get(id=quiz_id, is_published=True)
        if quiz.quiz_scope != 'staff_batch':
            return Response({'error': 'This question set is available in Practice Your Skillset.'}, status=404)
        now = timezone.now()
        spec = _clock_spec(student, 'quiz', quiz_id)
        timeout_delivery = False
        if request.data.get('auto_submitted') is True:
            from .models import AssessmentClock
            earliest = now - timedelta(seconds=15)
            delivery_spec = spec or _clock_spec(student, 'quiz', quiz_id, at=earliest)
            if delivery_spec:
                timeout_delivery = AssessmentClock.objects.filter(
                    student=student, schedule_key=delivery_spec[0],
                    deadline__gte=earliest, deadline__lte=now,
                ).exists()
        if not timeout_delivery and _student_quiz_window_status(quiz, student) != 'available':
            return Response({'error': 'This quiz is available only during its scheduled time.'}, status=400)
        
        assigned_batch_ids = [batch.id for batch in _student_current_content_batches(student)]
        assigned_to_batch = (
            quiz.quiz_scope == 'staff_batch' and (
                quiz.batch_id in assigned_batch_ids or
                quiz.assigned_batches.filter(id__in=assigned_batch_ids).exists()
            )
        )
        if not assigned_to_batch:
            return Response({'error': 'This quiz is not assigned to your batch'}, status=400)
        if spec and not timeout_delivery and not _clock_valid(student, spec):
            return Response({'error': 'Your attempt has not started or its duration has expired.'}, status=400)
        
        # Student quizzes are one-time only in the mobile app.
        existing_attempts = QuizAttempt.objects.filter(student=student, quiz=quiz).count()
        if existing_attempts > 0:
            return Response({'error': 'You have already attended this quiz. Only one attempt allowed.'}, status=400)

        # Check attempt limit
        if existing_attempts >= quiz.max_attempts and quiz.max_attempts > 0:
            return Response({'error': f'Maximum attempts ({quiz.max_attempts}) reached'}, status=400)
        
        answers_data = request.data.get('answers', {})
        questions = quiz.questions.all()
        
        # Debug prints
        print("=" * 60)
        print(f"QUIZ: {quiz.title}")
        print(f"Total questions in DB: {questions.count()}")
        
        # Calculate total_marks from questions
        total_marks = 0
        for q in questions:
            total_marks += q.marks
            print(f"Question {q.id}: marks = {q.marks}")
        
        print(f"Calculated TOTAL_MARKS: {total_marks}")
        print(f"Quiz.total_marks in DB: {quiz.total_marks}")
        print(f"Received answers: {answers_data}")
        print("=" * 60)
        
        # If total_marks is still 0, set default
        if total_marks == 0:
            total_marks = questions.count()  # Each question 1 mark
            print(f"WARNING: total_marks was 0, set to {total_marks}")
        
        # Calculate score
        score = 0
        correct_count = 0
        
        for question in questions:
            selected = answers_data.get(str(question.id), '')
            
            # Normalize for comparison
            selected_normalized = str(selected).strip().upper()
            correct_normalized = str(question.correct_answer).strip().upper()
            
            is_correct = selected_normalized == correct_normalized
            
            if is_correct:
                score += question.marks
                correct_count += 1
                print(f"Q{question.id}: CORRECT (+{question.marks})")
            else:
                print(f"Q{question.id}: WRONG (selected={selected_normalized}, correct={correct_normalized})")
        
        # Calculate percentage
        if total_marks > 0:
            percentage = round((score / total_marks) * 100, 1)
        else:
            percentage = 0
            
        is_passed = percentage >= quiz.passing_marks
        
        print(f"\nFINAL: score={score}, total_marks={total_marks}, percentage={percentage}%")
        print("=" * 60)
        
        # Save attempt
        attempt = QuizAttempt.objects.create(
            quiz=quiz,
            student=student,
            attempt_number=existing_attempts + 1,
            score=score,
            percentage=percentage,
            is_passed=is_passed,
            is_completed=True,
            submitted_at=timezone.now()
        )
        
        # Also update quiz.total_marks for future reference
        if quiz.total_marks != total_marks:
            quiz.total_marks = total_marks
            quiz.total_questions = questions.count()
            quiz.save()
            print(f"Updated quiz.total_marks to {total_marks}")
        
        # Save answers
        for question in questions:
            selected = answers_data.get(str(question.id), '')
            selected_normalized = str(selected).strip().upper()
            correct_normalized = str(question.correct_answer).strip().upper()
            is_correct = selected_normalized == correct_normalized
            marks_obtained = question.marks if is_correct else 0
            
            QuizAnswer.objects.create(
                attempt=attempt,
                question=question,
                selected_answer=selected,
                is_correct=is_correct,
                marks_obtained=marks_obtained
            )

        quiz_recipients = []
        if quiz.created_by and quiz.created_by.user:
            quiz_recipients.append(quiz.created_by.user)
        if quiz.batch and quiz.batch.faculty and quiz.batch.faculty.user:
            quiz_recipients.append(quiz.batch.faculty.user)
        if student.assigned_staff and student.assigned_staff.user:
            quiz_recipients.append(student.assigned_staff.user)
        for recipient in set(quiz_recipients):
            _queue_user_notification(
                recipient,
                request.user,
                'quiz_result',
                'Quiz Result Submitted',
                f"Quiz Result: {student.first_name} {student.last_name or ''} completed {quiz.title} with {percentage}%.",
                False,
            )
        
        return Response({
            'attempt_id': attempt.id,
            'score': score,
            'total_marks': total_marks,
            'percentage': percentage,
            'is_passed': is_passed,
            'correct_count': correct_count,
            'total_questions': questions.count()
        })
        
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)
    except Quiz.DoesNotExist:
        return Response({'error': 'Quiz not found'}, status=404)
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return Response({'error': str(e)}, status=400)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def quiz_result_details(request, attempt_id):
    """Get detailed quiz result with answers"""
    try:
        attempt = QuizAttempt.objects.select_related(
            'quiz',
            'quiz__batch',
            'quiz__created_by',
            'student',
            'student__user',
            'student__assigned_staff',
        ).get(id=attempt_id)
        
        # Check permission
        has_access = attempt.student.user == request.user or request.user.is_superuser or request.user.is_staff
        if not has_access:
            try:
                employee = Employee.objects.get(user=request.user)
                has_access = (
                    attempt.quiz.created_by_id == employee.id or
                    (attempt.quiz.batch and attempt.quiz.batch.faculty_id == employee.id) or
                    attempt.student.assigned_staff_id == employee.id
                )
            except Employee.DoesNotExist:
                has_access = False

        if not has_access:
            return Response({'error': 'Access denied'}, status=403)
        
        answers = QuizAnswer.objects.filter(attempt=attempt).select_related('question').order_by('question__question_number')
        
        questions_details = []
        for answer in answers:
            q = answer.question
            # Get selected option text
            selected_option_text = ''
            if answer.selected_answer:
                if answer.selected_answer.upper() == 'A':
                    selected_option_text = q.option_a
                elif answer.selected_answer.upper() == 'B':
                    selected_option_text = q.option_b
                elif answer.selected_answer.upper() == 'C':
                    selected_option_text = q.option_c
                elif answer.selected_answer.upper() == 'D':
                    selected_option_text = q.option_d
            
            # Get correct option text
            correct_option_text = ''
            if q.correct_answer.upper() == 'A':
                correct_option_text = q.option_a
            elif q.correct_answer.upper() == 'B':
                correct_option_text = q.option_b
            elif q.correct_answer.upper() == 'C':
                correct_option_text = q.option_c
            elif q.correct_answer.upper() == 'D':
                correct_option_text = q.option_d
            
            questions_details.append({
                'question_id': q.id,
                'question_number': q.question_number,
                'question_text': q.question_text,
                'selected_answer': answer.selected_answer or '-',
                'selected_option_text': selected_option_text or 'Not answered',
                'correct_answer': q.correct_answer,
                'correct_option_text': correct_option_text or 'N/A',
                'is_correct': answer.is_correct,
                'marks': q.marks,
                'marks_obtained': answer.marks_obtained,
                'explanation': q.explanation or '',
            })
        
        wrong_count = len([q for q in questions_details if not q['is_correct']])
        
        return Response({
            'attempt_id': attempt.id,
            'quiz_title': attempt.quiz.title,
            'student_name': f"{attempt.student.first_name} {attempt.student.last_name or ''}".strip(),
            'student_id': attempt.student.student_id,
            'attempt_number': attempt.attempt_number,
            'score': attempt.score,
            'total_marks': attempt.quiz.total_marks,
            'percentage': attempt.percentage,
            'is_passed': attempt.is_passed,
            'correct_count': sum(1 for a in answers if a.is_correct),
            'wrong_count': wrong_count,
            'total_questions': answers.count(),
            'submitted_at': attempt.submitted_at,
            'questions': questions_details,
        })
    except QuizAttempt.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_assigned_tests(request):
    try:
        student = Students.objects.get(user=request.user)
    except Students.DoesNotExist:
        return Response([])

    student_batches_list = _student_current_content_batches(student)
    if not student_batches_list:
        return Response([])

    # Only tests assigned to this student's active batches.
    assigned = AssignedTest.objects.filter(
        batch__in=student_batches_list,
    ).select_related('test', 'batch', 'batch__course_name').order_by('-assigned_date')

    def assignment_window(assignment):
        if assignment.duration_minutes:
            return None, None
        test = assignment.test
        start = assignment.start_time or test.start_time
        end = assignment.end_time
        if start and not end and test.duration_minutes:
            end = (datetime.combine(timezone.localdate(), start) + timedelta(minutes=test.duration_minutes)).time()
        return start, end

    def test_status(assignment):
        start, end = _test_availability_window(assignment)
        now = timezone.now()
        return 'Upcoming' if now < start else 'Expired' if now >= end else 'Active'

    data = []
    assigned_test_ids = set()
    for a in assigned:
        test = a.test
        assigned_test_ids.add(test.id)
        questions = Question.objects.filter(test=test)
        paper_url = request.build_absolute_uri(test.question_paper.url) if test.question_paper else None
        data.append({
            'id': a.id,
            'test_id': test.id,
            'test_title': test.title,
            'test_description': test.description,
            'test_type': test.test_type,
            'creation_method': test.creation_method,
            'instructions': test.instructions,
            'test_date': a.test_date or test.test_date,
            'start_time': assignment_window(a)[0],
            'end_time': assignment_window(a)[1],
            'two_day_window': bool(a.duration_minutes),
            'availability_hours': 48,
            'available_from': _test_availability_window(a)[0],
            'expires_at': _test_availability_window(a)[1],
            'duration_minutes': a.duration_minutes or (
                int((datetime.combine(timezone.localdate(), assignment_window(a)[1]) - datetime.combine(timezone.localdate(), assignment_window(a)[0])).total_seconds() / 60)
                if assignment_window(a)[0] and assignment_window(a)[1] else test.duration_minutes
            ),
            'question_paper_url': paper_url,
            'total_questions': questions.count(),
            'status': test_status(a),
            'trainer': f"{test.created_by.first_name} {test.created_by.last_name or ''}".strip() if test.created_by else '',
            'assigned_date': a.assigned_date if hasattr(a, 'assigned_date') else None,
            'has_submission': TestResult.objects.filter(student=student, test=test, submitted_at__gte=a.assigned_date).exists(),
            'batch_id': a.batch_id,
            'batch_number': a.batch.batch_number if a.batch else '',
            'course_name': test.course.course_name if test.course else (a.batch.course_name.course_name if a.batch and a.batch.course_name else ''),
        })

    return Response(data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_test_results(request):
    try:
        student = Students.objects.get(user=request.user)
    except Students.DoesNotExist:
        return Response({'results': []})

    # -- Only results for THIS student --
    results = TestResult.objects.filter(
        student=student
    ).select_related('test').order_by('-submitted_at')

    data = []
    for r in results:
        submission_file_url = request.build_absolute_uri(r.submission_file.url) if r.submission_file else None
        question_paper_url = request.build_absolute_uri(r.test.question_paper.url) if r.test.question_paper else None
        data.append({
            'id': r.id,
            'test_id': r.test.id,
            'test_title': r.test.title,
            'test_type': r.test.test_type,
            'creation_method': r.test.creation_method,
            'question_paper_url': question_paper_url,
            'submission_file_url': submission_file_url,
            'manual_mark': r.manual_mark,
            'max_marks': r.max_marks,
            'evaluated_at': r.evaluated_at,
            'score': r.score,
            'total_questions': r.total_questions,
            'percentage': float(r.percentage),
            'submitted_at': r.submitted_at,
        })

    return Response({'results': data})



@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def student_take_test(request, test_id):
    """Student submits test answers - ONE TIME ONLY"""
    try:
        student = Students.objects.get(user=request.user)
        test = QuizTest.objects.get(id=test_id)
        
        # Check if student is in a batch that has this test assigned
        student_batches_list = _student_current_content_batches(student)
        if not student_batches_list:
            return Response({'error': 'You are not assigned to any batch'}, status=400)
        
        assignments = list(AssignedTest.objects.filter(
            test=test,
            batch__in=student_batches_list,
        ))

        if not assignments:
            return Response({'error': 'This test is not assigned to your batch'}, status=400)

        def assignment_is_open(assignment):
            start, end = _test_availability_window(assignment)
            return start <= timezone.now() < end

        if not any(assignment_is_open(assignment) for assignment in assignments):
            return Response({'error': 'This test is available only during the assigned batch time window.'}, status=400)
        
        # ? ONE TIME ATTEMPT - Check if already taken
        open_assignments = [assignment for assignment in assignments if assignment_is_open(assignment)]
        assignment = max(open_assignments, key=lambda item: item.assigned_date)
        if request.data.get('assignment_id'):
            assignment = next((a for a in open_assignments if str(a.pk) == str(request.data['assignment_id'])), None)
            if not assignment:
                return Response({'error': 'Assignment unavailable.'}, status=400)
        if assignment.duration_minutes and not _clock_valid(student, _clock_spec(student, 'test', test_id, assignment.pk)):
            return Response({'error': 'Your attempt has not started or its duration has expired.'}, status=400)
        if TestResult.objects.filter(student=student, test=test, submitted_at__gte=assignment.assigned_date).exists():
            return Response({'error': 'You have already taken this test. Only one attempt allowed.'}, status=400)
        
        questions = Question.objects.filter(test=test)
        submitted_files = request.FILES.getlist('submission_files')
        submission_file = request.FILES.get('submission_file') or request.FILES.get('answer_file')

        if submitted_files:
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as answer_zip:
                for uploaded in submitted_files:
                    safe_name = str(uploaded.name or 'answer-file').replace('\\', '/').lstrip('/')
                    answer_zip.writestr(safe_name, uploaded.read())
            zip_buffer.seek(0)
            submission_file = ContentFile(
                zip_buffer.getvalue(),
                name=f"{student.student_id}_{test.id}_answers.zip"
            )

        # A technical test is evaluated by the trainer from the submitted
        # answer file, even when its questions were entered manually.
        if test.test_type == 'technical' or test.creation_method == 'upload' or test.question_paper:
            if not submission_file:
                return Response({'error': 'Please upload your answer file before submitting the test.'}, status=400)

            result = TestResult.objects.create(
                student=student,
                test=test,
                assignment=assignment,
                score=0,
                total_questions=0,
                percentage=0,
                submission_file=submission_file,
            )

            return Response({
                'id': result.id,
                'score': 0,
                'total_questions': 0,
                'total_marks': 0,
                'percentage': 0,
                'is_passed': False,
                'submission_file_url': request.build_absolute_uri(result.submission_file.url) if result.submission_file else None,
                'manual_mark': result.manual_mark,
                'max_marks': result.max_marks,
                'message': 'Test submitted successfully. Your mentor will update the mark after review.',
            }, status=201)

        answers_data = request.data.get('answers', {})
        
        # Calculate score
        score = 0
        total_questions = questions.count()
        
        for question in questions:
            question_id = str(question.id)
            selected_value = answers_data.get(question_id, '')
            
            # Determine what the correct answer should be
            correct_text = ""
            if question.correct_answer in ['A', 'a', '1', question.option1]:
                correct_text = question.option1
            elif question.correct_answer in ['B', 'b', '2', question.option2]:
                correct_text = question.option2
            elif question.correct_answer in ['C', 'c', '3', question.option3]:
                correct_text = question.option3
            elif question.correct_answer in ['D', 'd', '4', question.option4]:
                correct_text = question.option4
            else:
                correct_text = question.correct_answer
            
            # Determine what the student selected
            selected_text = ""
            if selected_value in ['A', 'a', '1', 'option1']:
                selected_text = question.option1
            elif selected_value in ['B', 'b', '2', 'option2']:
                selected_text = question.option2
            elif selected_value in ['C', 'c', '3', 'option3']:
                selected_text = question.option3
            elif selected_value in ['D', 'd', '4', 'option4']:
                selected_text = question.option4
            else:
                selected_text = selected_value
            
            is_correct = selected_text.lower().strip() == correct_text.lower().strip()
            
            if is_correct:
                score += 1
        
        percentage = (score / total_questions * 100) if total_questions > 0 else 0
        is_passed = percentage >= 50
        
        # Save result
        result = TestResult.objects.create(
            student=student,
            test=test,
            assignment=assignment,
            score=score,
            total_questions=total_questions,
            percentage=percentage
        )
        
        return Response({
            'score': score,
            'total_questions': total_questions,
            'percentage': percentage,
            'is_passed': is_passed
        })
        
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)
    except QuizTest.DoesNotExist:
        return Response({'error': 'Test not found'}, status=404)
    except Exception as e:
        print(f"Error: {e}")
        return Response({'error': str(e)}, status=400)



@api_view(['GET'])
@permission_classes([IsAuthenticated])
def test_result_details(request, result_id):
    """Get detailed test result with answers"""
    try:
        result = TestResult.objects.get(id=result_id)
        
        # Check if the result belongs to the logged-in student
        if result.student.user != request.user:
            return Response({'error': 'Access denied'}, status=403)
        
        # Get the questions and answers
        test = result.test
        questions = Question.objects.filter(test=test)
        
        # You'll need to store answers in a separate model or parse from result
        # For now, return basic details
        return Response({
            'test_title': test.title,
            'score': result.score,
            'total_questions': result.total_questions,
            'percentage': result.percentage,
            'is_passed': result.percentage >= 50,
            'correct_count': result.score,
            'wrong_count': result.total_questions - result.score,
            'submitted_at': result.submitted_at,
        })
    except TestResult.DoesNotExist:
        return Response({'error': 'Result not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def test_questions(request, test_id):
    """Get questions for a specific test"""
    try:
        test = QuizTest.objects.get(id=test_id)
        questions = Question.objects.filter(test=test)
        data = [{
            'id': q.id,
            'question_text': q.question_text,
            'option1': q.option1,
            'option2': q.option2,
            'option3': q.option3,
            'option4': q.option4,
        } for q in questions]
        return Response({'count': len(data), 'questions': data})
    except QuizTest.DoesNotExist:
        return Response({'error': 'Test not found'}, status=404)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_test_questions(request, test_id):
    """Get questions for a specific test"""
    try:
        test = QuizTest.objects.get(id=test_id)
        questions = Question.objects.filter(test=test)
        
        questions_data = []
        for q in questions:
            # Determine the correct option letter based on stored correct_answer
            correct_option = "A"  # default
            if q.correct_answer in ["1", "A", q.option1]:
                correct_option = "A"
            elif q.correct_answer in ["2", "B", q.option2]:
                correct_option = "B"
            elif q.correct_answer in ["3", "C", q.option3]:
                correct_option = "C"
            elif q.correct_answer in ["4", "D", q.option4]:
                correct_option = "D"
            
            questions_data.append({
                'id': q.id,
                'question_text': q.question_text,
                'option1': q.option1,
                'option2': q.option2,
                'option3': q.option3 or '',
                'option4': q.option4 or '',
            })
        
        return Response({
            'test_id': test.id,
            'test_title': test.title,
            'test_description': test.description,
            'test_type': test.test_type,
            'creation_method': test.creation_method,
            'instructions': test.instructions,
            'question_paper_url': request.build_absolute_uri(test.question_paper.url) if test.question_paper else None,
            'duration_minutes': test.duration_minutes,
            'total_questions': questions.count(),
            'questions': questions_data
        })
    except QuizTest.DoesNotExist:
        return Response({'error': 'Test not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def test_results(request):
    try:
        employee = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Employee not found'}, status=404)

    batch_id = request.query_params.get('batch_id')

    # -- Only show results for students assigned to THIS staff --
    staff_batch_ids = Batches.objects.filter(Q(faculty=employee) | Q(trainer_assignments__trainer=employee)).values('id')
    reassigned_student_ids = ReassignedStudentRecord.objects.filter(
        Q(previous_trainer=employee) | Q(reassigned_trainer=employee)
    ).values('student_id')
    results = TestResult.objects.select_related(
        'student', 'test', 'student__assigned_batch', 'test__created_by', 'assignment__batch'
    ).filter(
        Q(student__assigned_staff=employee) | Q(test__created_by=employee) |
        Q(assignment__batch_id__in=staff_batch_ids, student__id__in=reassigned_student_ids)
    ).order_by('-submitted_at')

    if batch_id:
        results = results.filter(
            Q(assignment__batch_id=batch_id) |
            Q(assignment__isnull=True, student__assigned_batch_id=batch_id)
        )

    results = results.distinct()

    data = []
    for r in results:
        result_batch = r.assignment.batch if r.assignment_id else r.student.assigned_batch
        submission_file_url = request.build_absolute_uri(r.submission_file.url) if r.submission_file else None
        question_paper_url = request.build_absolute_uri(r.test.question_paper.url) if r.test.question_paper else None
        data.append({
            'id': r.id,
            'student_name': f"{r.student.first_name} {r.student.last_name}",
            'student_id': r.student.student_id,
            'batch_number': result_batch.batch_number if result_batch else '—',
            'batch_id': result_batch.id if result_batch else None,
            'test_title': r.test.title,
            'test_id': r.test.id,
            'test_type': r.test.test_type,
            'creation_method': r.test.creation_method,
            'question_paper_url': question_paper_url,
            'submission_file_url': submission_file_url,
            'manual_mark': r.manual_mark,
            'max_marks': r.max_marks,
            'evaluated_at': r.evaluated_at,
            'score': r.score,
            'total_questions': r.total_questions,
            'percentage': float(r.percentage),
            'submitted_at': r.submitted_at,
        })

    return Response(data)


@api_view(['PATCH', 'PUT'])
@permission_classes([IsAuthenticated])
def staff_update_test_result_mark(request, result_id):
    try:
        employee = Employee.objects.get(user=request.user)
    except Employee.DoesNotExist:
        return Response({'error': 'Employee not found'}, status=404)

    try:
        result = TestResult.objects.select_related('student', 'test', 'test__created_by').get(id=result_id)
    except TestResult.DoesNotExist:
        return Response({'error': 'Test result not found'}, status=404)

    can_mark = (
        result.student.assigned_staff_id == employee.id
        or result.test.created_by_id == employee.id
        or is_admin_user(request.user)
        or (result.assignment_id and _is_batch_trainer(result.assignment.batch, employee) and
            ReassignedStudentRecord.objects.filter(student=result.student).filter(
                Q(previous_trainer=employee) | Q(reassigned_trainer=employee)
            ).exists())
    )
    if not can_mark:
        return Response({'error': 'Access denied'}, status=403)

    raw_mark = request.data.get('mark', request.data.get('manual_mark', request.data.get('score')))
    if raw_mark in [None, '']:
        return Response({'error': 'Mark is required'}, status=400)

    try:
        mark = float(raw_mark)
        max_marks = float(request.data.get('max_marks') or result.max_marks or 100)
    except (TypeError, ValueError):
        return Response({'error': 'Enter a valid mark'}, status=400)

    if mark < 0 or max_marks <= 0:
        return Response({'error': 'Mark and max marks must be valid positive values'}, status=400)

    result.manual_mark = mark
    result.max_marks = max_marks
    result.score = int(round(mark))
    result.total_questions = int(round(max_marks))
    result.percentage = round((mark / max_marks) * 100, 1)
    result.evaluated_by = employee
    result.evaluated_at = timezone.now()
    result.save(update_fields=[
        'manual_mark', 'max_marks', 'score', 'total_questions',
        'percentage', 'evaluated_by', 'evaluated_at'
    ])
    if result.student.user_id:
        queue_student_push(
            [result.student.user_id], 'Technical test result ready',
            f'Your mark for {result.test.title} is available.', '/quizzes',
        )

    return Response({
        'id': result.id,
        'manual_mark': result.manual_mark,
        'max_marks': result.max_marks,
        'score': result.score,
        'total_questions': result.total_questions,
        'percentage': result.percentage,
        'evaluated_at': result.evaluated_at,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_session_doubt_responses(request, session_id):
    """Get all doubt responses for a session"""
    try:
        student = Students.objects.get(user=request.user)
        session = CourseSession.objects.get(id=session_id)
        
        # Get the student's progress for this session
        progress = Student_Session_Progress.objects.filter(
            student=student, 
            session=session
        ).first()
        
        if not progress:
            return Response({'responses': [], 'has_response': False})
        
        # Get all responses for this doubt
        responses = DoubtResponse.objects.filter(
            doubt=progress
        ).select_related('staff').order_by('created_at')
        
        responses_data = []
        for response in responses:
            responses_data.append({
                'id': response.id,
                'staff_name': f"{response.staff.first_name} {response.staff.last_name or ''}",
                'message': response.message,
                'created_at': response.created_at,
            })
        
        return Response({
            'responses': responses_data,
            'has_response': len(responses_data) > 0,
            'session_title': session.title,
            'session_number': session.session_number
        })
        
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)
    except (CourseSession.DoesNotExist, Employee.DoesNotExist):
        return Response({'error': 'Session not found'}, status=404)
    except Exception as e:
        print(f"Error in get_session_doubt_responses: {e}")
        return Response({'error': str(e)}, status=500)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_student_progress_summary(request, student_id):
    """Get summary of student's progress for the current trainer"""
    try:
        trainer = Employee.objects.get(user=request.user)
        student = Students.objects.get(id=student_id, assigned_staff=trainer)
        
        batch = student.assigned_batch
        if not batch:
            return Response({'error': 'Student not assigned to any batch'}, status=400)
        
        total_sessions = CourseSession.objects.filter(batch=batch).count()
        completed_sessions = Student_Session_Progress.objects.filter(
            student=student,
            session__batch=batch,
            completed=True
        ).count()
        
        # Get details of completed sessions
        completed_details = []
        progress_records = Student_Session_Progress.objects.filter(
            student=student,
            session__batch=batch,
            completed=True
        ).select_related('session').order_by('session__session_number')
        
        for p in progress_records:
            completed_details.append({
                'session_number': p.session.session_number,
                'title': p.session.title,
                'completed_date': p.completed_date,
            })
        
        return Response({
            'student_name': f"{student.first_name} {student.last_name or ''}",
            'student_id': student.student_id,
            'batch_number': batch.batch_number,
            'total_sessions': total_sessions,
            'completed_sessions': completed_sessions,
            'remaining_sessions': total_sessions - completed_sessions,
            'completion_percentage': round((completed_sessions / total_sessions * 100), 1) if total_sessions > 0 else 0,
            'completed_sessions_details': completed_details,
            'logsheet_url': (
    batch.course_logsheet.url
    if batch.course_logsheet
    else batch.course_name.course_logsheet.url
    if batch.course_name and batch.course_name.course_logsheet
    else None
),
        })
        
    except Employee.DoesNotExist:
        return Response({'error': 'Trainer not found'}, status=404)
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)



# from django.http import HttpResponse
# import json

# @api_view(['GET'])
# @permission_classes([IsAuthenticated])
# def download_completion_report(request, student_id):
#     """Simple working version - returns text file for testing"""
#     try:
#         # Get the student
#         from .models import CompletedStudent
#         completed_student = CompletedStudent.objects.get(id=student_id)
        
#         # Create a simple text response
#         content = f"""
#         COMPLETION REPORT
#         =================
        
#         Student Name: {completed_student.first_name} {completed_student.last_name or ''}
#         Student ID: {completed_student.student_id}
#         Course: {completed_student.course_name or completed_student.course}
#         Batch: {completed_student.batch_number}
#         Branch: {completed_student.branch}
#         Start Date: {completed_student.batch_start_date}
#         Completion Date: {completed_student.completion_date}
#         Trainer: {completed_student.faculty_name}

#         """
        
#         response = HttpResponse(content, content_type='text/plain')
#         filename = f"completion_report_{completed_student.first_name}.txt"
#         response['Content-Disposition'] = f'attachment; filename="{filename}"'
#         return response
        
#     except CompletedStudent.DoesNotExist:
#         return Response({'error': f'Student with id {student_id} not found'}, status=404)
#     except Exception as e:
#         return Response({'error': str(e)}, status=500)


from django.http import HttpResponse
from io import BytesIO
import re


def _report_display_date(value):
    if not value:
        return ''
    try:
        return timezone.localtime(value).strftime('%d/%m/%Y') if timezone.is_aware(value) else value.strftime('%d/%m/%Y')
    except (TypeError, ValueError):
        return str(value)


def _completed_report_student(completed_student):
    """Resolve the live student row without trusting a client supplied id."""
    candidates = []
    for value in (completed_student.original_student_id, completed_student.student_id):
        if value:
            candidates.append(str(value))
    for value in candidates:
        if value.isdigit():
            student = Students.objects.filter(id=int(value)).first()
            if student:
                return student
        student = Students.objects.filter(student_id=value).first()
        if student:
            return student
    return None


def _completed_report_batch(completed_student):
    if str(completed_student.batch_id or '').isdigit():
        batch = Batches.objects.filter(id=int(completed_student.batch_id)).select_related('course_name', 'faculty').first()
        if batch:
            return batch
    return Batches.objects.filter(batch_number=completed_student.batch_number).select_related('course_name', 'faculty').first()


def _completion_report_course_batches(batch):
    """Return only the student's reporting batch and its assigned mentors.

    The batch itself already contains every trainer for a parallel schedule.
    Pulling every overlapping batch for the course leaks unrelated trainers'
    uploads into the student's completion report.
    """
    if not batch:
        return []
    return [
        Batches.objects.filter(id=batch.id).select_related('faculty').prefetch_related(
            'trainer_assignments__trainer'
        ).first() or batch
    ]


def _completion_report_payload(completed_student=None, *, student=None, batch=None, is_completed=True, snapshot=True):
    """Create one authoritative report for a completed or in-progress course."""
    is_graduate_report = bool(completed_student and completed_student.completion_type == 'full')
    if is_graduate_report and snapshot and completed_student.report_snapshot is not None:
        from copy import deepcopy
        from .completion_fees import completion_fee_records
        saved = deepcopy(completed_student.report_snapshot)
        current_fee_records = completion_fee_records(_completed_report_student(completed_student), _completed_report_batch(completed_student), completed_student)
        if 'records' not in saved.get('fees', {}):
            saved.setdefault('fees', {})['records'] = current_fee_records
        fee_ids = [record['fee_id'] for record in current_fee_records]
        if FeeTransaction.objects.filter(fee_payment_id__in=fee_ids, voided_at__isnull=False).exists():
            saved['fees'] = _completion_report_payload(completed_student, snapshot=False)['fees']
        return saved
    if student is None and completed_student is not None:
        student = _completed_report_student(completed_student)
    if batch is None and completed_student is not None:
        batch = _completed_report_batch(completed_student)

    report_student = completed_student or student
    if not report_student:
        return None
    report_batches = _completion_report_course_batches(batch)
    report_batch_ids = [item.id for item in report_batches if item]

    # Every trainer assigned to the completed course appears separately.  This
    # keeps parallel-batch learning activity visible instead of attributing all
    # material and assessment counts to only the mentor who completed it.
    report_trainers = {}
    for report_batch in report_batches:
        if report_batch.faculty_id:
            report_trainers[report_batch.faculty_id] = report_batch.faculty
        for assignment in report_batch.trainer_assignments.all():
            report_trainers[assignment.trainer_id] = assignment.trainer
    trainer_content_summary = []
    for trainer in sorted(report_trainers.values(), key=lambda item: (item.first_name or '', item.last_name or '', item.id)):
        trainer_content_summary.append({
            'trainer_id': trainer.id,
            'trainer_name': f"{trainer.first_name} {trainer.last_name or ''}".strip(),
            'tests_assigned': AssignedTest.objects.filter(
                batch_id__in=report_batch_ids,
                test__created_by=trainer,
            ).count(),
            'quizzes_assigned': Quiz.objects.filter(
                created_by=trainer,
            ).filter(
                Q(assigned_batches__id__in=report_batch_ids) |
                Q(batch_id__in=report_batch_ids)
            ).distinct().count(),
            'materials_assigned': StudyMaterial.objects.filter(
                uploaded_by=trainer,
            ).filter(
                Q(batch_id__in=report_batch_ids) |
                Q(assignments__batch_id__in=report_batch_ids)
            ).distinct().count(),
        })
    sessions = list(CourseSession.objects.filter(batch=batch).select_related('completed_by').order_by('session_number')) if batch else []
    progress_by_session = {
        item.session_id: item for item in Student_Session_Progress.objects.filter(
            student=student, session__in=sessions
        ).select_related('session')
    } if student and sessions else {}
    legacy_by_session = {
        item.session_id: item for item in StudentSessionStatus.objects.filter(
            student=student, session__in=sessions
        )
    } if student and sessions else {}
    session_rows = []
    legacy_full_completion = bool(
        is_graduate_report and snapshot and completed_student.total_sessions_count
        and completed_student.completed_sessions_count >= completed_student.total_sessions_count
    )
    for session in sessions:
        progress = progress_by_session.get(session.id)
        legacy = legacy_by_session.get(session.id)
        # Reports follow the same completion source as the logsheet UI.
        # Progress rows and historical daily audits must not make a trainer
        # session appear completed before the trainer marks it.
        trainer_done = bool(session.staff_completed) or legacy_full_completion
        student_done = bool(progress and (progress.completed or progress.student_status == 'completed')) or bool(
            legacy and legacy.student_status == 'completed'
        ) or legacy_full_completion
        trainer_date = session.completed_date or (completed_student.completion_date if legacy_full_completion else None)
        student_date = (
            (progress.student_confirmed_at if progress else None) or
            (progress.completed_date if progress else None) or
            (legacy.student_confirmed_at if legacy else None) or
            (completed_student.completion_date if legacy_full_completion else None)
        )
        session_rows.append({
            'session_number': session.session_number,
            'title': session.title,
            'topics': session.topics or '',
            'trainer_completed': trainer_done,
            'trainer_completed_at': _report_display_date(trainer_date),
            'trainer_name': (
                f"{session.completed_by.first_name} {session.completed_by.last_name or ''}".strip()
                if session.completed_by else (
                    completed_student.faculty_name if completed_student else (
                        f"{batch.faculty.first_name} {batch.faculty.last_name or ''}".strip() if batch and batch.faculty else ''
                    )
                )
            ),
            'student_completed': student_done,
            'student_completed_at': _report_display_date(student_date),
        })

    material_rows = []
    if batch:
        material_qs = StudyMaterial.objects.filter(
            Q(batch=batch) | Q(assignments__batch=batch)
        ).select_related('uploaded_by').distinct().order_by('-uploaded_at')
        material_rows = [{
            'title': item.title,
            'uploaded_by': f"{item.uploaded_by.first_name} {item.uploaded_by.last_name or ''}".strip() if item.uploaded_by else '',
            'assigned_date': _report_display_date(
                item.assignments.filter(batch=batch).values_list('assigned_at', flat=True).first() or item.uploaded_at
            ),
        } for item in material_qs]

    quiz_rows = []
    test_rows = []
    fee_rows = []
    payment_history = []
    if student:
        quiz_qs = QuizAttempt.objects.filter(student=student, quiz__quiz_scope='staff_batch', is_completed=True).select_related('quiz').order_by('-submitted_at')
        if batch:
            quiz_qs = quiz_qs.filter(Q(quiz__batch=batch) | Q(quiz__assigned_batches=batch)).distinct()
        quiz_rows = [{
            'title': item.quiz.title if item.quiz else 'Quiz',
            'score': item.score or 0,
            'total_marks': item.quiz.total_marks if item.quiz else 0,
            'percentage': float(item.percentage or 0),
            'submitted_at': _report_display_date(item.submitted_at),
        } for item in quiz_qs]

        test_qs = TestResult.objects.filter(student=student).select_related('test').order_by('-submitted_at')
        if batch:
            test_qs = test_qs.filter(test__assignedtest__batch=batch).distinct()
        test_rows = [{
            'title': item.test.title if item.test else 'Assessment',
            'score': item.manual_mark if item.manual_mark is not None else item.score,
            'total_marks': item.max_marks if item.max_marks is not None else item.total_questions,
            'percentage': float(item.percentage or 0),
            'submitted_at': _report_display_date(item.submitted_at),
        } for item in test_qs]

        fee_qs = FeePayment.objects.filter(student=student).prefetch_related('transactions').order_by('created_at')
        if batch:
            fee_qs = fee_qs.filter(batch=batch)
        elif completed_student:
            fee_qs = fee_qs.filter(batch__batch_number=completed_student.batch_number)
        for fee in fee_qs:
            fee_rows.append({
                'total_fee': float(fee.total_fee or 0),
                'amount_paid': float(fee.amount_paid or 0),
                'balance': float(fee.balance or 0),
                'is_fully_paid': fee.is_fully_paid,
            })
            transactions = list(fee.transactions.filter(voided_at__isnull=True).order_by('paid_at', 'id'))
            recorded_amount = sum((tx.amount or Decimal('0')) for tx in transactions)
            legacy_amount = max(Decimal('0'), Decimal(str(fee.amount_paid or 0)) - recorded_amount)
            running_paid = Decimal('0')
            installments = []
            if legacy_amount:
                running_paid += legacy_amount
                installments.append({
                    'amount': float(legacy_amount),
                    'payment_mode': 'Recorded Payment',
                    'notes': 'Payment recorded before installment history was available.',
                    'paid_at': '',
                    'paid_at_sort': None,
                    'balance_after_payment': float(max(Decimal('0'), Decimal(str(fee.total_fee or 0)) - running_paid)),
                })
            for tx in transactions:
                amount = Decimal(str(tx.amount or 0))
                running_paid += amount
                installments.append({
                    'amount': float(amount),
                    'payment_mode': tx.payment_mode.replace('_', ' ').title(),
                    'notes': tx.notes or '',
                    'paid_at': _report_display_date(tx.paid_at),
                    'paid_at_sort': tx.paid_at,
                    'balance_after_payment': float(max(Decimal('0'), Decimal(str(fee.total_fee or 0)) - running_paid)),
                })
            for number, installment in enumerate(installments, start=1):
                installment['installment_number'] = number
                payment_history.append(installment)

    payment_history.sort(key=lambda item: item.get('paid_at_sort') or timezone.make_aware(datetime.min), reverse=True)
    for item in payment_history:
        item.pop('paid_at_sort', None)

    total_fee = sum(item['total_fee'] for item in fee_rows)
    amount_paid = sum(item['amount_paid'] for item in fee_rows)
    pending_balance = sum(item['balance'] for item in fee_rows)
    attendance_qs = StudentAttendance.objects.filter(student=student)
    if batch and batch.course_name_id:
        attendance_qs = attendance_qs.filter(batch__course_name_id=batch.course_name_id)
    elif batch:
        attendance_qs = attendance_qs.filter(batch=batch)
    attendance_qs = attendance_qs.order_by('-date', '-id')
    attendance = _attendance_day_summary(attendance_qs)
    attendance['records'] = [{
        'date': item.date.strftime('%d/%m/%Y') if item.date else '',
        'status': item.status,
    } for item in attendance_qs]

    canonical_batch_id = (
        batch.batch_code or batch.batch_number
        if batch else completed_student.batch_number
    )
    from .completion_fees import completion_fee_records
    payload = {
        'id': completed_student.id if completed_student else f'active-{batch.id}',
        'is_completed': is_completed,
        'student': {
            'name': f"{report_student.first_name} {report_student.last_name or ''}".strip(),
            'student_id': report_student.student_id,
            'email': report_student.email,
            'mobile_no': report_student.mobile_no,
            'date_of_birth': str(report_student.date_of_birth or ''),
            'gender': report_student.gender,
            'qualification': report_student.qualification,
            'branch': report_student.branch,
            'city': report_student.city,
        },
        'course_batch': {
            'course_name': (completed_student.course_name or completed_student.course) if completed_student else (batch.course_name.course_name if batch and batch.course_name else student.course),
            'batch_id': canonical_batch_id,
            'batch_start_date': str(completed_student.batch_start_date or '') if completed_student else str(batch.start_date or ''),
            'batch_end_date': str(completed_student.batch_end_date or '') if completed_student else str(batch.end_date or ''),
            'trainer_name': completed_student.faculty_name if completed_student else (f"{batch.faculty.first_name} {batch.faculty.last_name or ''}".strip() if batch and batch.faculty else ''),
            'completion_date': _report_display_date(completed_student.completion_date) if completed_student else '',
            'total_sessions_completed': (completed_student.completed_sessions_count or sum(1 for item in session_rows if item['student_completed'])) if completed_student else sum(1 for item in session_rows if item['student_completed']),
            'total_sessions': (completed_student.total_sessions_count or len(session_rows)) if completed_student else len(session_rows),
        },
        'sessions': session_rows,
        'trainer_content_summary': trainer_content_summary,
        'materials': material_rows,
        'quizzes': quiz_rows,
        'tests': test_rows,
        'attendance': attendance,
        'fees': {
            'total_course_fee': total_fee,
            'amount_paid': amount_paid,
            'pending_balance': pending_balance,
            'payment_history': payment_history,
            'records': completion_fee_records(student, batch, completed_student),
        },
    }
    if is_graduate_report and snapshot and completed_student.report_snapshot is None:
        created = CompletedStudent.objects.filter(pk=completed_student.pk, report_snapshot__isnull=True).update(
            report_snapshot=payload,
        )
        if not created:
            return CompletedStudent.objects.values_list('report_snapshot', flat=True).get(pk=completed_student.pk)
    return payload


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_completion_report(request):
    try:
        student = Students.objects.get(user=request.user)
    except Students.DoesNotExist:
        return Response({'error': 'Student account required.'}, status=403)

    reports = CompletedStudent.objects.filter(
        Q(original_student_id=str(student.id)) | Q(original_student_id=student.student_id)
    ).order_by('-completion_date')
    requested_id = request.query_params.get('report_id')
    if requested_id:
        reports = reports.filter(id=requested_id)
    report_list = [item for item in (_completion_report_payload(record) for record in reports) if item]

    # Reports are useful before graduation too.  Include every active course
    # batch that does not already have a completed-record counterpart.  The
    # active version is view-only; its PDF remains unavailable until complete.
    if not requested_id:
        completed_batch_keys = {
            str(value)
            for record in reports
            for value in (record.batch_id, record.batch_number)
            if value not in (None, '')
        }
        for batch in _student_enrolled_batches(student):
            if not batch:
                continue
            if str(batch.id) in completed_batch_keys or str(batch.batch_number) in completed_batch_keys:
                continue
            payload = _completion_report_payload(
                student=student,
                batch=batch,
                is_completed=False,
            )
            if payload:
                report_list.append(payload)
    return Response({'results': report_list})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def download_student_completion_report(request):
    try:
        student = Students.objects.get(user=request.user)
    except Students.DoesNotExist:
        return Response({'error': 'Student account required.'}, status=403)
    report_id = request.query_params.get('report_id')
    reports = CompletedStudent.objects.filter(
        Q(original_student_id=str(student.id)) | Q(original_student_id=student.student_id)
    ).order_by('-completion_date')
    if report_id:
        reports = reports.filter(id=report_id)
    completed_student = reports.first()
    if not completed_student:
        return Response({'error': 'No completion report is available yet.'}, status=404)
    response = _completion_report_pdf_response(completed_student)
    return _mobile_pdf_preview(response) if request.query_params.get('preview') == '1' else response


def _mobile_pdf_preview(response):
    """Render authorized PDF responses as images for Expo Go's in-app viewer."""
    if response.status_code != 200 or response.get('Content-Type') != 'application/pdf':
        return response
    import fitz

    with fitz.open(stream=response.content, filetype='pdf') as document:
        pages = []
        for page in document:
            image = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
            pages.append({
                'image': 'data:image/png;base64,' + base64.b64encode(image.tobytes('png')).decode('ascii'),
                'width': image.width,
                'height': image.height,
            })
    return Response({'pages': pages})

def _completion_report_pdf_response(s):
    """Generate the printable completion report for an already authorised record."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, Image as RLImage
        from reportlab.lib.enums import TA_CENTER
    except Exception as e:
        return Response({'error': str(e)}, status=500)

    # -- Filename: StudentName_CourseName_Completion_Report.pdf --------------
    BLANK = '\u2014'

    def display(value):
        if value is None or value == '':
            return BLANK
        return str(value)

    student_name = f"{display(s.first_name)} {s.last_name or ''}".strip()
    course_name  = display(s.course_name or s.course or 'Course').strip()

    def safe(t):
        return re.sub(r'[^\w\s-]', '', t).replace(' ', '_')

    filename = f"{safe(student_name)}_{safe(course_name)}_Completion_Report.pdf"
    print(f"[COMPLETION_REPORT] completed_student_id={s.id}")
    print(f"[COMPLETION_REPORT] student_name={student_name}")

    # -- Colours --------------------------------------------------------------
    NAVY  = colors.HexColor('#0f1b2d')
    AMBER = colors.HexColor('#f4a940')
    TEAL  = colors.HexColor('#2ec4b6')
    SAGE  = colors.HexColor('#4caf81')
    SLATE = colors.HexColor('#8099b3')
    LIGHT = colors.HexColor('#f8fafc')
    WHITE = colors.white

    # -- Document -------------------------------------------------------------
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20*mm, rightMargin=20*mm,
        topMargin=18*mm, bottomMargin=18*mm,
    )
    W = A4[0] - 40*mm

    # -- Styles ---------------------------------------------------------------
    title_style    = ParagraphStyle('T',  fontName='Helvetica-Bold',    fontSize=20, textColor=NAVY, alignment=TA_CENTER)
    subtitle_style = ParagraphStyle('S',  fontName='Helvetica',         fontSize=10, textColor=SLATE, alignment=TA_CENTER)
    section_style  = ParagraphStyle('Se', fontName='Helvetica-Bold',    fontSize=11, textColor=NAVY, spaceAfter=6, spaceBefore=4)
    label_style    = ParagraphStyle('L',  fontName='Helvetica-Bold',    fontSize=9,  textColor=SLATE)
    value_style    = ParagraphStyle('V',  fontName='Helvetica',         fontSize=10, textColor=NAVY)
    congrats_style = ParagraphStyle('C',  fontName='Helvetica-Bold',    fontSize=13, textColor=SAGE, alignment=TA_CENTER)
    note_style     = ParagraphStyle('N',  fontName='Helvetica',         fontSize=9,  textColor=SLATE, alignment=TA_CENTER)
    footer_style   = ParagraphStyle('F',  fontName='Helvetica-Oblique', fontSize=8,  textColor=SLATE, alignment=TA_CENTER)

    def row(label, value):
        return [Paragraph(label.upper(), label_style), Paragraph(display(value), value_style)]

    def make_table(data):
        t = Table(data, colWidths=[W * 0.32, W * 0.68])
        t.setStyle(TableStyle([
            ('BACKGROUND',    (0, 0), (0, -1), LIGHT),
            ('ROWBACKGROUNDS',(0, 0), (-1,-1), [WHITE, LIGHT]),
            ('GRID',          (0, 0), (-1,-1), 0.4, colors.HexColor('#e8e6e1')),
            ('TOPPADDING',    (0, 0), (-1,-1), 6),
            ('BOTTOMPADDING', (0, 0), (-1,-1), 6),
            ('LEFTPADDING',   (0, 0), (-1,-1), 10),
            ('RIGHTPADDING',  (0, 0), (-1,-1), 10),
        ]))
        return t

    story = []

    # -- Header banner --------------------------------------------------------
    logo_path = Path(settings.BASE_DIR) / 'connect' / 'assets' / 'iie-empowering-dreams.png'
    logo = RLImage(str(logo_path), width=36 * mm, height=24 * mm) if logo_path.exists() else Paragraph('IIE', title_style)
    ht = Table(
        [[logo,
          Paragraph('Course Completion Report', title_style)]],
        colWidths=[W * 0.32, W * 0.68]
    )
    ht.setStyle(TableStyle([
        ('TOPPADDING',    (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 10),
        ('LEFTPADDING',   (0,0), (-1,-1), 0),
        ('RIGHTPADDING',  (0,0), (-1,-1), 0),
        ('VALIGN',        (0,0), (-1,-1), 'MIDDLE'),
    ]))
    story.append(ht)
    story.append(Spacer(1, 10))

    # -- Congratulations strip ------------------------------------------------
    ct = Table([[Paragraph(f'Congratulations, {student_name}!', congrats_style)]], colWidths=[W])
    ct.setStyle(TableStyle([
        ('BACKGROUND',    (0,0), (-1,-1), colors.HexColor('#e8f8f0')),
        ('TOPPADDING',    (0,0), (-1,-1), 10),
        ('BOTTOMPADDING', (0,0), (-1,-1), 10),
        ('LEFTPADDING',   (0,0), (-1,-1), 14),
        ('RIGHTPADDING',  (0,0), (-1,-1), 14),
        ('BOX',           (0,0), (-1,-1), 1, SAGE),
    ]))
    story += [ct, Spacer(1, 4),
              Paragraph('This report confirms successful completion of the course programme.', note_style),
              Spacer(1, 12)]

    # -- Student Information --------------------------------------------------
    story.append(Paragraph('Student Information', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=AMBER, spaceAfter=6))
    story.append(make_table([
        row('Student Name',  student_name),
        row('Student ID',    s.student_id),
        row('Email',         s.email),
        row('Mobile',        s.mobile_no),
        row('Gender',        s.gender),
        row('Date of Birth', s.date_of_birth),
        row('City / State',  f"{display(s.city)} / {display(s.state)}"),
        row('Qualification', s.qualification),
        row('Branch',        s.branch),
    ]))
    story.append(Spacer(1, 14))

    # -- Course & Batch Details -----------------------------------------------
    c_sess = s.completed_sessions_count or 0
    t_sess = s.total_sessions_count or 0
    sess_text = f"{c_sess} / {t_sess}" + (f"  ({round(c_sess/t_sess*100)}%)" if t_sess else '')
    report_batch = _completed_report_batch(s)
    canonical_batch_id = (report_batch.batch_code or report_batch.batch_number) if report_batch else s.batch_number

    story.append(Paragraph('Course & Batch Details', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=TEAL, spaceAfter=6))
    story.append(make_table([
        row('Course',          course_name),
        row('Batch ID',        canonical_batch_id),
        row('Batch Start',     s.batch_start_date),
        row('Batch End',       s.batch_end_date),
        row('Sessions Done',   sess_text),
        row('Trainer',         s.faculty_name),
        row('Completion Date', s.completion_date),
    ]))
    story.append(Spacer(1, 18))

    story.append(Paragraph('Performance Summary', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=SAGE, spaceAfter=6))
    story.append(make_table([
        row('Sessions Completed',      sess_text),
        row('Attendance Percentage',   f"{display(s.attendance_percentage)}%"),
        row('Average Test Score',      f"{display(s.average_test_score)}%"),
    ]))
    story.append(Spacer(1, 18))

    # The detailed sections below are shared with the student's in-app report.
    # Keeping this PDF on the same payload means staff and students always see
    # the same completion history.
    report = _completion_report_payload(s)
    compact_header = ParagraphStyle('TH', parent=value_style, fontName='Helvetica-Bold', fontSize=7.5, textColor=WHITE)
    compact_cell = ParagraphStyle('TC', parent=value_style, fontSize=7.5, leading=9)

    def report_table(headers, rows, widths):
        table_data = [[Paragraph(escape(str(head)), compact_header) for head in headers]]
        for values in rows:
            table_data.append([
                Paragraph(escape(display(value)).replace('\n', '<br/>'), compact_cell)
                for value in values
            ])
        table = Table(table_data, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), NAVY),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#e8e6e1')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [WHITE, LIGHT]),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ]))
        return table

    story.append(Paragraph('Session Completion Logsheet', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=TEAL, spaceAfter=6))
    session_rows = report['sessions'] or [['-', 'No archived session records are available for this earlier completion.', '-', '-', '-']]
    story.append(report_table(
        ['#', 'Session', 'Trainer completed', 'Student completed', 'Completion dates'],
        [
            [
                row_data.get('session_number', '-'),
                row_data.get('title', '-'),
                'Yes' if row_data.get('trainer_completed') else 'No',
                'Yes' if row_data.get('student_completed') else 'No',
                f"Trainer: {row_data.get('trainer_completed_at') or '-'}\nStudent: {row_data.get('student_completed_at') or '-'}",
            ] if isinstance(row_data, dict) else row_data
            for row_data in session_rows
        ],
        [W * .06, W * .32, W * .18, W * .18, W * .26],
    ))
    story.append(Spacer(1, 14))

    story.append(Paragraph('Attendance Details', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=TEAL, spaceAfter=6))
    attendance = report['attendance']
    story.append(make_table([
        row('Days Marked', attendance['total_attendance']),
        row('Present Days', attendance['present_count']),
        row('Absent Days', attendance['absent_count']),
        row('Attendance Percentage', f"{attendance['attendance_percentage']}%"),
    ]))
    if attendance['records']:
        story.append(Spacer(1, 8))
        story.append(report_table(
            ['Date', 'Status'],
            [[item['date'], item['status']] for item in attendance['records']],
            [W * .5, W * .5],
        ))
    story.append(Spacer(1, 14))

    story.append(Paragraph('Learning Materials', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=AMBER, spaceAfter=6))
    materials = report['materials'] or [{'title': 'No materials recorded', 'uploaded_by': '-', 'assigned_date': '-'}]
    story.append(report_table(
        ['Material', 'Uploaded by', 'Assigned date'],
        [[item['title'], item['uploaded_by'], item['assigned_date']] for item in materials],
        [W * .52, W * .26, W * .22],
    ))
    story.append(Spacer(1, 14))

    story.append(Paragraph('Quiz and Assessment Results', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=SAGE, spaceAfter=6))
    result_rows = [
        ['Quiz', item['title'], f"{item['score']}/{item['total_marks']}", f"{item['percentage']}%", item['submitted_at']]
        for item in report['quizzes']
    ] + [
        ['Test', item['title'], f"{item['score']}/{item['total_marks']}", f"{item['percentage']}%", item['submitted_at']]
        for item in report['tests']
    ]
    if not result_rows:
        result_rows = [['-', 'No quiz or test attempts recorded', '-', '-', '-']]
    story.append(report_table(['Type', 'Title', 'Score', 'Result', 'Date'], result_rows, [W * .12, W * .43, W * .15, W * .15, W * .15]))
    story.append(Spacer(1, 14))

    story.append(Paragraph('Fee Details', section_style))
    story.append(HRFlowable(width=W, thickness=2, color=AMBER, spaceAfter=6))
    fee = report['fees']
    story.append(make_table([
        row('Total Course Fee', f"Rs. {fee['total_course_fee']:,.2f}"),
        row('Amount Paid', f"Rs. {fee['amount_paid']:,.2f}"),
        row('Pending Balance', f"Rs. {fee['pending_balance']:,.2f}"),
    ]))
    for record in fee.get('records', []):
        story.append(Spacer(1, 10))
        story.append(Paragraph(escape(f"{record['course_name']} - {record['batch_code']}"), section_style))
        money = lambda amount: 'Not recorded' if amount is None else f'Rs. {amount:,.2f}'
        story.append(make_table([
            row('Course Fee Before Discount', money(record['course_fee'])),
            row('Discount Amount', money(record['discount_amount'])),
            row('Fee After Discount', money(record['actual_fee'])),
            row('Registration Fee', money(record['registration_amount'])),
            row('Registration Date (Student Added)', record['registration_date'] or 'Not recorded'),
            row('Fee After Registration', money(record['payable_fee'])),
            row('Payment Plan', record['payment_plan_label']),
        ]))
    if fee['payment_history']:
        story.append(Spacer(1, 8))
        story.append(report_table(
            ['#', 'Payment date', 'Method', 'Amount paid', 'Balance', 'Notes'],
            [[
                index + 1, item['paid_at'] or 'Not recorded', item['payment_mode'],
                f"Rs. {item['amount']:,.2f}", f"Rs. {item.get('balance_after_payment', 0):,.2f}", item['notes'] or '-'
            ] for index, item in enumerate(fee['payment_history'])],
            [W * .06, W * .16, W * .15, W * .16, W * .16, W * .31],
        ))
    story.append(Spacer(1, 18))

    # -- Footer ---------------------------------------------------------------
    story.append(HRFlowable(width=W, thickness=1, color=SLATE, spaceAfter=6))
    story.append(Paragraph(
        'This is an auto-generated report from IIE Pulse. For queries contact administration.',
        footer_style
    ))

    # -- Build & return -------------------------------------------------------
    doc.build(story)
    buf.seek(0)

    pdf = buf.getvalue()
    print(f"[COMPLETION_REPORT] generated_pdf_size={len(pdf)}")

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Content-Length'] = str(len(pdf))
    return response


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def download_completion_report(request, student_id):
    """Staff graduate report. Student access uses the dedicated own-report URL."""
    try:
        completed_student = CompletedStudent.objects.get(id=student_id)
    except CompletedStudent.DoesNotExist:
        return Response({'error': f'Student {student_id} not found'}, status=404)
    student = Students.objects.filter(user=request.user).first()
    if student and not (
        str(completed_student.original_student_id) in {str(student.id), str(student.student_id)}
    ):
        return Response({'error': 'You can only download your own completion report.'}, status=403)
    return _completion_report_pdf_response(completed_student)


def _completion_certificate_response(request, completed_student):
    """Render an already-authorized completed student's certificate PDF."""
    try:
        from PyPDF2 import PdfReader, PdfWriter
        import fitz
        from reportlab.lib import colors
        from reportlab.lib.utils import ImageReader
        from reportlab.graphics import renderPDF
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        from reportlab.pdfbase.pdfmetrics import stringWidth
        from reportlab.pdfgen import canvas
        from reportlab.platypus import Paragraph
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_CENTER
    except Exception as exc:
        return Response({'error': str(exc)}, status=500)

    batch = _completed_report_batch(completed_student)
    end_date = (batch.end_date if batch else None) or completed_student.batch_end_date
    start_date = (batch.start_date if batch else None) or completed_student.batch_start_date
    if not end_date or not start_date:
        return Response({'error': 'The completed batch dates are unavailable for this certificate.'}, status=400)

    def _name_with_initial(first_name, last_name):
        first = str(first_name or '').strip()
        last = str(last_name or '').strip()
        if not last:
            return first or 'Student'
        initial = last[0].upper()
        return f'{first} {initial}.'

    from .certificate_duration import certificate_duration
    try:
        _, total_hours = certificate_duration(completed_student, batch)
    except ValueError as exc:
        return Response({'error': str(exc)}, status=409)
    hours_text = format(total_hours.normalize(), 'f')
    student_name = _name_with_initial(completed_student.first_name, completed_student.last_name)
    from .certificate_duration import certificate_course_parts
    course_title, course_name = certificate_course_parts(completed_student, batch)
    mentor_name = (completed_student.faculty_name or '').strip()
    if not mentor_name and batch and batch.faculty:
        mentor_name = f'{batch.faculty.first_name} {batch.faculty.last_name or ""}'.strip()
    mentor_name = ' '.join(part.capitalize() for part in mentor_name.split())
    certificate_mentor = completed_student.graduated_from_trainer or (batch.faculty if batch else None)
    if certificate_mentor:
        mentor_name = ' '.join(part.capitalize() for part in f'{certificate_mentor.first_name} {certificate_mentor.last_name or ""}'.split())
    issued_date = end_date + timedelta(days=10)
    original_student_key = str(completed_student.original_student_id or '').strip()
    original_student_query = (
        Q(student_id=original_student_key) |
        Q(student_id=completed_student.student_id)
    )
    if original_student_key.isdigit():
        original_student_query |= Q(id=int(original_student_key))
    original_student = Students.objects.filter(original_student_query).first()
    training_mode = 'Online' if getattr(original_student, 'student_mode', '') == 'online' else 'Classroom'
    safe_name = re.sub(r'[^\w\s-]', '', student_name).strip().replace(' ', '_') or 'Student'
    template_path = Path(__file__).resolve().parent / 'assets' / 'student_completion_certificate_template.pdf'
    if not template_path.exists():
        return Response({'error': 'Certificate template is unavailable. Please contact support.'}, status=500)

    try:
        base_pdf = PdfReader(io.BytesIO(template_path.read_bytes()))
        template_page = base_pdf.pages[0]
        page_width = float(template_page.mediabox.width)
        page_height = float(template_page.mediabox.height)
        with fitz.open(stream=template_path.read_bytes(), filetype='pdf') as artwork:
            background = artwork[0].get_pixmap(alpha=False)
        overlay_buffer = io.BytesIO()
        overlay = canvas.Canvas(overlay_buffer, pagesize=(page_width, page_height))
        navy = colors.HexColor('#071640')

        # The original logo is baked into the template artwork. Use a crop of
        # that same logo so its colors and transparent-looking background match.
        logo_path = Path(__file__).resolve().parent / 'assets' / 'certificate-header-logo.png'
        if logo_path.exists():
            overlay.setFillColor(colors.HexColor('#fbfcff'))
            overlay.rect(84, page_height - 122, 138, 90, fill=1, stroke=0)
            overlay.drawImage(ImageReader(str(logo_path)), 106, page_height - 103, width=86, height=58, preserveAspectRatio=True, anchor='c')

        def draw_centered_fit(text, x, y, width, *, size, font='Helvetica-Bold', color=navy):
            value = str(text or '-')
            font_size = size
            while font_size > 8 and stringWidth(value, font, font_size) > width - 4:
                font_size -= 0.5
            overlay.setFillColor(color)
            overlay.setFont(font, font_size)
            overlay.drawCentredString(x + width / 2, y, value)

        def cover_template_text(x, y, width, height):
            # Rebuild the artwork behind baked-in sample text from each row's
            # actual edge pixels, so replacement text has no visible white box.
            def edge_color(sample_x, sample_y):
                pixel_x = min(max(round(sample_x), 0), background.width - 1)
                pixel_y = min(max(round(page_height - sample_y), 0), background.height - 1)
                index = pixel_y * background.stride + pixel_x * background.n
                return background.samples[index:index + 3]

            for row in range(0, int(height), 3):
                left = edge_color(x - 3, y + row)
                right = edge_color(x + width + 3, y + row)
                for column in range(0, int(width), 3):
                    horizontal = column / max(width - 1, 1)
                    rgb = [(a + (b - a) * horizontal) / 255 for a, b in zip(left, right)]
                    overlay.setFillColor(colors.Color(*rgb))
                    overlay.rect(x + column, y + row, 3.1, 3.1, fill=1, stroke=0)

        # This template is a designed image rather than a fillable PDF. The
        # rectangles below cover its sample data only; all artwork stays intact.
        cover_template_text(205, 340, 420, 34)
        cover_template_text(220, 286, 400, 54)
        cover_template_text(200, 253, 425, 33)
        draw_centered_fit('This certificate is proudly presented to', 205, 350, 420, size=15)
        draw_centered_fit(student_name, 220, 307, 400, size=33, font='Helvetica-BoldOblique')
        draw_centered_fit('In recognition of outstanding performance,', 200, 277, 425, size=13)
        draw_centered_fit('dedication, commitment and exceptional excellence in', 200, 263, 425, size=13)

        # Keep the title above the course, fitting both within the original banner.
        overlay.setFillColor(colors.HexColor('#1713a9'))
        overlay.roundRect(200, 204, 408, 48, 24, fill=1, stroke=0)
        scale = 1.0
        while True:
            course_style = ParagraphStyle('CertificateCourse', fontName='Helvetica-Bold', fontSize=(12 if course_title else 25) * scale,
                                          leading=(14 if course_title else 28) * scale, alignment=TA_CENTER, textColor=colors.white)
            course_paragraph = Paragraph(escape(course_name), course_style)
            _, course_height = course_paragraph.wrap(380, 40)
            title_paragraph = None
            title_height = 0
            gap = 3 if course_title else 0
            if course_title:
                title_style = ParagraphStyle('CertificateTitle', fontName='Helvetica-Bold', fontSize=18 * scale,
                                             leading=20 * scale, alignment=TA_CENTER, textColor=colors.white)
                title_paragraph = Paragraph(escape(course_title), title_style)
                _, title_height = title_paragraph.wrap(380, 40)
            if title_height + gap + course_height <= 40:
                break
            scale *= .9
        banner_bottom = 204 + (48 - title_height - gap - course_height) / 2
        course_paragraph.drawOn(overlay, 214, banner_bottom)
        if title_paragraph:
            title_paragraph.drawOn(overlay, 214, banner_bottom + course_height + gap)

        # Move the three right-side facts together, including their icons.
        cover_template_text(650, 267, 170, 163)
        draw_centered_fit(f'{hours_text} Hours', 698, 327, 120, size=12)
        draw_centered_fit(training_mode, 698, 284, 120, size=11)
        overlay.setStrokeColor(navy)
        overlay.setLineWidth(1.5)
        overlay.roundRect(659, 363, 23, 22, 3, fill=0, stroke=1)
        overlay.line(659, 378, 682, 378)
        overlay.line(665, 388, 665, 382)
        overlay.line(676, 388, 676, 382)
        overlay.circle(666, 372, 1, fill=1, stroke=0)
        overlay.circle(675, 372, 1, fill=1, stroke=0)
        overlay.circle(670, 330, 10, fill=0, stroke=1)
        overlay.line(670, 330, 670, 336)
        overlay.line(670, 330, 675, 327)
        overlay.roundRect(659, 286, 22, 16, 2, fill=0, stroke=1)
        overlay.line(656, 283, 684, 283)
        overlay.setFillColor(navy)
        draw_centered_fit(
            f'{start_date:%d %b %Y} - {end_date:%d %b %Y}',
            688, 370, 135, size=10,
        )

        # Replace the template's sample badge with the student's actual ID.
        overlay.setFillColor(colors.HexColor('#10165f'))
        overlay.setStrokeColor(colors.HexColor('#e5b52d'))
        overlay.setLineWidth(1.4)
        overlay.roundRect(23, 38, 171, 42, 13, fill=1, stroke=1)
        overlay.setFillColor(colors.white)
        overlay.setFont('Helvetica-Bold', 8)
        overlay.drawString(53, 64, 'Student ID')
        draw_centered_fit(completed_student.student_id, 45, 48, 132, size=9, color=colors.white)

        # Replace the template's sample program-manager details with the
        # mentor who completed this student's batch.
        overlay.setFillColor(colors.HexColor('#fbfcff'))
        overlay.rect(195, 56, 155, 92, fill=1, stroke=0)
        overlay.setLineWidth(1.5)
        overlay.setStrokeColor(colors.HexColor('#08b9eb'))
        overlay.line(203, 84, 251, 84)
        overlay.setStrokeColor(colors.HexColor('#e411bd'))
        overlay.line(251, 84, 301, 84)
        overlay.setStrokeColor(colors.HexColor('#e1b42b'))
        overlay.line(301, 84, 342, 84)
        signature_drawn = False
        if certificate_mentor and certificate_mentor.signature:
            try:
                with certificate_mentor.signature.open('rb') as signature_file:
                    signature_image = ImageReader(signature_file)
                    overlay.drawImage(signature_image, 211, 94, width=126, height=52, preserveAspectRatio=True, anchor='c', mask='auto')
                signature_drawn = True
            except (OSError, ValueError):
                pass
        if not signature_drawn:
            draw_centered_fit(mentor_name or 'Mentor', 195, 106, 155, size=14, font='Helvetica-Oblique')
        draw_centered_fit('Mentor Signature', 195, 63, 155, size=10)

        # The director signature is supplied as a project asset. The title
        # and decorative underline from the template remain unchanged.
        director_signature_path = Path(__file__).resolve().parent / 'assets' / 'director_signature.png'
        if director_signature_path.exists():
            overlay.setFillColor(colors.HexColor('#fbfcff'))
            overlay.rect(500, 45, 180, 103, fill=1, stroke=0)
            overlay.setStrokeColor(colors.HexColor('#08b9eb'))
            overlay.line(523, 84, 572, 84)
            overlay.setStrokeColor(colors.HexColor('#e411bd'))
            overlay.line(572, 84, 622, 84)
            overlay.setStrokeColor(colors.HexColor('#e1b42b'))
            overlay.line(622, 84, 665, 84)
            overlay.drawImage(
                ImageReader(str(director_signature_path)),
                527,
                102,
                width=135,
                height=35,
                preserveAspectRatio=True,
                anchor='c',
                mask='auto',
            )
            draw_centered_fit('Director', 520, 65, 150, size=11)
            draw_centered_fit('Indra Institute of Education', 520, 50, 150, size=10)

        # The QR code always opens the public certificate screen, where the
        # learner enters their Student ID before the published PDF is shown.
        certificate_url = f'{get_portal_url(request).rstrip("/")}/certificate'
        overlay.setFillColor(colors.HexColor('#fbfcff'))
        overlay.rect(690, 135, 105, 140, fill=1, stroke=0)
        qr_code = QrCodeWidget(certificate_url)
        left, bottom, right, top = qr_code.getBounds()
        scale = 74 / max(right - left, top - bottom)
        qr_drawing = Drawing(74, 74, transform=[scale, 0, 0, scale, 0, 0])
        qr_drawing.add(qr_code)
        renderPDF.draw(qr_drawing, overlay, 706, 170)
        draw_centered_fit('Scan to verify', 699, 149, 88, size=8)
        overlay.save()

        overlay_buffer.seek(0)
        overlay_page = PdfReader(overlay_buffer).pages[0]
        page = base_pdf.pages[0]
        page.merge_page(overlay_page)
        # The source PDF has plain white export margins above and below its artwork.
        page.cropbox.lower_left = (0, 17)
        page.cropbox.upper_right = (page_width, page_height - 17)
        output = io.BytesIO()
        writer = PdfWriter()
        writer.add_page(page)
        writer.write(output)
        output.seek(0)
    except Exception:
        logger.exception('Certificate generation failed for completed student %s', completed_student.id)
        return Response({'error': 'Unable to generate the certificate right now.'}, status=500)

    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    disposition = 'attachment' if request.query_params.get('download') == '1' else 'inline'
    response['Content-Disposition'] = f'{disposition}; filename="{safe_name}_Course_Completion_Certificate.pdf"'
    return response


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def generate_completion_certificate(request, student_id):
    """Generate a certificate and publish it when an administrator approves it."""
    try:
        completed_student = CompletedStudent.objects.get(id=student_id, completion_type='full')
    except CompletedStudent.DoesNotExist:
        return Response({'error': f'Student {student_id} not found'}, status=404)

    student = Students.objects.filter(user=request.user).first()
    if student:
        owns_certificate = str(completed_student.original_student_id) in {
            str(student.id), str(student.student_id),
        } or str(completed_student.student_id) == str(student.student_id)
        if not owns_certificate:
            return Response({'error': 'You can only view your own certificate.'}, status=403)
        if not completed_student.certificate_generated_at:
            return Response({'error': 'Your certificate will be available after it is generated by an administrator.'}, status=404)
    elif not (request.user.is_staff or request.user.is_superuser):
        counselor = Employee.objects.filter(user=request.user, designation__iexact='counselor').first()
        if (not counselor or not completed_student.certificate_generated_at
                or not str(counselor.branch or '').strip()
                or str(counselor.branch).strip().lower() != str(completed_student.branch or '').strip().lower()):
            return Response({'error': 'Only issued certificates from your branch can be viewed.'}, status=403)
    response = _completion_certificate_response(request, completed_student)
    return _mobile_pdf_preview(response) if request.query_params.get('preview') == '1' else response


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def request_completion_certificate(request, student_id):
    try:
        completed_student = CompletedStudent.objects.select_for_update().get(
            id=student_id,
            completion_type='full',
        )
    except CompletedStudent.DoesNotExist:
        return Response({'error': 'Completed student not found.'}, status=404)

    counselor = Employee.objects.filter(user=request.user).first()
    if not counselor or str(counselor.designation or '').strip().lower() != 'counselor':
        return Response({'error': 'Only the assigned branch counsellor can request this certificate.'}, status=403)
    if str(counselor.branch or '').strip().lower() != str(completed_student.branch or '').strip().lower():
        return Response({'error': 'This student is outside your branch.'}, status=403)
    if completed_student.counselor_handoff_required and not completed_student.counselor_handoff_at and not completed_student.certificate_generated_at:
        return Response({'error': 'The trainer must complete this student from My Graduates before a certificate can be requested.'}, status=409)
    required_checks = ('payments_completed', 'sessions_completed', 'assessments_completed')
    if any(request.data.get(key) is not True for key in required_checks):
        return Response({'error': 'Confirm all payment, session, and assessment checks before sending the request.'}, status=400)

    certificate_request, created = CertificateGenerationRequest.objects.get_or_create(
        completed_student=completed_student,
        defaults={
            'counselor': counselor,
            'requested_by': request.user,
            'payments_completed': True,
            'sessions_completed': True,
            'assessments_completed': True,
        },
    )
    if not created:
        if certificate_request.processed_at:
            certificate_request.processed_at = None
            certificate_request.processed_by = None
        certificate_request.counselor = counselor
        certificate_request.requested_by = request.user
        certificate_request.payments_completed = True
        certificate_request.sessions_completed = True
        certificate_request.assessments_completed = True
        certificate_request.requested_at = timezone.now()
        certificate_request.save()

    for admin_user in User.objects.filter(Q(is_staff=True) | Q(is_superuser=True), is_active=True).distinct():
        _queue_user_notification(
            admin_user,
            request.user,
            'certificate_request',
            'Certificate Request',
            f'{completed_student.first_name} {completed_student.last_name or ""} is ready for certificate review.',
            True,
            False,
        )

    return Response({
        'success': True,
        'message': 'Certificate request sent to admin.',
        'certificate_request': {
            'id': certificate_request.id,
            'requested_at': certificate_request.requested_at,
            'processed_at': certificate_request.processed_at,
            'counselor_name': counselor.first_name,
        },
    }, status=201)


@api_view(['POST'])
@permission_classes([IsAdminUser])
@transaction.atomic
def publish_completion_certificate(request, student_id):
    """Publish a certificate only after an admin confirms all completion checks."""
    try:
        completed_student = CompletedStudent.objects.select_for_update().get(id=student_id, completion_type='full')
    except CompletedStudent.DoesNotExist:
        return Response({'error': f'Student {student_id} not found'}, status=404)

    certificate_request = CertificateGenerationRequest.objects.select_for_update().filter(
        completed_student=completed_student,
    ).first()
    if not certificate_request:
        return Response({'error': 'A counsellor must send a certificate request before it can be issued.'}, status=400)

    required_checks = ('payments_completed', 'sessions_completed', 'assessments_completed')
    missing = [key for key in required_checks if getattr(certificate_request, key) is not True]
    if missing:
        return Response({'error': 'Confirm all payment, session, and assessment checks before generating the certificate.'}, status=400)

    if completed_student.incompletion_reports.filter(replied_at__isnull=True).exists():
        return Response({'error': 'The assigned counselor must reply to all open incompletion reports before issuing the certificate.'}, status=400)

    newly_generated = not completed_student.certificate_generated_at
    if completed_student.counselor_handoff_required and not completed_student.counselor_handoff_at and newly_generated:
        return Response({'error': 'The trainer must complete the graduate handoff before certificate generation.'}, status=409)
    from .certificate_duration import certificate_duration
    try:
        duration, total_hours = certificate_duration(completed_student, _completed_report_batch(completed_student))
    except ValueError as exc:
        return Response({'error': str(exc)}, status=409)
    if completed_student.certificate_total_hours is None:
        completed_student.certificate_course_duration = duration
        completed_student.certificate_total_hours = total_hours
        completed_student.save(update_fields=['certificate_course_duration', 'certificate_total_hours'])
    if completed_student.certificate_course_label is None:
        from .certificate_duration import certificate_course_label
        completed_student.certificate_course_label = certificate_course_label(completed_student, _completed_report_batch(completed_student))
        completed_student.save(update_fields=['certificate_course_label'])
    certificate_request.processed_at = timezone.now()
    certificate_request.processed_by = request.user
    certificate_request.save(update_fields=['processed_at', 'processed_by'])
    if newly_generated:
        completed_student.certificate_generated_at = timezone.now()
        completed_student.save(update_fields=['certificate_generated_at'])
        certificate_request.processed_at = completed_student.certificate_generated_at
        certificate_request.processed_by = request.user
        certificate_request.save(update_fields=['processed_at', 'processed_by'])
        student_match = Q(student_id=completed_student.student_id) | Q(student_id=completed_student.original_student_id)
        if completed_student.original_student_id.isdigit():
            student_match |= Q(id=int(completed_student.original_student_id))
        recipients = Students.objects.filter(student_match).exclude(user__isnull=True).values_list('user_id', flat=True)
        queue_student_push(
            recipients, 'Your certificate is ready',
            'Congratulations! Your course completion certificate is ready to view.',
            '/course-documents', {'mode': 'certificates'},
        )

    return Response({
        'success': True,
        'message': 'Certificate generated successfully.',
        'certificate_generated_at': completed_student.certificate_generated_at,
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def public_certificate_lookup(request, student_id):
    """Public verification view for certificates explicitly generated by admin."""
    normalized_id = str(student_id or '').strip()
    if not normalized_id:
        return Response({'error': 'Enter a valid student ID.'}, status=400)
    completed_student = CompletedStudent.objects.filter(
        completion_type='full',
        certificate_generated_at__isnull=False,
        student_id__iexact=normalized_id,
    ).first()
    if not completed_student:
        return Response({'error': 'No generated certificate was found for this Student ID.'}, status=404)
    return _completion_certificate_response(request, completed_student)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_certificates(request):
    """Return only the logged-in student's certificates published by admin."""
    student = Students.objects.filter(user=request.user).first()
    if not student:
        return Response({'error': 'Student account required.'}, status=403)

    certificates = CompletedStudent.objects.filter(
        completion_type='full',
        certificate_generated_at__isnull=False,
    ).filter(
        Q(original_student_id__in=[str(student.id), str(student.student_id)]) |
        Q(student_id=student.student_id)
    ).order_by('-certificate_generated_at')
    return Response({
        'results': [{
            'id': item.id,
            'student_id': item.student_id,
            'student_name': item.full_name,
            'course_name': item.course_name or item.course,
            'batch_id': item.batch_number,
            'completion_date': item.completion_date,
            'generated_at': item.certificate_generated_at,
        } for item in certificates],
    })


@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def update_announcement(request, pk):
    try:
        announcement = Announcement.objects.get(id=pk)
        serializer = AnnouncementSerializer(announcement, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    except Announcement.DoesNotExist:
        return Response({'error': 'Announcement not found'}, status=404)


@api_view(['PUT', 'PATCH'])
@permission_classes([IsAuthenticated])
def update_question(request, question_id):
    try:
        question = Question.objects.get(id=question_id)
        data = request.data
        
        question.question_text = data.get('question_text', question.question_text)
        question.option1 = data.get('option1', question.option1)
        question.option2 = data.get('option2', question.option2)
        question.option3 = data.get('option3', question.option3)
        question.option4 = data.get('option4', question.option4)
        question.correct_answer = data.get('correct_answer', question.correct_answer)
        question.save()
        
        return Response({'message': 'Question updated successfully'})
    except Question.DoesNotExist:
        return Response({'error': 'Question not found'}, status=404)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_question(request, question_id):
    try:
        question = Question.objects.get(id=question_id)
        question.delete()
        return Response({'message': 'Question deleted successfully'})
    except Question.DoesNotExist:
        return Response({'error': 'Question not found'}, status=404)




@api_view(['POST'])
@permission_classes([AllowAny])
def forgot_password(request):
    email = request.data.get('email', '').strip().lower()

    if not email:
        return Response({'error': 'Email is required'}, status=400)

    student = Students.objects.filter(
        Q(email__iexact=email) | Q(user__email__iexact=email) | Q(user__username__iexact=email),
        user__isnull=False,
    ).select_related('user').first()

    employee = None
    public_user = None
    account_type = 'student'
    user = student.user if student else None

    if not user:
        employee = Employee.objects.filter(
            Q(email__iexact=email) | Q(user__email__iexact=email) | Q(user__username__iexact=email)
        ).select_related('user').first()
        if employee:
            account_type = 'employee'
            user = employee.user

    if not user:
        user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
        if user:
            account_type = 'user'

    if not user:
        public_user = PublicUser.objects.filter(
            Q(email__iexact=email) | Q(username__iexact=email)
        ).first()
        if public_user:
            account_type = 'public'

    if not user and not public_user:
        logger.info('Password reset requested for unknown email: %s', email)
        return Response({'error': 'No account found with this email'}, status=404)

    otp = str(random.randint(100000, 999999))
    recipient_name = (
        (student.first_name if student else '') or
        (employee.first_name if employee else '') or
        (public_user.name if public_user else '') or
        (user.first_name if user else '') or
        (user.username if user else '') or
        email
    )

    try:
        portal_url = get_portal_url(request)
        message = f"""Dear {recipient_name},

Your OTP for password reset is:

    {otp}

This OTP is valid for 10 minutes.

If you did not request this, please ignore this email.

Best regards,
IIE Pulse Team
{portal_url}
"""
        delivery = send_configured_email(
            to_email=email,
            subject='IIE Pulse - Password Reset OTP',
            html_content=f"<pre style=\"font-family: Arial, sans-serif; white-space: pre-wrap;\">{escape(message)}</pre>",
            text_content=message,
        )
    except RuntimeError as exc:
        logger.error('Password reset email configuration error for %s: %s', email, exc)
        return Response({'error': 'Password reset email is not configured. Please contact support.'}, status=503)
    except requests.RequestException:
        logger.exception('Password reset email provider request failed for %s', email)
        return Response({'error': 'Unable to send OTP right now. Please try again later.'}, status=502)
    except Exception:
        logger.exception('Unexpected password reset email failure for %s', email)
        return Response({'error': 'Unable to send OTP right now. Please try again later.'}, status=502)

    caches['password_reset'].set(f'password_reset_otp_{email}', {
        'otp': otp,
        'account_type': account_type,
        'account_id': public_user.id if public_user else user.id,
        # Retain this for reset OTPs issued by earlier releases.
        'user_id': user.id if user else None,
    }, timeout=600)
    logger.info(
        'Password reset OTP accepted by provider for account_type=%s email=%s delivery=%s',
        account_type,
        email,
        delivery.get('messageId') if isinstance(delivery, dict) else 'accepted',
    )
    return Response({'message': 'OTP sent successfully'})


@api_view(['POST'])
@permission_classes([AllowAny])
def reset_password(request):
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    email = request.data.get('email', '').strip().lower()
    otp = request.data.get('otp', '').strip()
    new_password = request.data.get('new_password', '').strip()

    if not all([email, otp, new_password]):
        return Response({'error': 'All fields are required'}, status=400)

    cached_state = caches['password_reset'].get(f'password_reset_otp_{email}')

    if not cached_state:
        logger.info('Password reset attempted with expired/missing OTP for %s', email)
        return Response({'error': 'OTP has expired. Please request a new one'}, status=400)
    if cached_state.get('otp') != otp:
        logger.info('Password reset attempted with invalid OTP for %s', email)
        return Response({'error': 'Invalid OTP'}, status=400)

    account_type = cached_state.get('account_type', 'student')
    account_id = cached_state.get('account_id') or cached_state.get('user_id')
    user = None
    public_user = None

    if account_type == 'public':
        public_user = PublicUser.objects.filter(
            id=account_id,
        ).filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
        if not public_user:
            caches['password_reset'].delete(f'password_reset_otp_{email}')
            return Response({'error': 'Public user account not found for this reset request'}, status=404)
    else:
        user = User.objects.filter(id=account_id).first()
        if not user:
            caches['password_reset'].delete(f'password_reset_otp_{email}')
            logger.warning('Password reset OTP state referenced missing user for %s', email)
            return Response({'error': 'User not found'}, status=404)

        if account_type == 'student':
            account_matches = Students.objects.filter(
                Q(email__iexact=email) | Q(user__email__iexact=email) | Q(user__username__iexact=email),
                user=user,
            ).exists()
        elif account_type == 'employee':
            account_matches = Employee.objects.filter(
                Q(email__iexact=email) | Q(user__email__iexact=email) | Q(user__username__iexact=email),
                user=user,
            ).exists()
        else:
            account_matches = bool(
                (user.email or '').lower() == email or (user.username or '').lower() == email
            )
        if not account_matches:
            logger.warning('Password reset blocked because OTP account/email did not match: %s', email)
            return Response({'error': 'Account not found for this reset request'}, status=404)

    try:
        validate_password(new_password, user)
    except ValidationError as exc:
        return Response({'error': ' '.join(exc.messages)}, status=400)

    if public_user:
        public_user.password = make_password(new_password)
        public_user.save(update_fields=['password', 'updated_at'])
    else:
        user.set_password(new_password)
        user.save()
    caches['password_reset'].delete(f'password_reset_otp_{email}')
    logger.info('Password reset completed successfully for account_type=%s email=%s', account_type, email)

    return Response({'message': 'Password reset successfully'})


# -- Fee Management Views ------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def student_fee_details(request):
    try:
        student_id = request.query_params.get('student_id') or request.query_params.get('student')
        if student_id:
            employee = Employee.objects.filter(user=request.user).first()
            if not (is_admin_user(request.user) or employee):
                return Response({'error': 'Access denied'}, status=403)
            student_qs = Students.objects.all()
            if employee and not is_admin_user(request.user):
                student_qs = student_qs.filter(branch=employee.branch)
            student = student_qs.get(id=student_id)
        else:
            student = Students.objects.get(user=request.user)
        fee = FeePayment.objects.filter(student=student).order_by('-created_at').first()
        if not fee:
            return Response({'fee': None})
        transactions = FeeTransaction.objects.filter(fee_payment=fee, voided_at__isnull=True).order_by('-paid_at')
        trainer_names = []
        batch = fee.batch
        if getattr(batch, 'staff_assignments', None):
            trainer_names = [
                assignment.staff.first_name
                for assignment in batch.staff_assignments.select_related('staff').filter(is_active=True)
                if assignment.staff and assignment.staff.first_name
            ]
        if not trainer_names and getattr(batch, 'trainer_assignments', None):
            trainer_names = [
                assignment.trainer.first_name
                for assignment in batch.trainer_assignments.select_related('trainer').all()
                if assignment.trainer and assignment.trainer.first_name
            ]
        if not trainer_names and getattr(batch, 'faculty_id', None):
            trainer_names = [batch.faculty.first_name]
        if not trainer_names and getattr(student, 'assigned_staff_id', None):
            trainer_names = [student.assigned_staff.first_name]

        return Response({
            'fee': {
                'id': fee.id,
                'student_name': f"{student.first_name} {student.last_name or ''}".strip(),
                'student_id': student.student_id,
                'branch': student.branch,
                'trainer_name': ', '.join(dict.fromkeys(trainer_names)) or '—',
                'total_fee': float(fee.total_fee),
                'amount_paid': float(fee.amount_paid),
                'balance': float(fee.balance),
                'is_fully_paid': fee.is_fully_paid,
                'bill_available': transactions.exists(),
                'batch_number': fee.batch.batch_number,
                'course_name': fee.batch.course_name.course_name if fee.batch.course_name else '—',
            },
            'transactions': [{
                'id': t.id,
                'amount': float(t.amount),
                'payment_mode': t.payment_mode,
                'notes': t.notes or '—',
                'paid_at': t.paid_at,
                'bill_generated': t.bill_generated,
            } for t in transactions]
        })
    except Students.DoesNotExist:
        return Response({'error': 'Student not found'}, status=404)


def _create_fee_bill_url(request, fee, user, timeout_seconds=5 * 60):
    token = uuid.uuid4().hex
    cache.set(
        f'fee_bill_token_{token}',
        {'fee_id': fee.id, 'user_id': user.id},
        timeout=timeout_seconds,
    )
    bill_path = f'/api/fees/{fee.id}/bill/?bill_token={token}'
    return request.build_absolute_uri(bill_path)


def _student_current_email(student):
    user_email = ''
    if getattr(student, 'user_id', None):
        user_email = (getattr(student.user, 'email', '') or getattr(student.user, 'username', '') or '').strip().lower()
    student_email = (getattr(student, 'email', '') or '').strip().lower()
    return user_email or student_email


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def create_fee_bill_link(request, fee_id):
    try:
        user = request.user
        if user.is_superuser or user.is_staff:
            fee = FeePayment.objects.select_related('student', 'batch').get(id=fee_id)
        else:
            employee = Employee.objects.filter(user=user).first()
            if employee and employee.designation.lower() == 'counselor':
                fee = FeePayment.objects.select_related('student', 'batch').get(
                    id=fee_id,
                    student__branch=employee.branch,
                )
            else:
                student = Students.objects.get(user=user)
                fee = FeePayment.objects.select_related('student', 'batch').get(id=fee_id, student=student)

        if not FeeTransaction.objects.filter(fee_payment=fee, voided_at__isnull=True).exists():
            return Response({'error': 'Bill is available only after payment approval.'}, status=403)

        return Response({'url': _create_fee_bill_url(request, fee, user), 'expires_in_seconds': 300})
    except (FeePayment.DoesNotExist, Students.DoesNotExist):
        return Response({'error': 'Fee record not found'}, status=404)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_fee_list(request):
    """Admin views all fee records; counselors/staff view their branch."""
    employee = Employee.objects.filter(user=request.user).first()
    if not is_admin_user(request.user) and not employee:
        return Response({'error': 'Access denied.'}, status=403)
    fees = FeePayment.objects.select_related('student', 'batch', 'batch__course_name').order_by('-created_at')
    branch = request.query_params.get('branch')
    if employee and not is_admin_user(request.user):
        branch = employee.branch
    if branch:
        fees = fees.filter(student__branch=branch)

    data = []
    for fee in fees:
        course = fee.batch.course_name
        batch_enrollment_qs = StudentBatchEnrollment.objects.filter(
            student=fee.student,
            batch=fee.batch,
        ).select_related('course_enrollment', 'course_enrollment__course')
        # A fee record belongs permanently to its own batch/course. Never
        # infer another enrollment from the student's comma-separated course
        # list or rewrite its amount while simply opening the fee page.
        batch_enrollment = batch_enrollment_qs.filter(is_active=True).first() or batch_enrollment_qs.first()
        enrollment = batch_enrollment.course_enrollment if batch_enrollment else None
        if not enrollment and course:
            enrollment = StudentCourseEnrollment.objects.filter(
                student=fee.student,
                course=course,
            ).select_related('course').first()
        display_course = enrollment.course if enrollment and enrollment.course_id else course
        pending_amount = FeePaymentRequest.objects.filter(
            fee_payment=fee,
            status='pending',
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')
        display_balance = max(fee.balance - pending_amount, Decimal('0'))
        approved_requests = list(fee.requests.filter(status='approved', installment_number__isnull=False).order_by('reviewed_at', 'id'))
        approved = {row.installment_number: row.amount for row in approved_requests}
        pending_request = fee.requests.filter(status='pending').exists()
        from .fee_schedule import payment_schedule, minimum_installment_due_date
        installments, next_installment, final_installment = payment_schedule(fee, approved, pending_request)
        for installment in installments:
            installment['min_due_date'] = minimum_installment_due_date(fee, installment['number'], approved_requests)
        data.append({
            'id': fee.id,
            'student_name': f"{fee.student.first_name} {fee.student.last_name or ''}",
            'student_id': fee.student.student_id,
            'branch': fee.student.branch,
            'batch_number': fee.batch.batch_number,
            'batch_code': fee.batch.batch_code or '',
            'course_name': display_course.course_name if display_course else '—',
            'total_fee': float(fee.total_fee),
            'payable_fee': float(max(fee.total_fee - fee.registration_amount, Decimal('0'))),
            'amount_paid': float(fee.amount_paid),
            'pending_amount': float(pending_amount),
            'balance': float(display_balance),
            'actual_balance': float(fee.balance),
            'is_fully_paid': fee.is_fully_paid,
            'payment_plan': fee.payment_plan,
            'registration_amount': float(fee.registration_amount),
            'installments': installments,
            'next_installment': next_installment,
            'final_installment': final_installment,
            'created_at': fee.created_at,
        })
    return Response({'results': data})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def add_fee_payment(request, fee_id):
    try:
        user = request.user
        fee = FeePayment.objects.get(id=fee_id)

        # -- Allow admin and counselor -----------------------------
        if not (user.is_superuser or user.is_staff):
            try:
                emp = Employee.objects.get(user=user)
                if emp.designation.lower() != 'counselor':
                    return Response({'error': 'Access denied'}, status=403)
                if fee.student.branch != emp.branch:
                    return Response({'error': 'Access denied — different branch'}, status=403)
            except Employee.DoesNotExist:
                return Response({'error': 'Access denied'}, status=403)
        # ---------------------------------------------------------

        amount = float(request.data.get('amount', 0))
        payment_mode = request.data.get('payment_mode', 'cash')
        notes = request.data.get('notes', '')

        if amount <= 0:
            return Response({'error': 'Amount must be greater than 0'}, status=400)
        if amount > float(fee.balance):
            return Response({'error': f'Amount exceeds balance of ?{fee.balance}'}, status=400)

        from decimal import Decimal
        transaction = FeeTransaction.objects.create(
            fee_payment=fee,
            amount=amount,
            payment_mode=payment_mode,
            notes=notes,
            collected_by=request.user,
        )

        fee.refresh_from_db()
        fee.amount_paid = fee.amount_paid + Decimal(str(amount))
        fee.balance = fee.total_fee - fee.amount_paid
        fee.is_fully_paid = fee.balance <= Decimal('0')
        fee.save()

        return Response({
            'success': True,
            'message': f'Payment of ?{amount} recorded successfully!',
            'balance': float(fee.balance),
            'is_fully_paid': fee.is_fully_paid,
        })
    except FeePayment.DoesNotExist:
        return Response({'error': 'Fee record not found'}, status=404)
    except Exception as e:
        import traceback; traceback.print_exc()
        return Response({'error': str(e)}, status=500)

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import os

# Register a Unicode font
font_path = os.path.join(os.path.dirname(__file__), 'fonts', 'NotoSans-Regular.ttf')
font_bold_path = os.path.join(os.path.dirname(__file__), 'fonts', 'NotoSans-Bold.ttf')

if os.path.exists(font_path):
    pdfmetrics.registerFont(TTFont('NotoSans', font_path))
    pdfmetrics.registerFont(TTFont('NotoSans-Bold', font_bold_path))
    MAIN_FONT = 'NotoSans'
    BOLD_FONT = 'NotoSans-Bold'
else:
    MAIN_FONT = 'Helvetica'
    BOLD_FONT = 'Helvetica-Bold'


@api_view(['GET'])
@permission_classes([AllowAny])
def generate_bill(request, fee_id):
    original_user = request.user
    if not getattr(original_user, 'is_authenticated', False):
        bill_token = request.query_params.get('bill_token')
        token_data = cache.get(f'fee_bill_token_{bill_token}') if bill_token else None
        if not token_data or int(token_data.get('fee_id', 0)) != int(fee_id):
            return Response({'error': 'Invalid or expired bill link'}, status=status.HTTP_401_UNAUTHORIZED)
        linked_user = User.objects.filter(id=token_data.get('user_id')).first()
        if not linked_user:
            return Response({'error': 'Invalid bill link'}, status=status.HTTP_401_UNAUTHORIZED)
        request.user = linked_user
    """Generate PDF bill in IIE format"""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, Image as RLImage
        from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
        from django.http import HttpResponse
        from io import BytesIO

        # -- Access control ----------------------------------------
        # -- Access control ----------------------------------------
        user = request.user
        if not getattr(user, 'is_authenticated', False):
            bill_token = request.query_params.get('bill_token')
            token_data = cache.get(f'fee_bill_token_{bill_token}') if bill_token else None
            if not token_data or int(token_data.get('fee_id', 0)) != int(fee_id):
                return Response({'error': 'Invalid or expired bill link'}, status=401)
            user = User.objects.filter(id=token_data.get('user_id')).first()
            if not user:
                return Response({'error': 'Invalid bill link'}, status=401)

        if user.is_superuser or user.is_staff:
            fee = FeePayment.objects.select_related('student', 'batch').get(id=fee_id)
        else:
            try:
                emp = Employee.objects.get(user=user)
                if emp.designation.lower() == 'counselor':
                    fee = FeePayment.objects.select_related('student', 'batch').get(
                        id=fee_id, student__branch=emp.branch
                    )
                else:
                    return Response({'error': 'Access denied'}, status=403)
            except Employee.DoesNotExist:
                try:
                    student = Students.objects.get(user=user)
                    fee = FeePayment.objects.select_related('student', 'batch').get(id=fee_id, student=student)
                except Students.DoesNotExist:
                    return Response({'error': 'Access denied'}, status=403)

        transactions = FeeTransaction.objects.filter(fee_payment=fee, voided_at__isnull=True).order_by('paid_at')

        # -- Colors ------------------------------------------------
        NAVY   = colors.HexColor('#1a237e')
        BLACK  = colors.black
        GRAY   = colors.HexColor('#555555')
        WHITE  = colors.white
        BORDER = colors.HexColor('#cccccc')
        LGRAY  = colors.HexColor('#f9f9f9')

        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4,
            leftMargin=15*mm, rightMargin=15*mm,
            topMargin=10*mm, bottomMargin=12*mm)
        W = A4[0] - 30*mm

        # -- Styles ------------------------------------------------
        inst_name_s = ParagraphStyle('IN', fontName=BOLD_FONT, fontSize=18, textColor=NAVY, alignment=TA_CENTER, spaceAfter=6)
        inst_addr_s = ParagraphStyle('IA', fontName=MAIN_FONT, fontSize=9, textColor=GRAY, alignment=TA_CENTER, leading=16, spaceAfter=4)
        label_s     = ParagraphStyle('L',  fontName=BOLD_FONT, fontSize=9.5, textColor=BLACK)
        value_s     = ParagraphStyle('V',  fontName=MAIN_FONT, fontSize=9.5, textColor=BLACK)
        footer_s    = ParagraphStyle('F',  fontName=MAIN_FONT, fontSize=8, textColor=GRAY, alignment=TA_RIGHT)
        note_s      = ParagraphStyle('N',  fontName=MAIN_FONT, fontSize=8, textColor=GRAY, alignment=TA_LEFT)

        story = []

        # -- Receipt & Date info -----------------------------------
        receipt_no      = f"IIE{fee.student.branch.upper()[:3]}{fee.id:04d}"
        date_str        = fee.updated_at.strftime('%Y-%m-%d')
        received_amount = float(transactions.last().amount) if transactions.exists() else float(fee.amount_paid)
        already_paid    = float(fee.amount_paid) - received_amount

        # -- Logo --------------------------------------------------
        # -- Logo --------------------------------------------------
        from django.conf import settings

        logo_path = None
        possible_paths = [
            # Django app static folder
            os.path.join(os.path.dirname(__file__), 'static', 'IIE.png'),
            # Project root static folder  
            os.path.join(settings.BASE_DIR, 'static', 'IIE.png'),
            # Frontend assets
            os.path.join(settings.BASE_DIR, '..', 'frontend', 'src', 'assets', 'IIE.png'),
            os.path.join(settings.BASE_DIR, 'frontend', 'src', 'assets', 'IIE.png'),
            # Absolute fallback
            r'C:\Users\vivek\OneDrive\Desktop\iie_connect_fullstack\frontend\src\assets\IIE.png',
        ]

        for p in possible_paths:
            p = os.path.normpath(p)
            print(f"Checking: {p} ? {os.path.exists(p)}")
            if os.path.exists(p):
                logo_path = p
                break

        logo_cell = RLImage(logo_path, width=28*mm, height=28*mm) if logo_path else Paragraph('<b>IIE</b>', label_s)
        # ----------------------------------------------------------
        # HEADER — Logo left, Institution center
        # ----------------------------------------------------------
        inst_table = Table([
        [Paragraph('INDRA INSTITUTE OF EDUCATION', inst_name_s)],
        [Paragraph('65/1, Tatabad, 7th Street, Dr Rajendra Prasad Rd, near BEA,\nGandhipuram, Coimbatore - 641012', inst_addr_s)],
        [Paragraph('IT Training and Testing Services', inst_addr_s)],
        [Paragraph('Ph : +91-9159779111', inst_addr_s)],
        ], colWidths=[W * 0.80])
        inst_table.setStyle(TableStyle([
            ('TOPPADDING',    (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ]))

        header_t = Table([[logo_cell, inst_table]], colWidths=[W*0.20, W*0.80])
        header_t.setStyle(TableStyle([
            ('VALIGN',        (0,0), (-1,-1), 'MIDDLE'),
            ('BOX',           (0,0), (-1,-1), 1, BORDER),
            ('TOPPADDING',    (0,0), (-1,-1), 10),
            ('BOTTOMPADDING', (0,0), (-1,-1), 10),
            ('LEFTPADDING',   (0,0), (-1,-1), 8),
            ('RIGHTPADDING',  (0,0), (-1,-1), 8),
        ]))
        story += [header_t, Spacer(1, 16)]

        # ----------------------------------------------------------
        # MAIN DETAILS TABLE
        # ----------------------------------------------------------
        LW = W * 0.20   # label col
        VW = W * 0.30   # value col

        def lbl(text): return Paragraph(f'<b>{text}</b>', label_s)
        def val(text): return Paragraph(str(text) if text else '—', value_s)

        # Calculate installments
        # -- Calculate installment rows ----------------------------
        total = float(fee.total_fee)
        num_transactions = transactions.count()

        # Build dynamic installment info for right side
        right_extra_rows = []
        for idx, t in enumerate(transactions, 1):
            right_extra_rows.append((f'{idx}{"st" if idx==1 else "nd" if idx==2 else "rd" if idx==3 else "th"} Fee:', f"Rs. {float(t.amount):,.0f}"))

        details_data = [
            [lbl('Date :'), val(date_str), lbl('Receipt No :'), val(receipt_no)],
            [lbl('Student Name :'), val(f"{fee.student.first_name} {fee.student.last_name or ''}"),
            lbl('Batch Date :'), val(str(fee.batch.start_date) if fee.batch.start_date else '—')],
            [lbl('Mobile No :'), val(fee.student.mobile_no or '—'),
            lbl('Course Fees :'), val(f"Rs. {total:,.0f}")],
            [lbl('Email ID :'), val(fee.student.email or '—'),
            lbl('Received Fees :'), val(f"Rs. {float(fee.amount_paid):,.0f}")],
            [lbl('Address:'), val(f"{fee.student.city or '—'},"),
            lbl(right_extra_rows[0][0] if len(right_extra_rows) > 0 else ''),
            val(right_extra_rows[0][1] if len(right_extra_rows) > 0 else '')],
            [Paragraph('', value_s), val(f"{fee.student.state or ''}"),
            lbl(right_extra_rows[1][0] if len(right_extra_rows) > 1 else ''),
            val(right_extra_rows[1][1] if len(right_extra_rows) > 1 else '')],
        ]

        # Add extra fee rows if more than 2 transactions
        for idx in range(2, len(right_extra_rows)):
            details_data.append([
                Paragraph('', value_s), Paragraph('', value_s),
                lbl(right_extra_rows[idx][0]),
                val(right_extra_rows[idx][1]),
            ])

        # Add course + balance row
        details_data.append([
            lbl('Course:'),
            val(fee.batch.course_name.course_name if fee.batch.course_name else '—'),
            lbl('Balance Due:'),
            val('Completely Paid' if fee.is_fully_paid else f"Rs. {float(fee.balance):,.0f}"),
        ])

        # Add status row
        details_data.append([
            Paragraph('', value_s), Paragraph('', value_s),
            lbl('Status:'),
            val('Completely Paid' if fee.is_fully_paid else 'Pending'),
        ])

        details_t = Table(details_data, colWidths=[LW, VW, LW, VW])
        details_t.setStyle(TableStyle([
        ('BOX',           (0,0), (-1,-1), 1, BORDER),
        ('LINEBELOW',     (0,0), (-1,-1), 0.3, BORDER),
        ('TOPPADDING',    (0,0), (-1,-1), 12),      # ? increased from 7
        ('BOTTOMPADDING', (0,0), (-1,-1), 12),      # ? increased from 7
        ('LEFTPADDING',   (0,0), (-1,-1), 12),      # ? increased from 8
        ('RIGHTPADDING',  (0,0), (-1,-1), 12),      # ? increased from 8
        ('VALIGN',        (0,0), (-1,-1), 'TOP'),
        ('ROWBACKGROUNDS',(0,0), (-1,-1), [WHITE, LGRAY]),
        ]))
        story += [details_t, Spacer(1, 16)]

        # ----------------------------------------------------------
        # PAYMENT HISTORY (if multiple transactions)
        # ----------------------------------------------------------
        if transactions.count() > 1:
            tx_data = [[
                Paragraph('<b>DATE</b>', label_s),
                Paragraph('<b>AMOUNT</b>', label_s),
                Paragraph('<b>MODE</b>', label_s),
                Paragraph('<b>NOTES</b>', label_s),
            ]]
            for t in transactions:
                tx_data.append([
                    val(t.paid_at.strftime('%Y-%m-%d')),
                    val(f"Rs. {float(t.amount):,.0f}"),
                    val(t.get_payment_mode_display()),
                    val(t.notes or '—'),
                ])
            tt = Table(tx_data, colWidths=[W*0.20, W*0.20, W*0.20, W*0.40])
            tt.setStyle(TableStyle([
                ('BOX',           (0,0), (-1,-1), 1, BORDER),
                ('LINEBELOW',     (0,0), (-1,-1), 0.3, BORDER),
                ('BACKGROUND',    (0,0), (-1,0), LGRAY),
                ('ROWBACKGROUNDS',(0,1), (-1,-1), [WHITE, LGRAY]),
                ('TOPPADDING',    (0,0), (-1,-1), 6),
                ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ('LEFTPADDING',   (0,0), (-1,-1), 8),
            ]))
            story += [tt, Spacer(1, 10)]

        # ----------------------------------------------------------
        # FOOTER
        # ----------------------------------------------------------
        story.append(HRFlowable(width=W, thickness=0.5, color=BORDER, spaceAfter=4))
        footer_data = [[
            Paragraph('* Fees once paid cannot be refunded.', note_s),
            Paragraph('This is computer generated bill no signature required.', footer_s),
        ]]
        footer_t = Table(footer_data, colWidths=[W*0.5, W*0.5])
        footer_t.setStyle(TableStyle([
            ('TOPPADDING',    (0,0), (-1,-1), 3),
            ('BOTTOMPADDING', (0,0), (-1,-1), 3),
        ]))
        story.append(footer_t)

        # -- Build -------------------------------------------------
        doc.build(story)
        buf.seek(0)
        transactions.update(bill_generated=True)

        student_name = f"{fee.student.student_id}_{fee.student.first_name}_{fee.student.last_name or ''}".strip('_')
        course_name  = fee.batch.course_name.course_name.replace(' ', '_') if fee.batch.course_name else 'Course'
        response = HttpResponse(buf.read(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{student_name}_{course_name}.pdf"'
        return response

    except FeePayment.DoesNotExist:
        return Response({'error': 'Fee record not found'}, status=404)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return Response({'error': str(e)}, status=500)


def _payment_amount_from_request(value):
    try:
        amount = Decimal(str(value or '').replace(',', '').strip()).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError('Enter valid amount')
    if amount <= Decimal('0'):
        raise ValueError('Enter valid amount')
    return amount


def _fee_bill_pdf_attachment(fee):
    from io import BytesIO
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable

    transactions = FeeTransaction.objects.filter(fee_payment=fee, voided_at__isnull=True).order_by('paid_at')
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    width = A4[0] - 30 * mm
    navy = colors.HexColor('#1a237e')
    gold = colors.HexColor('#b38b4d')
    gray = colors.HexColor('#555555')
    border = colors.HexColor('#cccccc')
    light = colors.HexColor('#f8fafc')

    title_style = ParagraphStyle('FeeBillTitle', fontName=BOLD_FONT, fontSize=18, textColor=navy, alignment=TA_CENTER, spaceAfter=6)
    sub_style = ParagraphStyle('FeeBillSub', fontName=MAIN_FONT, fontSize=9, textColor=gray, alignment=TA_CENTER, leading=13)
    heading_style = ParagraphStyle('FeeBillHeading', fontName=BOLD_FONT, fontSize=13, textColor=navy, spaceAfter=8)
    label_style = ParagraphStyle('FeeBillLabel', fontName=BOLD_FONT, fontSize=9.5, textColor=colors.black)
    value_style = ParagraphStyle('FeeBillValue', fontName=MAIN_FONT, fontSize=9.5, textColor=colors.black)
    right_style = ParagraphStyle('FeeBillRight', fontName=MAIN_FONT, fontSize=9, textColor=gray, alignment=TA_RIGHT)
    note_style = ParagraphStyle('FeeBillNote', fontName=MAIN_FONT, fontSize=8.5, textColor=gray)

    def para(value, style=value_style):
        return Paragraph(str(value) if value not in (None, '') else '—', style)

    student_name = f"{fee.student.first_name} {fee.student.last_name or ''}".strip()
    course_name = fee.batch.course_name.course_name if fee.batch.course_name else 'Course'
    receipt_no = f"IIE{str(fee.student.branch or 'STU').upper()[:3]}{fee.id:04d}"

    story = [
        Paragraph('INDRA INSTITUTE OF EDUCATION', title_style),
        Paragraph('IIE Pulse - Fee Payment Bill', sub_style),
        Paragraph('65/1, Tatabad, 7th Street, Dr Rajendra Prasad Rd, Gandhipuram, Coimbatore - 641012', sub_style),
        Paragraph('Phone: +91-9159779111', sub_style),
        Spacer(1, 14),
    ]

    rows = [
        [para('Receipt No', label_style), para(receipt_no), para('Date', label_style), para(timezone.localtime(timezone.now()).strftime('%d-%m-%Y'))],
        [para('Student Name', label_style), para(student_name), para('Student ID', label_style), para(fee.student.student_id)],
        [para('Email', label_style), para(fee.student.email), para('Mobile', label_style), para(fee.student.mobile_no)],
        [para('Course', label_style), para(course_name), para('Batch', label_style), para(fee.batch.batch_number)],
        [para('Total Fee', label_style), para(f"Rs. {float(fee.total_fee):,.0f}"), para('Paid Amount', label_style), para(f"Rs. {float(fee.amount_paid):,.0f}")],
        [para('Balance', label_style), para('Completely Paid' if fee.is_fully_paid else f"Rs. {float(fee.balance):,.0f}"), para('Status', label_style), para('Fully Paid' if fee.is_fully_paid else 'Partial Payment')],
    ]
    summary = Table(rows, colWidths=[width * .18, width * .32, width * .18, width * .32])
    summary.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, border),
        ('INNERGRID', (0, 0), (-1, -1), .3, border),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, light]),
        ('TOPPADDING', (0, 0), (-1, -1), 9),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
        ('LEFTPADDING', (0, 0), (-1, -1), 9),
        ('RIGHTPADDING', (0, 0), (-1, -1), 9),
    ]))
    story += [Paragraph('Payment Summary', heading_style), summary, Spacer(1, 14)]

    tx_rows = [[para('Date', label_style), para('Amount', label_style), para('Mode', label_style), para('Notes', label_style)]]
    for tx in transactions:
        tx_rows.append([
            para(timezone.localtime(tx.paid_at).strftime('%d-%m-%Y')),
            para(f"Rs. {float(tx.amount):,.0f}"),
            para(tx.get_payment_mode_display()),
            para(tx.notes or 'Payment recorded'),
        ])
    tx_table = Table(tx_rows, colWidths=[width * .20, width * .20, width * .20, width * .40])
    tx_table.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 1, border),
        ('INNERGRID', (0, 0), (-1, -1), .3, border),
        ('BACKGROUND', (0, 0), (-1, 0), gold),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('LEFTPADDING', (0, 0), (-1, -1), 9),
        ('RIGHTPADDING', (0, 0), (-1, -1), 9),
    ]))
    story += [Paragraph('Payment History', heading_style), tx_table, Spacer(1, 18)]
    story.append(HRFlowable(width=width, thickness=0.5, color=border, spaceAfter=5))
    story.append(Table([[
        Paragraph('* Fees once paid cannot be refunded.', note_style),
        Paragraph('This is a computer generated bill from IIE Pulse.', right_style),
    ]], colWidths=[width * .52, width * .48]))

    doc.build(story)
    buffer.seek(0)
    safe_student = re.sub(r'[^A-Za-z0-9_-]+', '_', f"{fee.student.student_id}_{fee.student.first_name}".strip('_'))
    safe_course = re.sub(r'[^A-Za-z0-9_-]+', '_', course_name)
    return {
        'filename': f'{safe_student}_{safe_course}_Fee_Bill.pdf',
        'content': buffer.read(),
        'mimetype': 'application/pdf',
    }


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def set_fee_installment_due_date(request, fee_id, installment_number):
    employee = None
    if not (request.user.is_superuser or request.user.is_staff):
        employee = Employee.objects.filter(user=request.user, designation__iexact='counselor').first()
        if not employee:
            return Response({'error': 'Access denied.'}, status=403)
    fees = FeePayment.objects.select_for_update()
    if employee:
        fees = fees.filter(student__branch=employee.branch)
    try:
        fee = fees.get(pk=fee_id)
    except FeePayment.DoesNotExist:
        return Response({'error': 'Fee record not found.'}, status=404)
    from .fee_schedule import payment_schedule, minimum_installment_due_date, validated_installment_due_date
    approved_requests = list(fee.requests.filter(status='approved', installment_number__isnull=False))
    approved = {item.installment_number: item.amount for item in approved_requests}
    pending = fee.requests.filter(status='pending').exists()
    _, available, _ = payment_schedule(fee, approved, pending)
    if installment_number != available:
        return Response({'error': 'Only the available installment due date can be edited. Wait for admin approval.'}, status=409)
    minimum = minimum_installment_due_date(fee, installment_number, approved_requests)
    try:
        due = validated_installment_due_date(request.data.get('due_date'), minimum)
    except ValueError as exc:
        return Response({'error': str(exc)}, status=400)
    field = f'installment_{installment_number}_due_date'
    setattr(fee, field, due)
    fee.save(update_fields=[field, 'updated_at'])
    return Response({'fee_id': fee.id, 'installment_number': installment_number, 'due_date': due.isoformat()})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
@transaction.atomic
def create_fee_payment_request(request, fee_id):
    """Counselor submits payment request to admin for approval"""
    try:
        user = request.user
        try:
            emp = Employee.objects.get(user=user)
            if emp.designation.lower() != 'counselor':
                return Response({'error': 'Access denied'}, status=403)
        except Employee.DoesNotExist:
            return Response({'error': 'Access denied'}, status=403)

        fee = FeePayment.objects.select_for_update().get(id=fee_id, student__branch=emp.branch)

        try:
            amount = _payment_amount_from_request(request.data.get('amount'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)
        payment_mode = request.data.get('payment_mode', 'cash')
        notes = request.data.get('notes', '')
        screenshot = request.FILES.get('screenshot', None)

        if amount > fee.balance:
            return Response({'error': f'Amount exceeds balance of ?{fee.balance}'}, status=400)

        # Check if there's already a pending request
        existing = FeePaymentRequest.objects.filter(
            fee_payment=fee, status='pending'
        ).first()
        if existing:
            return Response({'error': 'A pending request already exists for this student'}, status=400)

        installment_number = None
        if fee.payment_plan != 'legacy':
            approved_requests = list(fee.requests.filter(status='approved', installment_number__isnull=False))
            approved = {row.installment_number: row.amount for row in approved_requests}
            from .fee_schedule import payment_schedule, minimum_installment_due_date, validated_installment_due_date
            _, installment_number, final_installment = payment_schedule(fee, approved)
            try:
                requested_number = int(request.data.get('installment_number'))
            except (TypeError, ValueError):
                return Response({'error': 'Select an installment.'}, status=400)
            if requested_number != installment_number:
                return Response({'error': 'Wait for admin approval before the next installment.'}, status=400)
            if requested_number == final_installment:
                if amount != fee.balance:
                    return Response({'error': 'Final payment must settle the full remaining balance.'}, status=400)
            # Earlier installments may pay ahead up to the outstanding balance.
            # The balance limit above still prevents overpayment.
            due_field = f'installment_{requested_number}_due_date'
            min_due = minimum_installment_due_date(fee, requested_number, approved_requests)
            try:
                due_date = validated_installment_due_date(request.data.get(due_field, getattr(fee, due_field)), min_due)
            except ValueError as exc:
                return Response({'error': str(exc)}, status=400)
            if due_field in request.data:
                setattr(fee, due_field, due_date)
                fee.save(update_fields=[due_field, 'updated_at'])

        with transaction.atomic():
            req = FeePaymentRequest.objects.create(
                student=fee.student,
                fee_payment=fee,
                amount=amount,
                installment_number=installment_number,
                payment_mode=payment_mode,
                notes=notes,
                screenshot=screenshot,
                status='pending',
            )

        admin_users = User.objects.filter(
            Q(is_superuser=True) | Q(is_staff=True),
            is_active=True,
        ).distinct()
        for admin_user in admin_users:
            _queue_user_notification(
                admin_user,
                request.user,
                'fee_payment_request',
                'Fee Payment Request',
                f"{emp.first_name} submitted Rs. {amount} for {fee.student.first_name} {fee.student.last_name or ''} ({fee.student.student_id}) - {fee.batch.batch_number}.",
                True,
                False,
            )

        # Notify admin via email (async)
        try:
            admins = User.objects.filter(
                Q(is_superuser=True) | Q(is_staff=True),
                is_active=True,
            ).distinct()
            admin_emails = [email for email in admins.values_list('email', flat=True) if email]
            if admin_emails:
                send_email_async(
                    subject=f'Fee Payment Request — {fee.student.first_name} {fee.student.last_name or ""}',
                    message=f"""Dear Admin,

Counselor {emp.first_name} {emp.last_name or ''} has submitted a payment request for:

Student    : {fee.student.first_name} {fee.student.last_name or ''} ({fee.student.student_id})
Branch     : {fee.student.branch}
Amount     : Rs. {amount}
Mode       : {payment_mode}
Notes      : {notes or 'N/A'}
Batch      : {fee.batch.batch_number}
Balance Due: Rs. {fee.balance}

Please review and approve/reject in the Fee Management ? Payment Requests section.

Best regards,
IIE Pulse System
""",
                    recipient_list=admin_emails,
                )
        except Exception as e:
            print(f"Email queueing error: {e}")

        return Response({
            'success': True,
            'message': 'Payment request submitted to admin for approval!',
            'request_id': req.id,
        })

    except FeePayment.DoesNotExist:
        return Response({'error': 'Fee record not found'}, status=404)
    except Exception as e:
        import traceback; traceback.print_exc()
        return Response({'error': str(e)}, status=500)




@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_fee_payment_requests(request):
    """Admin views all payment requests from students"""
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)
    requests_qs = FeePaymentRequest.objects.select_related(
        'student', 'fee_payment', 'fee_payment__batch', 'fee_payment__batch__course_name'
    ).order_by('-requested_at')

    status_filter = request.query_params.get('status', 'pending')
    if status_filter:
        requests_qs = requests_qs.filter(status=status_filter)
    branch_filter = (request.query_params.get('branch') or '').strip()
    if branch_filter:
        requests_qs = requests_qs.filter(student__branch__iexact=branch_filter)

    data = []
    for r in requests_qs:
        # -- Always fetch fresh balance from fee_payment -----------
        fee_payment = r.fee_payment
        fee_payment.refresh_from_db()
        current_balance = float(fee_payment.balance)
        balance_after = max(current_balance - float(r.amount), 0)
        # ---------------------------------------------------------
        batch_enrollment = StudentBatchEnrollment.objects.filter(
            student=r.student,
            batch=fee_payment.batch,
            is_active=True,
        ).select_related('course_enrollment__course').first()
        request_course = (
            batch_enrollment.course_enrollment.course
            if batch_enrollment and batch_enrollment.course_enrollment_id
            else fee_payment.batch.course_name
        )

        # -- Screenshot URL ----------------------------------------
        screenshot_url = None
        if r.screenshot:
            try:
                screenshot_url = request.build_absolute_uri(r.screenshot.url)
            except Exception:
                screenshot_url = None
        # ---------------------------------------------------------

        data.append({
            'id': r.id,
            'student_name': f"{r.student.first_name} {r.student.last_name or ''}",
            'student_id': r.student.student_id,
            'branch': r.student.branch,
            'fee_id': fee_payment.id,
            'amount': float(r.amount),
            'payment_mode': r.payment_mode,
            'notes': r.notes,
            'status': r.status,
            'requested_at': r.requested_at,
            'batch_number': fee_payment.batch.batch_number,
            'course_name': request_course.course_name if request_course else '—',
            'current_balance': current_balance,
            'balance_after': balance_after,
            'screenshot': screenshot_url,   # ? ADD THIS
        })
    search = (request.query_params.get('search') or '').strip().lower()
    if search:
        data = [item for item in data if search in ' '.join([
            str(item.get('student_name') or ''), str(item.get('student_id') or ''),
            str(item.get('branch') or ''), str(item.get('course_name') or ''),
            str(item.get('batch_number') or ''), str(item.get('amount') or ''),
            str(item.get('current_balance') or ''), str(item.get('balance_after') or ''),
        ]).lower()]
    return Response({'results': data})



@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def process_fee_payment_request(request, request_id):
    """Admin approves or rejects a student payment request"""
    if not is_admin_user(request.user):
        return Response({'error': 'Admin access required.'}, status=403)
    try:
        pay_req = FeePaymentRequest.objects.select_for_update().get(id=request_id)
        action = request.data.get('action')  # 'approve' or 'reject'
        if pay_req.status != 'pending':
            return Response({'error': 'Payment request was already reviewed.'}, status=400)

        if action == 'approve':
            fee = FeePayment.objects.select_for_update().get(pk=pay_req.fee_payment_id)
            if pay_req.amount > fee.balance:
                return Response({'error': 'Payment exceeds the remaining balance. Reject and resubmit the request.'}, status=400)
            if fee.payment_plan != 'legacy':
                from .fee_schedule import payment_schedule, minimum_installment_due_date, validated_installment_due_date
                approved_requests = list(fee.requests.filter(status='approved', installment_number__isnull=False))
                approved = {item.installment_number: item.amount for item in approved_requests}
                _, available, _ = payment_schedule(fee, approved)
                if pay_req.installment_number != available:
                    return Response({'error': 'Earlier installments must be approved before this payment.'}, status=400)
                try:
                    validated_installment_due_date(getattr(fee, f'installment_{available}_due_date'), minimum_installment_due_date(fee, available, approved_requests))
                except ValueError as exc:
                    return Response({'error': str(exc)}, status=400)
            from decimal import Decimal

            recorded_transaction = FeeTransaction.objects.create(
                fee_payment=fee,
                payment_request=pay_req,
                amount=pay_req.amount,
                payment_mode=pay_req.payment_mode,
                notes=pay_req.notes or 'Student payment request approved',
                collected_by=request.user,
                bill_generated=False,
            )

            # -- Force refresh and recalculate ---------------------
            fee.refresh_from_db()
            fee.amount_paid = fee.amount_paid + Decimal(str(pay_req.amount))
            fee.balance = fee.total_fee - fee.amount_paid
            fee.is_fully_paid = fee.balance <= Decimal('0')
            fee.save()
            # -----------------------------------------------------

            # -- Mark request as approved --------------------------
            pay_req.status = 'approved'
            pay_req.reviewed_at = timezone.now()
            pay_req.reviewed_by = request.user
            pay_req.save()
            from .models import FeePaymentReviewEvent
            FeePaymentReviewEvent.objects.create(payment_request=pay_req, actor=request.user, action='approve', from_status='pending', to_status='approved', amount=pay_req.amount, transaction=recorded_transaction)
            # -----------------------------------------------------

            if pay_req.student.user_id:
                queue_student_push(
                    [pay_req.student.user_id], 'Fee payment approved',
                    'Your payment is approved. Tap to view your bill PDF.',
                    '/feestatus', {'feeId': fee.id},
                )

            # -- Notify student ------------------------------------
            # -- Notify student (async) --------------------------------
            try:
                bill_url = ''
                attachments = []
                recipient_email = _student_current_email(pay_req.student)
                if recipient_email and pay_req.student.user_id:
                    bill_url = _create_fee_bill_url(
                        request,
                        fee,
                        pay_req.student.user,
                        timeout_seconds=7 * 24 * 60 * 60,
                    )
                    attachments = [_fee_bill_pdf_attachment(fee)]
                student_name = pay_req.student.first_name or 'Student'
                course_name = fee.batch.course_name.course_name if fee.batch.course_name else 'Course'
                message = f"""Dear {student_name},

Greetings from IIE Pulse.

Your fee payment has been verified and approved by the admin.

Payment Details:
Student Name      : {pay_req.student.first_name} {pay_req.student.last_name or ''}
Student ID        : {pay_req.student.student_id}
Course            : {course_name}
Batch             : {fee.batch.batch_number}
Approved Amount   : Rs. {pay_req.amount}
Total Fee         : Rs. {fee.total_fee}
Total Paid        : Rs. {fee.amount_paid}
Remaining Balance : Rs. {fee.balance}
Payment Status    : {'Fully Paid' if fee.is_fully_paid else 'Partial Payment'}

Your fee bill PDF is attached with this email.
You can also view it from IIE Pulse > Fee Details / Student Desk > Fee.
{f'Secure bill link: {bill_url}' if bill_url else ''}

Thank you for choosing IIE.

Best regards,
IIE Pulse Team
"""
                html_message = f"""
<div style="font-family:Arial,sans-serif;color:#1f2937;line-height:1.55">
  <h2 style="color:#5523d2;margin-bottom:8px">Fee Payment Verified</h2>
  <p>Dear <strong>{escape(student_name)}</strong>,</p>
  <p>Greetings from <strong>IIE Pulse</strong>. Your fee payment has been verified and approved by the admin.</p>
  <table style="border-collapse:collapse;width:100%;max-width:620px;margin:14px 0">
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Student Name</strong></td><td style="padding:8px;border:1px solid #e5e7eb">{escape(pay_req.student.first_name)} {escape(pay_req.student.last_name or '')}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Student ID</strong></td><td style="padding:8px;border:1px solid #e5e7eb">{escape(pay_req.student.student_id or '')}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Course</strong></td><td style="padding:8px;border:1px solid #e5e7eb">{escape(course_name)}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Batch</strong></td><td style="padding:8px;border:1px solid #e5e7eb">{escape(fee.batch.batch_number or '')}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Approved Amount</strong></td><td style="padding:8px;border:1px solid #e5e7eb">Rs. {pay_req.amount}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Total Paid</strong></td><td style="padding:8px;border:1px solid #e5e7eb">Rs. {fee.amount_paid}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Remaining Balance</strong></td><td style="padding:8px;border:1px solid #e5e7eb">Rs. {fee.balance}</td></tr>
    <tr><td style="padding:8px;border:1px solid #e5e7eb"><strong>Status</strong></td><td style="padding:8px;border:1px solid #e5e7eb">{'Fully Paid' if fee.is_fully_paid else 'Partial Payment'}</td></tr>
  </table>
  <p>Your fee bill PDF is attached with this email.</p>
  <p>You can also view it from <strong>IIE Pulse &gt; Fee Details</strong> or <strong>Student Desk &gt; Fee</strong>.</p>
  {f'<p><a href="{escape(bill_url)}" style="display:inline-block;background:#5523d2;color:#fff;text-decoration:none;padding:10px 16px;border-radius:8px;font-weight:700">View Bill PDF</a></p>' if bill_url else ''}
  <p>Thank you for choosing IIE.</p>
  <p style="margin-top:18px">Best regards,<br><strong>IIE Pulse Team</strong></p>
</div>
"""
                send_email_async(
                    subject='IIE Pulse - Fee Payment Verified & Bill PDF',
                    message=message,
                    recipient_list=[recipient_email],
                    attachments=attachments,
                    html_content=html_message,
                )
            except Exception as e:
                print(f"Email queueing error: {e}")
            # -----------------------------------------------------

            return Response({
                'success': True,
                'message': f'Payment of Rs. {pay_req.amount} approved and recorded!',
                'new_balance': float(fee.balance),
                'is_fully_paid': fee.is_fully_paid,
            })

        elif action == 'reject':
            pay_req.status = 'rejected'
            pay_req.reviewed_at = timezone.now()
            pay_req.reviewed_by = request.user
            pay_req.save()
            from .models import FeePaymentReviewEvent
            FeePaymentReviewEvent.objects.create(payment_request=pay_req, actor=request.user, action='reject', from_status='pending', to_status='rejected', amount=pay_req.amount)
            return Response({'success': True, 'message': 'Payment request rejected.'})

        return Response({'error': 'Invalid action'}, status=400)

    except FeePaymentRequest.DoesNotExist:
        return Response({'error': 'Request not found'}, status=404)
    except Exception as e:
        transaction.set_rollback(True)
        import traceback; traceback.print_exc()
        return Response({'error': str(e)}, status=500)







# -- COUNSELOR ANNOUNCEMENTS ----------------------------------------------------

from connect.serializers import CounselorAnnouncementSerializer


class CounselorAnnouncementListView(generics.ListAPIView):
    serializer_class = CounselorAnnouncementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        counselor = Employee.objects.filter(user=user, designation__iexact='counselor').first()
        if not counselor:
            return CounselorAnnouncement.objects.none()
        return CounselorAnnouncement.objects.filter(created_by=user).order_by('-created_at')

    def list(self, request, *args, **kwargs):
        try:
            return super().list(request, *args, **kwargs)
        except Exception as e:
            logger.exception("Unhandled exception in CounselorAnnouncementListView.list")
            return Response({
                'error': 'Counselor announcements retrieval failed',
                'details': str(e),
                'view': 'CounselorAnnouncementListView.list'
            }, status=500)


class CounselorAnnouncementCreateView(generics.CreateAPIView):
    serializer_class = CounselorAnnouncementSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        user = self.request.user
        try:
            emp = Employee.objects.get(user=user, designation='counselor')
        except Employee.DoesNotExist:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only counselors can use this endpoint.")
        
        # Save the announcement first
        announcement = serializer.save(created_by=user, branch=emp.branch)
        
        # Handle specific students
        specific_student_ids = self.request.data.get('specific_student_ids', [])
        if specific_student_ids:
            from connect.models import Students
            students = Students.objects.filter(id__in=specific_student_ids)
            announcement.specific_students.set(students)
        _push_student_announcement(announcement, 'counselor')

        branch_values = _branch_match_values(emp.branch)
        mentors = Employee.objects.filter(Q(designation__iexact='mentor') | Q(designation__iexact='trainer'))
        if branch_values:
            mentors = mentors.filter(branch__in=branch_values)
        for mentor in mentors.select_related('user').distinct():
            _queue_user_notification(
                mentor.user,
                user,
                'announcement',
                'Counselor Announcement',
                f"Counselor Announcement: {announcement.title}",
                False,
            )
        
        return announcement

@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def counselor_update_announcement(request, pk):
    try:
        Employee.objects.get(user=request.user, designation='counselor')
        ann = CounselorAnnouncement.objects.get(id=pk, created_by=request.user)
        serializer = CounselorAnnouncementSerializer(ann, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)
    except Employee.DoesNotExist:
        return Response({'error': 'Permission denied'}, status=403)
    except CounselorAnnouncement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def counselor_toggle_announcement(request, pk):
    try:
        Employee.objects.get(user=request.user, designation='counselor')
        ann = CounselorAnnouncement.objects.get(id=pk, created_by=request.user)
        ann.is_published = not ann.is_published
        ann.save()
        if ann.is_published:
            _push_student_announcement(ann, 'counselor')
        return Response({'is_published': ann.is_published})
    except Employee.DoesNotExist:
        return Response({'error': 'Permission denied'}, status=403)
    except CounselorAnnouncement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def counselor_delete_announcement(request, pk):
    try:
        Employee.objects.get(user=request.user, designation='counselor')
        CounselorAnnouncement.objects.get(id=pk, created_by=request.user).delete()
        return Response(status=204)
    except Employee.DoesNotExist:
        return Response({'error': 'Permission denied'}, status=403)
    except CounselorAnnouncement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


def _get_trainer_for_request(request):
    emp = Employee.objects.filter(user=request.user).first()
    if emp and (emp.designation or '').strip().lower() in ['trainer', 'mentor']:
        return emp
    return None


class TrainerAnnouncementListView(generics.ListAPIView):
    serializer_class = CounselorAnnouncementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        trainer = _get_trainer_for_request(self.request)
        if not trainer:
            return CounselorAnnouncement.objects.none()
        return CounselorAnnouncement.objects.filter(created_by=self.request.user).order_by('-created_at')


class TrainerAnnouncementCreateView(generics.CreateAPIView):
    serializer_class = CounselorAnnouncementSerializer
    permission_classes = [IsAuthenticated]

    def get_serializer(self, *args, **kwargs):
        if 'data' in kwargs:
            data = kwargs['data'].copy()
            data.pop('specific_student_ids', None)
            kwargs['data'] = data
        return super().get_serializer(*args, **kwargs)

    def perform_create(self, serializer):
        trainer = _get_trainer_for_request(self.request)
        if not trainer:
            raise PermissionDenied("Only trainers can use this endpoint.")

        recipient_type = self.request.data.get('recipient_type')
        batch_id = self.request.data.get('specific_batch')
        if recipient_type not in ['students', 'specific_batch', 'specific_student']:
            raise PermissionDenied("Select an announcement audience.")
        if recipient_type != 'students' and not batch_id:
            raise PermissionDenied("Select a batch for trainer announcement.")

        batch = None
        if batch_id:
            batch = Batches.objects.filter(
                id=batch_id,
            ).filter(Q(faculty=trainer) | Q(trainer_assignments__trainer=trainer)).distinct().first()
        if recipient_type != 'students' and not batch:
            raise PermissionDenied("You can announce only to your own batches.")

        announcement = serializer.save(
            created_by=self.request.user,
            branch=trainer.branch,
            specific_batch=batch if recipient_type != 'students' else None,
            is_important=recipient_type == 'important' or self.request.data.get('announcement_type') == 'important',
        )
        specific_student_ids = self.request.data.get('specific_student_ids', [])
        if isinstance(specific_student_ids, str):
            specific_student_ids = [sid for sid in specific_student_ids.split(',') if sid]

        if recipient_type == 'specific_student':
            students = Students.objects.filter(
                id__in=specific_student_ids,
                assigned_batch=batch,
            ).filter(Q(assigned_staff=trainer) | Q(assigned_batch__faculty=trainer)).distinct()
            if not students.exists():
                raise PermissionDenied("Select at least one student from this batch.")
            announcement.specific_students.set(students)
        else:
            announcement.specific_students.clear()

        _push_student_announcement(announcement, 'trainer')

        return announcement


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def trainer_update_announcement(request, pk):
    trainer = _get_trainer_for_request(request)
    if not trainer:
        return Response({'error': 'Permission denied'}, status=403)

    try:
        ann = CounselorAnnouncement.objects.get(id=pk, created_by=request.user)
    except CounselorAnnouncement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)

    recipient_type = request.data.get('recipient_type', ann.recipient_type)
    batch_id = request.data.get('specific_batch') or ann.specific_batch_id
    batch = None
    if batch_id:
        batch = Batches.objects.filter(id=batch_id).filter(
            Q(faculty=trainer) | Q(trainer_assignments__trainer=trainer)
        ).distinct().first()
    if recipient_type not in ['students', 'specific_batch', 'specific_student'] or (recipient_type != 'students' and not batch):
        return Response({'error': 'Select one of your batches.'}, status=400)

    serializer_data = request.data.copy()
    serializer_data.pop('specific_student_ids', None)
    serializer = CounselorAnnouncementSerializer(ann, data=serializer_data, partial=True)
    if not serializer.is_valid():
        return Response(serializer.errors, status=400)
    ann = serializer.save(
        branch=trainer.branch,
        specific_batch=batch if recipient_type != 'students' else None,
        is_important=request.data.get('announcement_type', ann.announcement_type) == 'important',
    )

    specific_student_ids = request.data.get('specific_student_ids', [])
    if isinstance(specific_student_ids, str):
        specific_student_ids = [sid for sid in specific_student_ids.split(',') if sid]

    if recipient_type == 'specific_student':
        students = Students.objects.filter(
            id__in=specific_student_ids,
            assigned_batch=batch,
        ).filter(Q(assigned_staff=trainer) | Q(assigned_batch__faculty=trainer)).distinct()
        if not students.exists():
            return Response({'error': 'Select at least one student from this batch.'}, status=400)
        ann.specific_students.set(students)
    else:
        ann.specific_students.clear()

    return Response(CounselorAnnouncementSerializer(ann).data)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def trainer_toggle_announcement(request, pk):
    trainer = _get_trainer_for_request(request)
    if not trainer:
        return Response({'error': 'Permission denied'}, status=403)
    try:
        ann = CounselorAnnouncement.objects.get(id=pk, created_by=request.user)
        ann.is_published = not ann.is_published
        ann.save()
        if ann.is_published:
            _push_student_announcement(ann, 'trainer')
        return Response({'is_published': ann.is_published})
    except CounselorAnnouncement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def trainer_delete_announcement(request, pk):
    trainer = _get_trainer_for_request(request)
    if not trainer:
        return Response({'error': 'Permission denied'}, status=403)
    try:
        CounselorAnnouncement.objects.get(id=pk, created_by=request.user).delete()
        return Response(status=204)
    except CounselorAnnouncement.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trainer_announcement_batches(request):
    trainer = _get_trainer_for_request(request)
    if not trainer:
        return Response({'error': 'Permission denied'}, status=403)

    batches = Batches.objects.filter(faculty=trainer).select_related('course_name').order_by('batch_number')
    return Response([
        {
            'id': batch.id,
            'batch_number': batch.batch_number,
            'batch_code': batch.batch_code,
            'batch_timing': batch.batch_timing,
            'course_name': batch.course_name.course_name if batch.course_name else '',
            'display_text': f"{batch.batch_code or batch.batch_number} - {batch.course_name.course_name if batch.course_name else 'Course'} - {batch.batch_timing}",
        }
        for batch in batches
    ])


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def trainer_announcement_students(request):
    trainer = _get_trainer_for_request(request)
    if not trainer:
        return Response({'error': 'Permission denied'}, status=403)

    batch_id = request.query_params.get('batch')
    students = active_students_for_staff(trainer)
    if batch_id:
        students = students.filter(assigned_batch_id=batch_id)

    return Response([
        {
            'id': student.id,
            'student_id': student.student_id,
            'name': f"{student.first_name} {student.last_name or ''}".strip(),
            'batch_id': student.assigned_batch_id,
            'batch_number': student.assigned_batch.batch_number if student.assigned_batch else '',
            'batch_code': student.assigned_batch.batch_code if student.assigned_batch else '',
        }
        for student in students.select_related('assigned_batch').order_by('first_name', 'student_id')
    ])



# -- BRANCH ANNOUNCEMENTS (for mentor & student) -------------------------------
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def branch_announcements(request):
    try:
        user = request.user
        branch = None
        allowed_types = ['all']

        student = Students.objects.filter(user=user).first()
        if student:
            branch = student.branch
            allowed_types = ['all', 'students']
        else:
            emp = Employee.objects.filter(user=user).first()
            if emp:
                branch = emp.branch
                if emp.designation.lower() in ['mentor', 'trainer']:
                    allowed_types = ['all', 'mentors', 'staff']
                elif emp.designation.lower() == 'counselor':
                    allowed_types = ['all', 'counselors', 'staff']

        if not branch:
            return Response({'results': []})

        announcements = Announcement.objects.filter(
            is_published=True,
            recipient_type__in=allowed_types
        ).order_by('-created_at')

        visible = []
        for ann in announcements:
            creator_emp = Employee.objects.filter(user=ann.created_by).first()
            if creator_emp and (creator_emp.branch or '').strip().lower() == branch.strip().lower():
                visible.append(ann)

        serializer = AnnouncementSerializer(visible, many=True)
        return Response({'results': serializer.data, 'count': len(visible)})

    except Exception as e:
        logger.exception("Unhandled exception in branch_announcements")
        return Response({
            'error': 'Branch announcements retrieval failed',
            'details': str(e),
            'view': 'branch_announcements'
        }, status=500)
# -- COUNSELOR FORM HELPERS ----------------------------------------------------
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_branch_batches(request):
    """Return batches in counselor's branch with trainer name for the announcement form."""
    try:
        emp = Employee.objects.get(user=request.user, designation='counselor')
        from connect.models import Batches
        
        # Fetch batches with related faculty (trainer) and course_name
        batches = Batches.objects.filter(branch=emp.branch).select_related('faculty', 'course_name')
        
        data = []
        for batch in batches:
            # Get trainer/faculty name
            trainer_name = "No trainer assigned"
            if batch.faculty:
                trainer_name = f"{batch.faculty.first_name} {batch.faculty.last_name or ''}".strip()
            
            # Get course name
            course_name = batch.course_name.course_name if batch.course_name else "—"
            
            # Get timing display
            timing_display = batch.get_batch_timing_display() if hasattr(batch, 'get_batch_timing_display') else batch.batch_timing
            
            data.append({
                'id': batch.id,
                'batch_number': batch.batch_number,
                'batch_code': batch.batch_code,
                'batch_timing': timing_display or batch.batch_timing,
                'trainer_name': trainer_name,
                'course_name': course_name,
                'display_text': f"{batch.batch_code or batch.batch_number} — {course_name} (Trainer: {trainer_name}) — {timing_display or batch.batch_timing}"
            })
        
        print(f"? Returning {len(data)} batches with trainer names")  # Debug log
        return Response(data)
        
    except Employee.DoesNotExist:
        return Response({'error': 'Permission denied'}, status=403)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def counselor_branch_students(request):
    """Return only active students (not fully completed) in counselor's branch.
    Partially completed (reassigned) students ARE included — they are still active.
    """
    try:
        emp = Employee.objects.get(user=request.user, designation='counselor')
        all_students = active_students_for_branch(emp.branch)

        batch_id = request.query_params.get('batch')
        if batch_id:
            all_students = all_students.filter(assigned_batch_id=batch_id)

        active = [
            {
                'id':         s.id,
                'name':       f'{s.first_name} {s.last_name}'.strip(),
                'student_id': s.student_id,
            }
            for s in all_students.order_by('first_name', 'student_id')
        ]

        return Response(active)
    except Employee.DoesNotExist:
        return Response({'error': 'Permission denied'}, status=403)



# -- COURSE TYPES --------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def course_type_list(request):
    """List all active course types — used in dropdowns."""
    from connect.models import CourseType
    qs = CourseType.objects.filter(is_active=True).order_by('name')
    data = [{'id': ct.id, 'name': ct.name, 'value': ct.value} for ct in qs]
    return Response(data)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def admin_course_types(request):
    from connect.models import CourseType

    if request.method == 'GET':
        qs = CourseType.objects.all().order_by('name')
        data = [
            {
                'id': ct.id,
                'name': ct.name,
                'value': ct.value,
                'is_active': ct.is_active,
                'created_at': ct.created_at,
            }
            for ct in qs
        ]
        return Response(data)

    name = request.data.get('name', '').strip()
    value = request.data.get('value', '').strip().lower().replace(' ', '_')

    if not name:
        return Response({'error': 'Name is required'}, status=400)

    if not value:
        value = name.lower().replace(' ', '_').replace('&', 'and').replace('/', '_')

    value = value.replace('/', '_')

    if CourseType.objects.filter(value=value).exists():
        return Response({'error': 'A course type with this value already exists'}, status=400)

    if CourseType.objects.filter(name__iexact=name).exists():
        return Response({'error': 'A course type with this name already exists'}, status=400)

    ct = CourseType.objects.create(
        name=name,
        value=value,
        is_active=True
    )

    return Response({
        'id': ct.id,
        'name': ct.name,
        'value': ct.value,
        'is_active': ct.is_active,
        'created_at': ct.created_at,
    }, status=201)
@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def admin_course_type_detail(request, pk):
    """Admin: toggle active / delete a course type."""
    from connect.models import CourseType
    try:
        ct = CourseType.objects.get(pk=pk)
    except CourseType.DoesNotExist:
        return Response({'error': 'Not found'}, status=404)

    if request.method == 'DELETE':
        ct.delete()
        return Response(status=204)

    # PATCH — toggle is_active or rename
    if 'is_active' in request.data:
        ct.is_active = request.data['is_active']
    if 'name' in request.data:
        ct.name = request.data['name'].strip()
    ct.save()
    return Response({'id': ct.id, 'name': ct.name, 'value': ct.value, 'is_active': ct.is_active})
