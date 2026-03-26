import csv
import json
import re

from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.decorators import login_required, user_passes_test
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.core.exceptions import ValidationError
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from .models import (
    Admin,
    Teacher,
    Student,
    Exam,
    Question,
    StudentAnswer,
    CheatingEvent,
    CheatingImage,
    CheatingAudio,
    Department,
)
from .system_config import get_system_config, save_system_config


DEPARTMENT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9&()./\- ]*[A-Za-z0-9)]$")
STUDENT_VERIFICATION_FILTERS = {choice for choice, _ in Student.IdProofStatus.choices} | {"all"}
STUDENT_REVIEW_ACTIONS = {"approve", "reject"}
REVIEW_NOTES_MAX_LENGTH = 500
SYSTEM_CONFIG_LIMITS = {
    "max_warnings": (1, 20, "Maximum warnings"),
    "grace_period": (0, 60, "Grace period"),
    "cooldown": (1, 60, "Detection cooldown"),
}


def is_admin_user(user):
    return user.is_authenticated and Admin.objects.filter(user=user, is_active=True).exists()


def is_teacher_user(user):
    return user.is_authenticated and Teacher.objects.filter(user=user, is_active=True).exists()

# =========================================================
# ADMIN DASHBOARD
# =========================================================
def _rounded_average(queryset, field_name="percentage_score"):
    value = queryset.aggregate(avg_value=Avg(field_name))["avg_value"] or 0
    return round(value, 2)


def _percentage(part, whole):
    if not whole:
        return 0.0
    return round((part / whole) * 100, 2)


def _normalize_compact_text(value):
    return " ".join((value or "").split())


def _normalize_department_name(name):
    return _normalize_compact_text(name)


def _validate_department_name(name):
    normalized_name = _normalize_department_name(name)

    if not normalized_name:
        raise ValidationError("Enter a department name before saving.")
    if len(normalized_name) < 2:
        raise ValidationError("Department name must be at least 2 characters long.")
    if len(normalized_name) > 100:
        raise ValidationError("Department name cannot be longer than 100 characters.")
    if not re.search(r"[A-Za-z]", normalized_name):
        raise ValidationError("Department name must contain at least one letter.")
    if not DEPARTMENT_NAME_PATTERN.fullmatch(normalized_name):
        raise ValidationError(
            "Use only letters, numbers, spaces, and & ( ) . / - in department names."
        )

    return normalized_name


def _validate_positive_integer(raw_value, field_label, min_value=1, max_value=None):
    try:
        value = int(str(raw_value).strip())
    except (AttributeError, TypeError, ValueError):
        raise ValidationError(f"{field_label} must be a whole number.")

    if value < min_value:
        raise ValidationError(f"{field_label} must be at least {min_value}.")
    if max_value is not None and value > max_value:
        raise ValidationError(f"{field_label} cannot be more than {max_value}.")
    return value


def _validate_review_notes(action, notes):
    normalized_notes = _normalize_compact_text(notes)

    if len(normalized_notes) > REVIEW_NOTES_MAX_LENGTH:
        raise ValidationError(
            f"Review note cannot be longer than {REVIEW_NOTES_MAX_LENGTH} characters."
        )
    if action == "reject" and len(normalized_notes) < 10:
        raise ValidationError("Add a rejection reason with at least 10 characters.")

    return normalized_notes


def _validate_admin_settings_payload(post_data):
    validated_config = {}
    for field_name, (min_value, max_value, label) in SYSTEM_CONFIG_LIMITS.items():
        validated_config[field_name] = _validate_positive_integer(
            post_data.get(field_name),
            label,
            min_value=min_value,
            max_value=max_value,
        )

    for field_name in (
        "microphone_monitoring",
        "webcam_monitoring",
        "fullscreen_required",
        "tab_switch_detection",
        "copy_paste_blocking",
        "auto_submit",
    ):
        validated_config[field_name] = field_name in post_data

    if not any(
        validated_config[field_name]
        for field_name in (
            "webcam_monitoring",
            "microphone_monitoring",
            "fullscreen_required",
            "tab_switch_detection",
            "copy_paste_blocking",
        )
    ):
        raise ValidationError("Enable at least one monitoring or exam restriction safeguard.")

    return validated_config


def _admin_context(request, active_page, title, subtitle):
    admin = get_object_or_404(Admin, user=request.user)
    nav_stats = {
        'teachers': Teacher.objects.count(),
        'students': Student.objects.count(),
        'departments': Department.objects.count(),
        'exams': Exam.objects.filter(student__isnull=False).count(),
        'live': Exam.objects.filter(student__isnull=False, status='ongoing').count(),
        'alerts': CheatingEvent.objects.filter(cheating_flag=True).count(),
        'verification_pending': Student.objects.filter(id_proof_status=Student.IdProofStatus.PENDING).count(),
    }
    return {
        'admin': admin,
        'active_page': active_page,
        'page_title': title,
        'page_subtitle': subtitle,
        'nav_stats': nav_stats,
    }


def _department_performance_rows():
    rows = []
    for department in Department.objects.all().order_by('name'):
        attempts = Exam.objects.filter(student__isnull=False, student__department=department)
        completed_attempts = attempts.filter(status='completed')
        pass_count = completed_attempts.filter(percentage_score__gte=40).count()
        rows.append({
            'name': department.name,
            'total_attempts': attempts.count(),
            'completed_attempts': completed_attempts.count(),
            'avg_score': _rounded_average(completed_attempts),
            'pass_rate': _percentage(pass_count, completed_attempts.count()),
            'alerts': CheatingEvent.objects.filter(student__department=department, cheating_flag=True).count(),
        })

    general_attempts = Exam.objects.filter(student__isnull=False, student__department__isnull=True)
    if general_attempts.exists():
        completed_attempts = general_attempts.filter(status='completed')
        pass_count = completed_attempts.filter(percentage_score__gte=40).count()
        rows.append({
            'name': 'General / Unassigned',
            'total_attempts': general_attempts.count(),
            'completed_attempts': completed_attempts.count(),
            'avg_score': _rounded_average(completed_attempts),
            'pass_rate': _percentage(pass_count, completed_attempts.count()),
            'alerts': CheatingEvent.objects.filter(student__department__isnull=True, cheating_flag=True).count(),
        })
    return rows


def _exam_performance_rows(limit=None):
    rows = []
    paper_templates = (
        Exam.objects.filter(student__isnull=True)
        .select_related('teacher__department')
        .order_by('-date', '-time', '-created_at')
    )

    for paper in paper_templates:
        attempts = Exam.objects.filter(student__isnull=False, exam_name=paper.exam_name, teacher=paper.teacher)
        completed_attempts = attempts.filter(status='completed')
        rows.append({
            'paper': paper,
            'teacher_name': paper.teacher.name if paper.teacher else 'Not assigned',
            'department_name': paper.teacher.department.name if paper.teacher and paper.teacher.department else 'General',
            'attempt_count': attempts.count(),
            'completed_count': completed_attempts.count(),
            'active_count': attempts.filter(status='ongoing').count(),
            'avg_score': _rounded_average(completed_attempts),
            'pass_rate': _percentage(completed_attempts.filter(percentage_score__gte=40).count(), completed_attempts.count()),
            'alerts': CheatingEvent.objects.filter(exam__in=attempts, cheating_flag=True).count(),
        })

    return rows[:limit] if limit else rows


def _live_exam_summary():
    summaries = []
    today = timezone.now().date()
    ongoing_attempts = Exam.objects.filter(student__isnull=False, status='ongoing')
    grouped = ongoing_attempts.values('exam_name', 'teacher__name', 'teacher__department__name').annotate(
        active_students=Count('id')
    ).order_by('exam_name')

    for group in grouped:
        summaries.append({
            'name': group['exam_name'],
            'department': group['teacher__department__name'] or 'General',
            'teacher': group['teacher__name'] or 'Not assigned',
            'active_students': group['active_students'],
            'alerts_today': CheatingEvent.objects.filter(
                exam__exam_name=group['exam_name'],
                timestamp__date=today,
                cheating_flag=True,
            ).count(),
        })
    return summaries


def _violation_type_series():
    stats = (
        CheatingEvent.objects.filter(cheating_flag=True)
        .values('event_type')
        .annotate(total=Count('id'))
        .order_by('-total')
    )
    labels = [(item['event_type'] or 'unknown').replace('_', ' ').title() for item in stats]
    values = [item['total'] for item in stats]
    return labels, values


def _monthly_violation_series():
    stats = (
        CheatingEvent.objects.filter(cheating_flag=True)
        .annotate(month=TruncMonth('timestamp'))
        .values('month')
        .annotate(total=Count('id'))
        .order_by('month')
    )
    labels = [item['month'].strftime('%b %Y') for item in stats]
    values = [item['total'] for item in stats]
    return labels[-6:], values[-6:]


def _repeat_offender_rows(limit=8):
    students = (
        Student.objects.annotate(
            violation_count=Count('cheating_events', filter=Q(cheating_events__cheating_flag=True))
        )
        .filter(violation_count__gt=0)
        .order_by('-violation_count', 'name')[:limit]
    )

    rows = []
    for student in students:
        completed_attempts = Exam.objects.filter(student=student, status='completed')
        rows.append({
            'student': student,
            'violation_count': student.violation_count,
            'completed_count': completed_attempts.count(),
            'avg_score': _rounded_average(completed_attempts),
        })
    return rows


def _csv_response(filename, headers, rows):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return response


@login_required
@user_passes_test(is_admin_user)
def admin_dashboard(request):
    """Exam Cell central monitoring panel."""
    conducted_attempts = Exam.objects.filter(student__isnull=False)
    completed_attempts = conducted_attempts.filter(status='completed')
    recent_alerts = (
        CheatingEvent.objects.filter(cheating_flag=True)
        .select_related('student', 'exam', 'exam__teacher')
        .order_by('-timestamp')[:8]
    )
    recent_exam_activity = (
        conducted_attempts.select_related('student', 'teacher', 'teacher__department')
        .order_by('-created_at')[:8]
    )
    violation_labels, violation_values = _violation_type_series()
    month_labels, month_values = _monthly_violation_series()
    department_rows = _department_performance_rows()

    context = _admin_context(
        request,
        active_page='dashboard',
        title='Admin Dashboard',
        subtitle='Supervisory control center for the Exam Cell.',
    )
    context.update({
        'stats': {
            'teachers': Teacher.objects.count(),
            'students': Student.objects.count(),
            'departments': Department.objects.count(),
            'conducted': conducted_attempts.count(),
            'active': conducted_attempts.filter(status='ongoing').count(),
            'malpractice': CheatingEvent.objects.filter(cheating_flag=True).count(),
            'avg_score': _rounded_average(completed_attempts),
            'scheduled': Exam.objects.filter(student__isnull=True, status='published').count(),
        },
        'ongoing_exams': _live_exam_summary(),
        'recent_alerts': recent_alerts,
        'recent_exam_activity': recent_exam_activity,
        'department_rows': department_rows,
        'violation_labels_json': json.dumps(violation_labels),
        'violation_values_json': json.dumps(violation_values),
        'month_labels_json': json.dumps(month_labels),
        'month_values_json': json.dumps(month_values),
    })
    return render(request, "admin_center_dashboard.html", context)


@login_required
@user_passes_test(is_admin_user)
def manage_teachers(request):
    """Admin page to create, review, and maintain teacher accounts."""
    teachers = Teacher.objects.select_related('department', 'created_by').order_by('name')
    teacher_rows = []
    for teacher in teachers:
        paper_count = Exam.objects.filter(teacher=teacher, student__isnull=True).count()
        live_count = Exam.objects.filter(teacher=teacher, student__isnull=False, status='ongoing').count()
        alert_count = CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True).count()
        teacher_rows.append({
            'teacher': teacher,
            'paper_count': paper_count,
            'live_count': live_count,
            'alert_count': alert_count,
        })

    context = _admin_context(
        request,
        active_page='teachers',
        title='Teacher Management',
        subtitle='Create accounts, assign responsibilities, and supervise teaching staff.',
    )
    context.update({
        'teachers': teacher_rows,
        'department_count': Department.objects.count(),
        'active_teachers': teachers.filter(is_active=True).count(),
        'inactive_teachers': teachers.filter(is_active=False).count(),
    })
    return render(request, "admin_teachers.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_students(request):
    """Admin page to monitor student accounts and exam history."""
    students = Student.objects.select_related('department', 'id_proof_reviewed_by').order_by('name')
    student_rows = []
    for student in students:
        attempts = Exam.objects.filter(student=student)
        completed_attempts = attempts.filter(status='completed')
        student_rows.append({
            'student': student,
            'completed_count': completed_attempts.count(),
            'ongoing_count': attempts.filter(status='ongoing').count(),
            'avg_score': _rounded_average(completed_attempts),
            'warning_count': CheatingEvent.objects.filter(student=student, cheating_flag=True).count(),
            'last_attempt': attempts.order_by('-created_at').first(),
            'verification_label': student.get_id_proof_status_display(),
        })

    context = _admin_context(
        request,
        active_page='students',
        title='Student Management',
        subtitle='Review registrations, risk signals, and academic history for each candidate.',
    )
    context.update({
        'students': student_rows,
        'department_count': Department.objects.filter(students__isnull=False).distinct().count(),
        'completed_students': sum(1 for row in student_rows if row['completed_count'] > 0),
        'watchlist_students': sum(1 for row in student_rows if row['warning_count'] > 0),
        'verified_students': students.filter(id_proof_status=Student.IdProofStatus.APPROVED).count(),
    })
    return render(request, "admin_students.html", context)


@login_required
@user_passes_test(is_admin_user)
def delete_student(request, student_id):
    """Admin view to remove a student account from the platform."""
    if request.method != "POST":
        messages.error(request, "Student removal requires a form submission.")
        return redirect("admin_students")

    student = get_object_or_404(Student.objects.select_related("user"), id=student_id)
    student_name = student.name
    linked_user = student.user

    if linked_user:
        linked_user.delete()
    else:
        student.delete()

    messages.success(request, f"Student '{student_name}' was removed successfully.")
    return redirect("admin_students")


@login_required
@user_passes_test(is_admin_user)
def admin_student_verification(request):
    """Admin page to verify student ID proofs and legitimacy."""
    admin = get_object_or_404(Admin, user=request.user)
    def _verification_redirect(status_value):
        if status_value in STUDENT_VERIFICATION_FILTERS and status_value != "pending":
            return redirect(f"{reverse('admin_student_verification')}?status={status_value}")
        return redirect("admin_student_verification")

    if request.method == "POST":
        status_filter = request.POST.get("return_status", "pending")
        if status_filter not in STUDENT_VERIFICATION_FILTERS:
            status_filter = "pending"

        try:
            student_id = _validate_positive_integer(
                request.POST.get("student_id"),
                "Student selection",
            )
        except ValidationError as exc:
            messages.error(request, exc.message)
            return _verification_redirect(status_filter)

        student = get_object_or_404(Student, id=student_id)
        action = request.POST.get("action")
        if action not in STUDENT_REVIEW_ACTIONS:
            messages.error(request, "Invalid verification action.")
            return _verification_redirect(status_filter)

        try:
            notes = _validate_review_notes(action, request.POST.get("review_notes"))
        except ValidationError as exc:
            messages.error(request, exc.message)
            return _verification_redirect(status_filter)

        if not student.id_proof:
            messages.error(request, f"{student.name} has not uploaded an ID proof yet.")
            return _verification_redirect(status_filter)

        if action == "approve":
            student.id_proof_status = Student.IdProofStatus.APPROVED
            success_message = f"{student.name}'s ID proof was approved."
        elif action == "reject":
            student.id_proof_status = Student.IdProofStatus.REJECTED
            ongoing_attempts = Exam.objects.filter(student=student, status="ongoing")
            ongoing_attempts.update(status="cancelled", completed_at=timezone.now())
            success_message = f"{student.name}'s ID proof was rejected."

        student.id_proof_review_notes = notes or None
        student.id_proof_reviewed_at = timezone.now()
        student.id_proof_reviewed_by = admin
        student.save(
            update_fields=[
                "id_proof_status",
                "id_proof_review_notes",
                "id_proof_reviewed_at",
                "id_proof_reviewed_by",
            ]
        )
        messages.success(request, success_message)
        return _verification_redirect(status_filter)

    status_filter = request.GET.get("status", "pending")
    if status_filter not in STUDENT_VERIFICATION_FILTERS:
        status_filter = "pending"
    students = Student.objects.select_related("department", "id_proof_reviewed_by").order_by("name")

    if status_filter == "all":
        filtered_students = students
    else:
        filtered_students = students.filter(id_proof_status=status_filter)

    student_rows = []
    for student in filtered_students:
        attempts = Exam.objects.filter(student=student)
        student_rows.append(
            {
                "student": student,
                "attempt_count": attempts.count(),
                "warning_count": CheatingEvent.objects.filter(student=student, cheating_flag=True).count(),
                "last_attempt": attempts.order_by("-created_at").first(),
            }
        )

    context = _admin_context(
        request,
        active_page="student_verification",
        title="Student ID Verification",
        subtitle="Approve or reject student ID proofs before secure exam access is enabled.",
    )
    context.update(
        {
            "student_rows": student_rows,
            "selected_status": status_filter,
            "status_filters": [
                {"value": "pending", "label": "Pending", "count": students.filter(id_proof_status=Student.IdProofStatus.PENDING).count()},
                {"value": "approved", "label": "Approved", "count": students.filter(id_proof_status=Student.IdProofStatus.APPROVED).count()},
                {"value": "rejected", "label": "Rejected", "count": students.filter(id_proof_status=Student.IdProofStatus.REJECTED).count()},
                {"value": "not_uploaded", "label": "Not Uploaded", "count": students.filter(id_proof_status=Student.IdProofStatus.NOT_UPLOADED).count()},
                {"value": "all", "label": "All", "count": students.count()},
            ],
            "pending_count": students.filter(id_proof_status=Student.IdProofStatus.PENDING).count(),
            "approved_count": students.filter(id_proof_status=Student.IdProofStatus.APPROVED).count(),
            "rejected_count": students.filter(id_proof_status=Student.IdProofStatus.REJECTED).count(),
            "missing_count": students.filter(id_proof_status=Student.IdProofStatus.NOT_UPLOADED).count(),
        }
    )
    return render(request, "admin_student_verification.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_exam_monitoring(request):
    """Admin page to review all scheduled and active exams."""
    exam_rows = _exam_performance_rows()
    ongoing_attempts = (
        Exam.objects.filter(student__isnull=False, status='ongoing')
        .select_related('student', 'teacher', 'teacher__department')
        .order_by('-started_at')
    )

    context = _admin_context(
        request,
        active_page='exams',
        title='Exam Monitoring',
        subtitle='Track scheduled papers, live sessions, and institution-wide exam execution.',
    )
    context.update({
        'exam_rows': exam_rows,
        'ongoing_attempts': ongoing_attempts,
    })
    return render(request, "admin_exams.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_malpractice_review(request):
    """Admin page to review AI-detected malpractice incidents."""
    events = (
        CheatingEvent.objects.filter(cheating_flag=True)
        .select_related('student', 'exam', 'exam__teacher', 'exam__teacher__department')
        .prefetch_related('images', 'audios')
        .order_by('-timestamp')
    )
    type_labels, type_values = _violation_type_series()

    context = _admin_context(
        request,
        active_page='malpractice_reports',
        title='AI Malpractice Monitoring',
        subtitle='Investigate warnings, review flagged sessions, and monitor proctoring quality.',
    )
    context.update({
        'events': events,
        'high_severity_count': events.filter(severity='high').count(),
        'medium_severity_count': events.filter(severity='medium').count(),
        'low_severity_count': events.filter(severity='low').count(),
        'type_labels_json': json.dumps(type_labels),
        'type_values_json': json.dumps(type_values),
    })
    return render(request, "admin_malpractice_reports.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_evidence_viewer(request):
    """Admin page to inspect images, audio, and logs attached to malpractice incidents."""
    image_records = (
        CheatingImage.objects.filter(
            event__cheating_flag=True,
            event__student__isnull=False,
            event__exam__isnull=False,
        )
        .exclude(image='')
        .select_related('event', 'event__student', 'event__exam', 'event__exam__teacher')
        .order_by('-timestamp')[:60]
    )
    audio_records = (
        CheatingAudio.objects.filter(
            event__cheating_flag=True,
            event__student__isnull=False,
            event__exam__isnull=False,
        )
        .exclude(audio='')
        .select_related('event', 'event__student', 'event__exam', 'event__exam__teacher')
        .order_by('-timestamp')[:30]
    )

    context = _admin_context(
        request,
        active_page='evidence_viewer',
        title='Malpractice Evidence Viewer',
        subtitle='Inspect time-stamped evidence captured during suspicious activity.',
    )
    context.update({
        'image_records': image_records,
        'audio_records': audio_records,
        'image_count': CheatingImage.objects.filter(
            event__cheating_flag=True,
            event__student__isnull=False,
            event__exam__isnull=False,
        ).exclude(image='').count(),
        'audio_count': CheatingAudio.objects.filter(
            event__cheating_flag=True,
            event__student__isnull=False,
            event__exam__isnull=False,
        ).exclude(audio='').count(),
    })
    return render(request, "admin_evidence_viewer.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_performance_analytics(request):
    """Admin page for institution-level performance analytics."""
    completed_attempts = Exam.objects.filter(student__isnull=False, status='completed')
    department_rows = _department_performance_rows()
    exam_rows = sorted(_exam_performance_rows(), key=lambda row: row['avg_score'], reverse=True)

    context = _admin_context(
        request,
        active_page='performance_analytics',
        title='Performance Analytics',
        subtitle='Measure student outcomes across departments, teachers, and exam papers.',
    )
    context.update({
        'overall_average': _rounded_average(completed_attempts),
        'pass_rate': _percentage(completed_attempts.filter(percentage_score__gte=40).count(), completed_attempts.count()),
        'department_rows': department_rows,
        'exam_rows': exam_rows[:10],
        'dept_labels_json': json.dumps([row['name'] for row in department_rows]),
        'dept_avg_json': json.dumps([row['avg_score'] for row in department_rows]),
        'exam_labels_json': json.dumps([row['paper'].exam_name for row in exam_rows[:8]]),
        'exam_avg_json': json.dumps([row['avg_score'] for row in exam_rows[:8]]),
    })
    return render(request, "admin_performance_analytics.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_malpractice_trends(request):
    """Admin page for cheating trend and offender analysis."""
    month_labels, month_values = _monthly_violation_series()
    type_labels, type_values = _violation_type_series()
    department_rows = _department_performance_rows()

    context = _admin_context(
        request,
        active_page='malpractice_trends',
        title='Malpractice Trend Analysis',
        subtitle='Spot repeated patterns, departments under pressure, and frequent offenders.',
    )
    context.update({
        'type_labels_json': json.dumps(type_labels),
        'type_values_json': json.dumps(type_values),
        'month_labels_json': json.dumps(month_labels),
        'month_values_json': json.dumps(month_values),
        'dept_labels_json': json.dumps([row['name'] for row in department_rows]),
        'dept_alerts_json': json.dumps([row['alerts'] for row in department_rows]),
        'repeat_offenders': _repeat_offender_rows(),
    })
    return render(request, "admin_malpractice_trends.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_reports(request):
    """Admin page for institutional reporting and exports."""
    completed_attempts = (
        Exam.objects.filter(student__isnull=False, status='completed')
        .select_related('student', 'teacher')
        .order_by('-completed_at')
    )
    context = _admin_context(
        request,
        active_page='reports',
        title='Exam Reports',
        subtitle='Generate institutional result, performance, and malpractice reports.',
    )
    context.update({
        'completed_attempts': completed_attempts[:12],
        'total_completed': completed_attempts.count(),
        'average_score': _rounded_average(completed_attempts),
        'malpractice_total': CheatingEvent.objects.filter(cheating_flag=True).count(),
    })
    return render(request, "admin_reports.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_export_results_report(request):
    attempts = (
        Exam.objects.filter(student__isnull=False)
        .select_related('student', 'teacher')
        .order_by('-created_at')
    )
    rows = [
        [
            attempt.exam_name,
            attempt.student.name if attempt.student else '',
            attempt.student.email if attempt.student else '',
            attempt.teacher.name if attempt.teacher else '',
            attempt.status,
            attempt.correct_answers,
            attempt.total_questions,
            attempt.percentage_score or 0,
            attempt.warning_count,
        ]
        for attempt in attempts
    ]
    return _csv_response(
        'exam_results_report.csv',
        ['Exam', 'Student', 'Email', 'Teacher', 'Status', 'Correct Answers', 'Total Questions', 'Score %', 'Warnings'],
        rows,
    )


@login_required
@user_passes_test(is_admin_user)
def admin_export_malpractice_report(request):
    events = (
        CheatingEvent.objects.filter(cheating_flag=True)
        .select_related('student', 'exam', 'exam__teacher')
        .order_by('-timestamp')
    )
    rows = [
        [
            event.timestamp,
            event.student.name if event.student else '',
            event.exam.exam_name if event.exam else '',
            event.exam.teacher.name if event.exam and event.exam.teacher else '',
            event.event_type,
            event.severity,
            event.tab_switch_count,
            event.description,
        ]
        for event in events
    ]
    return _csv_response(
        'malpractice_report.csv',
        ['Timestamp', 'Student', 'Exam', 'Teacher', 'Violation Type', 'Severity', 'Tab Switches', 'Description'],
        rows,
    )


@login_required
@user_passes_test(is_admin_user)
def admin_export_performance_report(request):
    rows = [
        [
            row['name'],
            row['total_attempts'],
            row['completed_attempts'],
            row['avg_score'],
            row['pass_rate'],
            row['alerts'],
        ]
        for row in _department_performance_rows()
    ]
    return _csv_response(
        'performance_analytics_report.csv',
        ['Department', 'Attempts', 'Completed', 'Average Score', 'Pass Rate', 'Alerts'],
        rows,
    )


@login_required
@user_passes_test(is_admin_user)
def admin_departments(request):
    """Admin page to create and review departments used across the system."""
    if request.method == "POST":
        action = request.POST.get("action", "create")

        if action == "delete":
            department = get_object_or_404(Department, pk=request.POST.get("department_id"))
            teacher_count = Teacher.objects.filter(department=department).count()
            student_count = Student.objects.filter(department=department).count()

            if teacher_count or student_count:
                messages.error(
                    request,
                    (
                        f"Department '{department.name}' cannot be deleted because it is assigned to "
                        f"{teacher_count} teacher(s) and {student_count} student(s)."
                    ),
                )
                return redirect('admin_departments')

            department_name = department.name
            department.delete()
            messages.success(request, f"Department '{department_name}' deleted successfully.")
            return redirect('admin_departments')

        try:
            department_name = _validate_department_name(request.POST.get('department_name'))
        except ValidationError as exc:
            messages.error(request, exc.message)
            return redirect('admin_departments')

        normalized_key = department_name.casefold()
        department_id = request.POST.get("department_id")
        department_to_update = None

        if action == "update":
            department_to_update = get_object_or_404(Department, pk=department_id)

        existing_department = next(
            (
                department
                for department in Department.objects.only('id', 'name')
                if (
                    _normalize_department_name(department.name).casefold() == normalized_key
                    and (not department_to_update or department.id != department_to_update.id)
                )
            ),
            None,
        )

        if existing_department:
            messages.info(
                request,
                f"Department '{existing_department.name}' already exists.",
            )
            return redirect('admin_departments')

        if department_to_update:
            previous_name = department_to_update.name
            department_to_update.name = department_name
            department_to_update.save(update_fields=["name"])
            messages.success(
                request,
                f"Department '{previous_name}' updated to '{department_name}' successfully.",
            )
        else:
            Department.objects.create(name=department_name)
            messages.success(request, f"Department '{department_name}' added successfully.")
        return redirect('admin_departments')

    departments = Department.objects.annotate(
        teacher_count=Count('teacher', distinct=True),
        student_count=Count('students', distinct=True),
    ).order_by('name')

    context = _admin_context(
        request,
        active_page='departments',
        title='Department Management',
        subtitle='Create departments and monitor where teachers and students are mapped.',
    )
    context.update({
        'departments': departments,
        'departments_with_teachers': departments.filter(teacher_count__gt=0).count(),
        'departments_with_students': departments.filter(student_count__gt=0).count(),
    })
    return render(request, "admin_departments.html", context)


@login_required
@user_passes_test(is_admin_user)
def admin_settings(request):
    """Admin page to manage system-wide proctoring defaults."""
    config = get_system_config()
    if request.method == "POST":
        try:
            updated_config = save_system_config(_validate_admin_settings_payload(request.POST))
        except ValidationError as exc:
            messages.error(request, exc.message)
            return redirect('admin_settings')
        messages.success(request, "System configuration updated successfully.")
        return redirect('admin_settings')

    context = _admin_context(
        request,
        active_page='settings',
        title='System Configuration',
        subtitle='Configure global proctoring rules, warning thresholds, and monitoring defaults.',
    )
    context.update({
        'config': config,
    })
    return render(request, "admin_settings.html", context)


@login_required
@user_passes_test(is_admin_user)
def delete_teacher(request, teacher_id):
    """Admin view to delete a teacher."""
    if request.method != "POST":
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
        return JsonResponse({'success': False, 'error': 'Invalid request source.'}, status=400)

    teacher = get_object_or_404(Teacher, id=teacher_id)
    if teacher.user:
        teacher.user.delete()
    else:
        teacher.delete()
    return JsonResponse({'success': True, 'message': 'Teacher deleted successfully'})


@login_required
@user_passes_test(is_admin_user)
def toggle_teacher_status(request, teacher_id):
    """Admin view to toggle teacher active status."""
    if request.method != "POST":
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
        return JsonResponse({'success': False, 'error': 'Invalid request source.'}, status=400)

    teacher = get_object_or_404(Teacher, id=teacher_id)
    teacher.is_active = not teacher.is_active
    teacher.save(update_fields=['is_active'])

    if teacher.user:
        teacher.user.is_active = teacher.is_active
        teacher.user.save(update_fields=['is_active'])

    return JsonResponse({
        'success': True,
        'is_active': teacher.is_active,
        'message': f'Teacher {"activated" if teacher.is_active else "deactivated"} successfully'
    })

# =========================================================
# TEACHER DASHBOARD
# =========================================================
def _teacher_nav_stats(teacher):
    paper_templates = Exam.objects.filter(teacher=teacher, student__isnull=True)
    attempts = Exam.objects.filter(teacher=teacher, student__isnull=False)
    return {
        'papers': paper_templates.count(),
        'question_bank': Question.objects.filter(teacher=teacher, exam__isnull=True).count(),
        'scheduled': paper_templates.filter(status='published').count(),
        'ongoing': attempts.filter(status='ongoing').count(),
        'completed': attempts.filter(status='completed').count(),
        'alerts': CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True).count(),
    }


def _teacher_context(request, teacher, active_page, title, subtitle):
    return {
        'teacher': teacher,
        'active_page': active_page,
        'page_title': title,
        'page_subtitle': subtitle,
        'nav_stats': _teacher_nav_stats(teacher),
    }


def _normalize_free_text(value):
    return " ".join((value or "").strip().lower().split())


def _grade_question_answer(question, answer):
    submitted = (answer or "").strip()
    expected = (question.correct_answer or "").strip()

    if question.question_type == 'mcq':
        is_correct = submitted.upper() == expected.upper()
    elif question.question_type == 'one_word':
        is_correct = _normalize_free_text(submitted) == _normalize_free_text(expected)
    else:
        is_correct = _normalize_free_text(submitted) == _normalize_free_text(expected)

    marks = question.marks if is_correct else 0
    return is_correct, marks


def _recalculate_exam_attempt(exam):
    answers = StudentAnswer.objects.filter(exam=exam)
    if not exam.total_questions:
        exam.total_questions = Question.objects.filter(exam=exam).count() or answers.count()
    exam.correct_answers = answers.filter(is_correct=True).count()
    exam.calculate_percentage()


@login_required
@user_passes_test(is_teacher_user)
def teacher_dashboard(request):
    """Teacher control center."""
    teacher = get_object_or_404(Teacher.objects.select_related('department'), user=request.user)
    papers = Exam.objects.filter(teacher=teacher, student__isnull=True).select_related('department').order_by('-created_at')
    attempts = Exam.objects.filter(teacher=teacher, student__isnull=False).select_related('student', 'department').order_by('-created_at')
    completed_attempts = attempts.filter(status='completed')
    recent_alerts = (
        CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True)
        .select_related('student', 'exam')
        .order_by('-timestamp')[:6]
    )

    exam_rows = []
    for paper in papers[:6]:
        paper_attempts = attempts.filter(exam_name=paper.exam_name)
        completed = paper_attempts.filter(status='completed')
        exam_rows.append({
            'paper': paper,
            'attempt_count': paper_attempts.count(),
            'ongoing_count': paper_attempts.filter(status='ongoing').count(),
            'avg_score': _rounded_average(completed),
        })

    passed = completed_attempts.filter(percentage_score__gte=40).count()
    failed = completed_attempts.filter(percentage_score__lt=40).count()

    context = _teacher_context(
        request,
        teacher,
        active_page='dashboard',
        title='Teacher Dashboard',
        subtitle='Main control panel for conducting, monitoring, and reviewing exams.',
    )
    context.update({
        'papers_count': papers.count(),
        'upcoming_exams': papers.filter(status='published', date__gte=timezone.now().date()).order_by('date', 'time')[:6],
        'active_exams': attempts.filter(status='ongoing')[:6],
        'completed_count': completed_attempts.count(),
        'malpractice_total': CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True).count(),
        'recent_alerts': recent_alerts,
        'recent_activity': attempts[:8],
        'exam_rows': exam_rows,
        'students_count': attempts.values('student_id').distinct().count(),
        'pass_fail_data': [passed, failed],
        'average_score': _rounded_average(completed_attempts),
    })
    return render(request, "teacher_dashboard.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_profile(request):
    """View and update teacher profile plus password."""
    teacher = get_object_or_404(Teacher.objects.select_related('department'), user=request.user)
    if request.method == "POST":
        action = request.POST.get('action', 'profile')
        if action == 'profile':
            teacher.name = (request.POST.get('name') or teacher.name).strip() or teacher.name
            teacher.phone = (request.POST.get('phone') or '').strip() or None
            teacher.subjects = (request.POST.get('subjects') or teacher.subjects).strip() or teacher.subjects
            teacher.save(update_fields=['name', 'phone', 'subjects'])
            if teacher.user:
                teacher.user.first_name = teacher.name
                teacher.user.save(update_fields=['first_name'])
            messages.success(request, "Profile updated successfully.")
            return redirect('teacher_profile')

        current_password = request.POST.get('current_password') or ''
        new_password = request.POST.get('new_password') or ''
        confirm_password = request.POST.get('confirm_password') or ''

        if not request.user.check_password(current_password):
            messages.error(request, "Current password is incorrect.")
            return redirect('teacher_profile')
        if new_password != confirm_password:
            messages.error(request, "New password and confirmation do not match.")
            return redirect('teacher_profile')

        try:
            validate_password(new_password, user=request.user)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect('teacher_profile')

        request.user.set_password(new_password)
        request.user.save()
        update_session_auth_hash(request, request.user)
        messages.success(request, "Password changed successfully.")
        return redirect('teacher_profile')

    context = _teacher_context(
        request,
        teacher,
        active_page='profile',
        title='Profile Management',
        subtitle='Review teacher details assigned by the Exam Cell and update allowed fields.',
    )
    return render(request, "teacher_profile.html", context)


@login_required
@user_passes_test(is_teacher_user)
def question_bank(request):
    """Reusable teacher-owned question bank."""
    teacher = get_object_or_404(Teacher, user=request.user)
    edit_question = None

    if request.method == "POST":
        action = request.POST.get('action', 'save')

        if action == 'delete':
            question = get_object_or_404(Question, id=request.POST.get('question_id'), teacher=teacher, exam__isnull=True)
            question.delete()
            messages.success(request, "Question removed from the bank.")
            return redirect('teacher_question_bank')

        question_id = request.POST.get('question_id')
        question = (
            Question.objects.filter(id=question_id, teacher=teacher, exam__isnull=True).first()
            if question_id else Question(teacher=teacher)
        )
        question.text = (request.POST.get('text') or '').strip()
        question.question_type = request.POST.get('question_type', 'mcq')
        question.topic = (request.POST.get('topic') or '').strip() or None
        question.difficulty = request.POST.get('difficulty', 'medium')
        question.marks = max(1, int(request.POST.get('marks') or 1))
        question.correct_answer = (request.POST.get('correct_answer') or '').strip()
        question.option_a = (request.POST.get('option_a') or '').strip() or None
        question.option_b = (request.POST.get('option_b') or '').strip() or None
        question.option_c = (request.POST.get('option_c') or '').strip() or None
        question.option_d = (request.POST.get('option_d') or '').strip() or None
        question.exam = None

        if not question.text or not question.correct_answer:
            messages.error(request, "Question text and answer are required.")
            return redirect('teacher_question_bank')
        if question.question_type == 'mcq':
            if not all([question.option_a, question.option_b, question.option_c, question.option_d]):
                messages.error(request, "MCQ bank entries need all four options.")
                return redirect('teacher_question_bank')
            question.correct_answer = question.correct_answer.upper()
            if question.correct_answer not in {'A', 'B', 'C', 'D'}:
                messages.error(request, "MCQ correct answer must be A, B, C, or D.")
                return redirect('teacher_question_bank')
        else:
            question.option_a = None
            question.option_b = None
            question.option_c = None
            question.option_d = None

        question.save()
        messages.success(request, "Question bank updated successfully.")
        return redirect('teacher_question_bank')

    edit_id = request.GET.get('edit')
    if edit_id:
        edit_question = Question.objects.filter(id=edit_id, teacher=teacher, exam__isnull=True).first()

    bank_questions = Question.objects.filter(teacher=teacher, exam__isnull=True).order_by('topic', '-updated_at')
    context = _teacher_context(
        request,
        teacher,
        active_page='question_bank',
        title='Question Bank',
        subtitle='Store reusable MCQ and one-word questions, organized by subject topic.',
    )
    context.update({
        'bank_questions': bank_questions,
        'edit_question': edit_question,
    })
    return render(request, "teacher_question_bank.html", context)

@login_required
@user_passes_test(is_teacher_user)
def publish_exam(request, exam_id):
    """Teacher view to publish a draft exam"""
    exam = get_object_or_404(Exam, id=exam_id, teacher__user=request.user)
    exam.status = 'published'
    if not exam.department and exam.teacher and exam.teacher.department:
        exam.department = exam.teacher.department
    exam.save()
    return JsonResponse({'success': True, 'message': 'Exam published successfully'})

@login_required
@user_passes_test(is_teacher_user)
def live_monitoring(request):
    """Teacher view for live monitoring of ongoing exams"""
    teacher = get_object_or_404(Teacher, user=request.user)
    ongoing_attempts = (
        Exam.objects.filter(teacher=teacher, status='ongoing', student__isnull=False)
        .select_related('student', 'student__department', 'department')
        .prefetch_related('cheating_events__images')
    )

    attempt_cards = []
    for attempt in ongoing_attempts:
        latest_event = attempt.cheating_events.order_by('-timestamp').first()
        latest_image = latest_event.images.first() if latest_event else None
        attempt_cards.append({
            'attempt': attempt,
            'latest_event': latest_event,
            'latest_image': latest_image,
        })

    context = _teacher_context(
        request,
        teacher,
        active_page='live_monitor',
        title='Live Monitoring',
        subtitle='Observe candidates in real time and intervene immediately when AI raises concerns.',
    )
    context.update({'attempt_cards': attempt_cards})
    return render(request, "teacher_live_monitor.html", context)

@login_required
@user_passes_test(is_teacher_user)
def teacher_exams(request):
    """Teacher exams list page"""
    teacher = get_object_or_404(Teacher, user=request.user)

    all_exams = Exam.objects.filter(teacher=teacher, student__isnull=True).select_related('department').order_by('-created_at')
    exam_summaries = []
    for paper in all_exams:
        attempts = Exam.objects.filter(
            teacher=teacher,
            student__isnull=False,
            exam_name=paper.exam_name,
        )
        completed_attempts = attempts.filter(status='completed')
        avg_score = 0
        if completed_attempts.exists():
            avg_score = round(
                sum([attempt.percentage_score or 0 for attempt in completed_attempts]) / completed_attempts.count(),
                2,
            )

        exam_summaries.append({
            'paper': paper,
            'attempt_count': attempts.count(),
            'completed_count': completed_attempts.count(),
            'active_count': attempts.filter(status='ongoing').count(),
            'avg_score': avg_score,
        })

    context = _teacher_context(
        request,
        teacher,
        active_page='exam_control',
        title='Exam Library',
        subtitle='Review your created papers and their current attempt statistics.',
    )
    context.update({'exams': exam_summaries})
    return render(request, "teacher_exams.html", context)


@login_required
@user_passes_test(is_teacher_user)
def exam_control(request):
    """Teacher control panel for starting, pausing, resuming, and ending exams."""
    teacher = get_object_or_404(Teacher, user=request.user)

    if request.method == "POST":
        action = request.POST.get('action')
        paper_id = request.POST.get('paper_id')
        attempt_id = request.POST.get('attempt_id')

        if action in {'publish_paper', 'pause_paper'} and paper_id:
            paper = get_object_or_404(Exam, id=paper_id, teacher=teacher, student__isnull=True)
            paper.status = 'published' if action == 'publish_paper' else 'draft'
            if action == 'publish_paper' and not paper.department and teacher.department:
                paper.department = teacher.department
            paper.save()
            messages.success(request, "Exam paper status updated successfully.")
            return redirect('teacher_exam_control')

        if attempt_id:
            attempt = get_object_or_404(Exam, id=attempt_id, teacher=teacher, student__isnull=False)
            settings = dict(attempt.proctoring_settings or {})

            if action == 'pause_attempt':
                if not settings.get('teacher_paused'):
                    settings['teacher_paused'] = True
                    settings['teacher_paused_at'] = timezone.now().isoformat()
                attempt.proctoring_settings = settings
                attempt.save(update_fields=['proctoring_settings'])
                messages.success(request, f"{attempt.student.name}'s exam has been paused.")
            elif action == 'resume_attempt':
                paused_at = settings.get('teacher_paused_at')
                if paused_at:
                    try:
                        from django.utils.dateparse import parse_datetime

                        paused_at_value = parse_datetime(paused_at)
                        if paused_at_value and timezone.is_naive(paused_at_value):
                            paused_at_value = timezone.make_aware(paused_at_value, timezone.get_current_timezone())
                        if paused_at_value:
                            settings['paused_seconds'] = int(settings.get('paused_seconds') or 0) + max(
                                0, int((timezone.now() - paused_at_value).total_seconds())
                            )
                    except Exception:
                        pass
                settings['teacher_paused'] = False
                settings['teacher_paused_at'] = None
                attempt.proctoring_settings = settings
                attempt.save(update_fields=['proctoring_settings'])
                messages.success(request, f"{attempt.student.name}'s exam has resumed.")
            elif action == 'end_attempt':
                attempt.status = 'cancelled'
                attempt.completed_at = timezone.now()
                settings['teacher_paused'] = False
                settings['teacher_paused_at'] = None
                attempt.proctoring_settings = settings
                attempt.save(update_fields=['status', 'completed_at', 'proctoring_settings'])
                CheatingEvent.objects.create(
                    student=attempt.student,
                    exam=attempt,
                    event_type='terminated_by_teacher',
                    description='Exam attempt ended through the teacher control panel.',
                    severity='high',
                    cheating_flag=True,
                )
                messages.success(request, f"{attempt.student.name}'s exam has been ended.")
            return redirect('teacher_exam_control')

    papers = Exam.objects.filter(teacher=teacher, student__isnull=True).select_related('department').order_by('-created_at')
    ongoing_attempts = (
        Exam.objects.filter(teacher=teacher, student__isnull=False, status='ongoing')
        .select_related('student', 'student__department', 'department')
        .order_by('-started_at')
    )
    paused_count = sum(1 for attempt in ongoing_attempts if (attempt.proctoring_settings or {}).get('teacher_paused'))

    context = _teacher_context(
        request,
        teacher,
        active_page='exam_control',
        title='Exam Control',
        subtitle='Start scheduled papers, pause live attempts, or terminate sessions when needed.',
    )
    context.update({
        'papers': papers,
        'ongoing_attempts': ongoing_attempts,
        'paused_count': paused_count,
    })
    return render(request, "teacher_exam_control.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_malpractice(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    events = (
        CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True)
        .select_related('student', 'exam')
        .order_by('-timestamp')
    )
    context = _teacher_context(
        request,
        teacher,
        active_page='malpractice',
        title='Malpractice Alerts',
        subtitle='Review AI-detected violations, warning counts, and event severity by student.',
    )
    context.update({
        'events': events,
        'high_count': events.filter(severity='high').count(),
        'medium_count': events.filter(severity='medium').count(),
        'low_count': events.filter(severity='low').count(),
    })
    return render(request, "teacher_malpractice.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_evidence(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    image_records = CheatingImage.objects.filter(event__exam__teacher=teacher).select_related('event', 'event__student', 'event__exam').order_by('-timestamp')
    audio_records = CheatingAudio.objects.filter(event__exam__teacher=teacher).select_related('event', 'event__student', 'event__exam').order_by('-timestamp')
    context = _teacher_context(
        request,
        teacher,
        active_page='evidence',
        title='Evidence Viewer',
        subtitle='Inspect captured images, audio records, and time-stamped logs for flagged activity.',
    )
    context.update({
        'image_records': image_records[:60],
        'audio_records': audio_records[:30],
        'image_total': image_records.count(),
        'audio_total': audio_records.count(),
    })
    return render(request, "teacher_evidence.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_results(request):
    teacher = get_object_or_404(Teacher, user=request.user)

    if request.method == "POST":
        answer = get_object_or_404(
            StudentAnswer.objects.select_related('question', 'exam'),
            id=request.POST.get('answer_id'),
            exam__teacher=teacher,
            question__question_type='one_word',
        )
        decision = request.POST.get('decision')
        answer.is_correct = decision == 'correct'
        answer.is_reviewed = True
        answer.marks_obtained = answer.question.marks if answer.is_correct else 0
        answer.save(update_fields=['is_correct', 'is_reviewed', 'marks_obtained'])
        _recalculate_exam_attempt(answer.exam)
        messages.success(request, "Result review updated successfully.")
        return redirect('teacher_results')

    completed_attempts = (
        Exam.objects.filter(teacher=teacher, student__isnull=False, status='completed')
        .select_related('student', 'department')
        .order_by('-completed_at')
    )
    review_queue = (
        StudentAnswer.objects.filter(
            exam__teacher=teacher,
            exam__status='completed',
            question__question_type='one_word',
            is_reviewed=False,
        )
        .select_related('student', 'exam', 'question')
        .order_by('-timestamp')
    )

    context = _teacher_context(
        request,
        teacher,
        active_page='results',
        title='Evaluation & Results',
        subtitle='Review auto-graded results and manually correct one-word answers when needed.',
    )
    passed_attempts = completed_attempts.filter(percentage_score__gte=40)
    failed_attempts = completed_attempts.filter(percentage_score__lt=40)

    context.update({
        'passed_attempts': passed_attempts[:20],
        'failed_attempts': failed_attempts[:20],
        'total_completed_count': completed_attempts.count(),
        'review_queue': review_queue[:25],
        'review_pending': review_queue.filter(is_correct=False).count(),
    })
    return render(request, "teacher_results.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_analytics(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    completed_attempts = Exam.objects.filter(teacher=teacher, student__isnull=False, status='completed').select_related('student', 'department')
    paper_rows = []
    for paper in Exam.objects.filter(teacher=teacher, student__isnull=True).select_related('department').order_by('-created_at'):
        attempts = completed_attempts.filter(exam_name=paper.exam_name)
        paper_rows.append({
            'paper': paper,
            'avg_score': _rounded_average(attempts),
            'pass_rate': _percentage(attempts.filter(percentage_score__gte=40).count(), attempts.count()),
            'attempt_count': attempts.count(),
        })

    student_rows = []
    for student in Student.objects.filter(exams__teacher=teacher).distinct().order_by('name'):
        attempts = completed_attempts.filter(student=student)
        student_rows.append({
            'student': student,
            'attempt_count': attempts.count(),
            'avg_score': _rounded_average(attempts),
            'best_score': max([attempt.percentage_score or 0 for attempt in attempts], default=0),
        })

    context = _teacher_context(
        request,
        teacher,
        active_page='analytics',
        title='Performance Analytics',
        subtitle='Track class averages, pass rates, and student-wise outcomes for your exams.',
    )
    context.update({
        'overall_average': _rounded_average(completed_attempts),
        'pass_rate': _percentage(completed_attempts.filter(percentage_score__gte=40).count(), completed_attempts.count()),
        'paper_rows': paper_rows,
        'student_rows': student_rows[:20],
    })
    return render(request, "teacher_analytics.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_reports(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    completed_attempts = Exam.objects.filter(teacher=teacher, student__isnull=False, status='completed').select_related('student', 'department').order_by('-completed_at')
    context = _teacher_context(
        request,
        teacher,
        active_page='reports',
        title='Reports',
        subtitle='Generate and export results, malpractice logs, and performance summaries for your exams.',
    )
    context.update({
        'completed_attempts': completed_attempts[:15],
        'malpractice_total': CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True).count(),
        'average_score': _rounded_average(completed_attempts),
    })
    return render(request, "teacher_reports.html", context)


@login_required
@user_passes_test(is_teacher_user)
def teacher_export_results_report(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    attempts = Exam.objects.filter(teacher=teacher, student__isnull=False).select_related('student', 'department').order_by('-created_at')
    rows = [
        [
            attempt.exam_name,
            attempt.department.name if attempt.department else '',
            attempt.student.name if attempt.student else '',
            attempt.student.student_id if attempt.student else '',
            attempt.status,
            attempt.correct_answers,
            attempt.total_questions,
            attempt.percentage_score or 0,
        ]
        for attempt in attempts
    ]
    return _csv_response(
        'teacher_results_report.csv',
        ['Exam', 'Department', 'Student', 'Student ID', 'Status', 'Correct Answers', 'Total Questions', 'Score %'],
        rows,
    )


@login_required
@user_passes_test(is_teacher_user)
def teacher_export_malpractice_report(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    events = CheatingEvent.objects.filter(exam__teacher=teacher, cheating_flag=True).select_related('student', 'exam').order_by('-timestamp')
    rows = [
        [
            event.timestamp,
            event.exam.exam_name if event.exam else '',
            event.student.name if event.student else '',
            event.event_type,
            event.severity,
            event.tab_switch_count,
            event.description,
        ]
        for event in events
    ]
    return _csv_response(
        'teacher_malpractice_report.csv',
        ['Timestamp', 'Exam', 'Student', 'Violation Type', 'Severity', 'Tab Switches', 'Description'],
        rows,
    )


@login_required
@user_passes_test(is_teacher_user)
def teacher_export_performance_report(request):
    teacher = get_object_or_404(Teacher, user=request.user)
    completed_attempts = Exam.objects.filter(teacher=teacher, student__isnull=False, status='completed')
    rows = []
    for paper in Exam.objects.filter(teacher=teacher, student__isnull=True).order_by('exam_name'):
        attempts = completed_attempts.filter(exam_name=paper.exam_name)
        rows.append([
            paper.exam_name,
            paper.department.name if paper.department else '',
            attempts.count(),
            _rounded_average(attempts),
            _percentage(attempts.filter(percentage_score__gte=40).count(), attempts.count()),
        ])
    return _csv_response(
        'teacher_performance_report.csv',
        ['Exam', 'Department', 'Completed Attempts', 'Average Score', 'Pass Rate'],
        rows,
    )

# =========================================================
# STUDENT DASHBOARD
# =========================================================
@login_required
def student_dashboard(request):
    """Enhanced student dashboard with detailed exam portal features"""
    from .models import INDIA_TZ
    try:
        student = get_object_or_404(Student, user=request.user)
        
        # 1. Total warnings and summary
        total_warnings = CheatingEvent.objects.filter(student=student).count()
        last_warning = CheatingEvent.objects.filter(student=student).order_by('-timestamp').first()
        
        # 2. Available and Upcoming Exams (Papers student hasn't taken)
        taken_papers_names = Exam.objects.filter(student=student).values_list('exam_name', flat=True)
        all_papers = (
            Exam.objects.filter(status='published', student__isnull=True)
            .exclude(exam_name__in=taken_papers_names)
            .select_related('department', 'teacher')
        )
        if student.department_id:
            all_papers = all_papers.filter(Q(department__isnull=True) | Q(department=student.department))
        else:
            all_papers = all_papers.filter(department__isnull=True)
        all_papers = all_papers.order_by('date', 'time')
        
        from datetime import datetime
        now_india = timezone.now().astimezone(INDIA_TZ)
        live_exams = []
        upcoming_exams = []
        
        for paper in all_papers:
            # If no date/time is set, it's always available
            if not paper.date or not paper.time:
                live_exams.append(paper)
                continue
                
            # Combine date and time to create an aware India datetime
            start_dt = INDIA_TZ.localize(datetime.combine(paper.date, paper.time))
            end_dt = start_dt + timezone.timedelta(minutes=paper.duration or 60)
            
            # If it's currently live or even if it's slightly past start but before end (or just past start for flex)
            if start_dt <= now_india <= end_dt:
                live_exams.append(paper)
            elif start_dt > now_india:
                upcoming_exams.append(paper)
            elif now_india > end_dt:
                # If they are late but it's published, maybe let them see it? 
                # For now, let's keep it in live if it's the same day or just let it be.
                # Many systems allow "late entry". Let's put it in live if it's today.
                if paper.date == now_india.date():
                    live_exams.append(paper)
        
        # 3. Recent Results (Completed attempts)
        recent_results = Exam.objects.filter(student=student, status='completed').order_by('-completed_at')[:5]
        
        # 4. Global statistics
        completed_count = Exam.objects.filter(student=student, status='completed').count()
        
        # Calculate Average Score
        all_completed = Exam.objects.filter(student=student, status='completed')
        avg_score = 0
        if all_completed.exists():
            avg_score = round(sum([e.percentage_score or 0 for e in all_completed]) / all_completed.count(), 2)
            
        context = {
            'student': student,
            'live_exams': live_exams,
            'upcoming_exams': upcoming_exams,
            'recent_results': recent_results,
            'total_warnings': total_warnings,
            'last_warning': last_warning,
            'completed_count': completed_count,
            'avg_score': avg_score,
            'available_count': len(live_exams) + len(upcoming_exams),
        }
        
        return render(request, "student_dashboard_new.html", context)
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return render(request, "student_dashboard_new.html", {'error': str(e)})

# =========================================================
# EXAM MANAGEMENT VIEWS
# =========================================================

@login_required
@user_passes_test(is_teacher_user)
@csrf_exempt
def create_exam(request):
    """Create new exam paper with questions (Teacher only)"""
    teacher = get_object_or_404(Teacher.objects.select_related('department'), user=request.user)
    if request.method == "GET":
        context = _teacher_context(
            request,
            teacher,
            active_page='create_exam',
            title='Create Question Paper',
            subtitle='Build exams with MCQ and one-word questions, then publish when ready.',
        )
        context.update({
            'departments': Department.objects.order_by('name'),
            'question_bank': Question.objects.filter(teacher=teacher, exam__isnull=True).order_by('topic', 'text')[:50],
        })
        return render(request, "teacher_create_exam.html", context)

    if request.method == "POST":
        try:
            data = json.loads(request.body)
            title = (data.get('title') or '').strip()
            subject = (data.get('subject') or '').strip()
            duration = data.get('duration')
            instructions = (data.get('instructions') or '').strip()
            department_id = data.get('department_id')
            questions_data = data.get('questions', [])
            status = data.get('status', 'draft')

            if not title or not subject:
                return JsonResponse({'success': False, 'error': 'Exam title and subject are required.'}, status=400)
            if not questions_data:
                return JsonResponse({'success': False, 'error': 'Add at least one question before saving the paper.'}, status=400)

            department = Department.objects.filter(id=department_id).first() if department_id else teacher.department

            normalized_questions = []
            for index, q_data in enumerate(questions_data, start=1):
                text = (q_data.get('text') or '').strip()
                question_type = (q_data.get('type') or q_data.get('question_type') or 'mcq').strip()
                topic = (q_data.get('topic') or '').strip()
                option_a = (q_data.get('option_a') or '').strip()
                option_b = (q_data.get('option_b') or '').strip()
                option_c = (q_data.get('option_c') or '').strip()
                option_d = (q_data.get('option_d') or '').strip()
                correct_answer = (q_data.get('correct_answer') or '').strip()
                marks = int(q_data.get('marks') or 1)

                if not text:
                    return JsonResponse({'success': False, 'error': f'Question {index} is missing question text.'}, status=400)
                if question_type == 'mcq':
                    if not all([option_a, option_b, option_c, option_d]):
                        return JsonResponse({'success': False, 'error': f'Question {index} must include all four options.'}, status=400)
                    correct_answer = correct_answer.upper()
                    if correct_answer not in {'A', 'B', 'C', 'D'}:
                        return JsonResponse({'success': False, 'error': f'Question {index} must have a valid correct option.'}, status=400)
                elif question_type == 'one_word':
                    if not correct_answer:
                        return JsonResponse({'success': False, 'error': f'Question {index} needs the expected one-word answer.'}, status=400)
                    option_a = option_b = option_c = option_d = ''
                else:
                    return JsonResponse({'success': False, 'error': f'Question {index} has an unsupported type.'}, status=400)

                normalized_questions.append({
                    'text': text,
                    'topic': topic,
                    'question_type': question_type,
                    'marks': max(1, marks),
                    'option_a': option_a,
                    'option_b': option_b,
                    'option_c': option_c,
                    'option_d': option_d,
                    'correct_answer': correct_answer,
                })

            if status not in {'draft', 'published'}:
                status = 'draft'

            # Create exam paper
            exam = Exam.objects.create(
                teacher=teacher,
                department=department,
                student=None,
                exam_name=title,
                description=subject,
                instructions=instructions,
                duration=int(duration) if duration else 60,
                status=status
            )
            
            # Create questions
            for q_data in normalized_questions:
                Question.objects.create(
                    exam=exam,
                    teacher=teacher,
                    text=q_data['text'],
                    topic=q_data['topic'] or None,
                    question_type=q_data['question_type'],
                    marks=q_data['marks'],
                    option_a=q_data['option_a'] or None,
                    option_b=q_data['option_b'] or None,
                    option_c=q_data['option_c'] or None,
                    option_d=q_data['option_d'] or None,
                    correct_answer=q_data['correct_answer']
                )
            
            exam.total_questions = len(normalized_questions)
            exam.save()
            
            return JsonResponse({
                'success': True,
                'exam_id': exam.id,
                'message': f'Exam "{title}" created successfully with {len(normalized_questions)} questions.'
            })
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'Invalid request'})

@login_required
@user_passes_test(is_teacher_user)
def schedule_exam(request):
    """Schedule exam for students (Teacher only)"""
    teacher = get_object_or_404(Teacher.objects.select_related('department'), user=request.user)
    if request.method == "GET":
        draft_exams = Exam.objects.filter(teacher=teacher, student__isnull=True).select_related('department').order_by('-created_at')
        context = _teacher_context(
            request,
            teacher,
            active_page='schedule_exam',
            title='Schedule Exam',
            subtitle='Configure date, duration, department, and rules before publishing to students.',
        )
        context.update({
            'draft_exams': draft_exams,
            'system_config': get_system_config(),
            'departments': Department.objects.order_by('name'),
        })
        return render(request, "teacher_schedule_exam.html", context)

    if request.method == "POST":
        system_config = get_system_config()
        exam_id = request.POST.get('exam_id')
        date = request.POST.get('date')
        time = request.POST.get('time')
        duration = request.POST.get('duration')
        batch = request.POST.get('batch')
        section = request.POST.get('section')
        instructions = request.POST.get('instructions')
        department_id = request.POST.get('department_id')
        publish = request.POST.get('publish', 'true').lower() == 'true'
        max_warnings = request.POST.get('max_warnings')
        grace_period = request.POST.get('grace_period')
        cooldown = request.POST.get('cooldown')
        rules = request.POST.get('rules', '{}')
        
        try:
            exam = Exam.objects.get(id=exam_id, teacher__user=request.user)
            exam.date = date
            exam.time = time
            exam.duration = int(duration) if duration else exam.duration
            exam.batch = batch or exam.batch
            exam.section = section or exam.section
            exam.department = Department.objects.filter(id=department_id).first() if department_id else (exam.department or teacher.department)
            if instructions:
                exam.instructions = instructions
            exam.max_warnings = int(max_warnings) if max_warnings else system_config['max_warnings']
            try:
                import json
                parsed_rules = json.loads(rules) if rules else {}
                exam.rules = {
                    'audio_monitoring': system_config['microphone_monitoring'],
                    'webcam_required': system_config['webcam_monitoring'],
                    'fullscreen_mode': system_config['fullscreen_required'],
                    'disable_navigation': system_config['tab_switch_detection'],
                    'disable_copy_paste': system_config['copy_paste_blocking'],
                    'auto_submit': system_config['auto_submit'],
                    **(parsed_rules or {}),
                }
            except Exception:
                exam.rules = {
                    'audio_monitoring': system_config['microphone_monitoring'],
                    'webcam_required': system_config['webcam_monitoring'],
                    'fullscreen_mode': system_config['fullscreen_required'],
                    'disable_navigation': system_config['tab_switch_detection'],
                    'disable_copy_paste': system_config['copy_paste_blocking'],
                    'auto_submit': system_config['auto_submit'],
                }
            exam.proctoring_settings = {
                'grace_period': int(grace_period) if grace_period else system_config['grace_period'],
                'cooldown': int(cooldown) if cooldown else system_config['cooldown'],
            }
            if publish:
                exam.status = 'published'
            exam.save()
            
            return JsonResponse({
                'success': True,
                'message': 'Exam scheduled successfully' if not publish else 'Exam scheduled and published successfully'
            })
        except Exam.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Exam not found'})
    
    return JsonResponse({'success': False, 'error': 'Invalid request'})

@login_required
@user_passes_test(is_teacher_user)
def add_question(request, exam_id):
    """View to add questions to a specific exam paper"""
    teacher = get_object_or_404(Teacher, user=request.user)
    exam = get_object_or_404(Exam, id=exam_id, teacher__user=request.user)
    
    if request.method == "POST":
        text = (request.POST.get('question_text') or '').strip()
        question_type = request.POST.get('question_type', 'mcq')
        topic = (request.POST.get('topic') or '').strip()
        difficulty = request.POST.get('difficulty', 'medium')
        marks = max(1, int(request.POST.get('marks', 1)))
        option_a = (request.POST.get('option_a') or '').strip()
        option_b = (request.POST.get('option_b') or '').strip()
        option_c = (request.POST.get('option_c') or '').strip()
        option_d = (request.POST.get('option_d') or '').strip()
        correct_answer = (request.POST.get('correct_answer') or '').strip()

        if not text:
            return JsonResponse({'success': False, 'error': 'Question text is required.'}, status=400)
        if question_type == 'mcq':
            if not all([option_a, option_b, option_c, option_d]):
                return JsonResponse({'success': False, 'error': 'All four options are required for MCQ questions.'}, status=400)
            correct_answer = correct_answer.upper()
            if correct_answer not in {'A', 'B', 'C', 'D'}:
                return JsonResponse({'success': False, 'error': 'Correct answer must be one of A, B, C, or D.'}, status=400)
        elif question_type == 'one_word':
            option_a = option_b = option_c = option_d = None
            if not correct_answer:
                return JsonResponse({'success': False, 'error': 'Expected answer is required for one-word questions.'}, status=400)
        else:
            return JsonResponse({'success': False, 'error': 'Unsupported question type.'}, status=400)

        Question.objects.create(
            exam=exam,
            teacher=teacher,
            text=text,
            topic=topic or None,
            question_type=question_type,
            difficulty=difficulty,
            marks=marks,
            option_a=option_a,
            option_b=option_b,
            option_c=option_c,
            option_d=option_d,
            correct_answer=correct_answer
        )

        exam.total_questions = exam.questions.count()
        exam.save(update_fields=['total_questions'])

        return JsonResponse({
            'success': True,
            'message': f'{question_type.replace("_", " ").title()} question added successfully',
            'total_questions': exam.total_questions
        })
        
    context = _teacher_context(
        request,
        teacher,
        active_page='create_exam',
        title='Add Question',
        subtitle='Add another question to the selected exam paper.',
    )
    context.update({'exam': exam})
    return render(request, "add_question.html", context)


@login_required
@user_passes_test(is_teacher_user)
def terminate_attempt(request, attempt_id):
    """Allow a teacher to terminate an active student attempt."""
    if request.method != "POST":
        return JsonResponse({'success': False, 'error': 'Invalid request'}, status=405)

    attempt = get_object_or_404(
        Exam,
        id=attempt_id,
        teacher__user=request.user,
        student__isnull=False,
        status='ongoing',
    )
    attempt.status = 'cancelled'
    attempt.completed_at = timezone.now()
    settings = dict(attempt.proctoring_settings or {})
    settings['teacher_paused'] = False
    settings['teacher_paused_at'] = None
    attempt.proctoring_settings = settings
    attempt.save(update_fields=['status', 'completed_at', 'proctoring_settings'])

    CheatingEvent.objects.create(
        student=attempt.student,
        exam=attempt,
        event_type='terminated_by_teacher',
        description='Exam attempt terminated manually by teacher monitoring action.',
        severity='high',
        cheating_flag=True,
    )

    return JsonResponse({'success': True, 'message': 'Exam attempt terminated.'})
