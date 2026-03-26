import json
from datetime import datetime

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Avg, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import (
    INDIA_TZ,
    CheatingEvent,
    Department,
    Exam,
    Question,
    Student,
    StudentAnswer,
)


# =========================================================
# SHARED STUDENT HELPERS
# =========================================================


def get_question_source_exam(request, attempt):
    """Resolve the paper template that owns the questions for an attempt."""
    paper_id = request.session.get(f"paper_for_attempt_{attempt.id}")
    if paper_id:
        paper = Exam.objects.filter(id=paper_id, student__isnull=True).first()
        if paper:
            return paper

    paper = (
        Exam.objects.filter(
            exam_name=attempt.exam_name,
            teacher=attempt.teacher,
            student__isnull=True,
        )
        .order_by("-created_at")
        .first()
    )
    if paper:
        return paper

    return attempt if attempt.questions.exists() else None


def available_papers_for_student(student):
    if student.id_proof_status != Student.IdProofStatus.APPROVED:
        return Exam.objects.none()

    taken_papers_names = Exam.objects.filter(student=student).values_list("exam_name", flat=True)
    papers = (
        Exam.objects.filter(status="published", student__isnull=True)
        .exclude(exam_name__in=taken_papers_names)
        .select_related("department", "teacher", "teacher__department")
    )

    if student.department_id:
        papers = papers.filter(Q(department__isnull=True) | Q(department=student.department))
    else:
        papers = papers.filter(department__isnull=True)

    return papers.order_by("date", "time", "exam_name")


def _student(request):
    return get_object_or_404(
        Student.objects.select_related("department", "user"),
        user=request.user,
    )


def _paper_window(paper):
    if paper.date and paper.time:
        start_dt = INDIA_TZ.localize(datetime.combine(paper.date, paper.time))
        end_dt = start_dt + timezone.timedelta(minutes=paper.duration or 60)
        return start_dt, end_dt
    return None, None


def _paper_rules_summary(paper):
    rules = dict(paper.rules or {})
    summaries = []
    if rules.get("webcam_required"):
        summaries.append("Camera mandatory")
    if rules.get("audio_monitoring"):
        summaries.append("Microphone monitored")
    if rules.get("disable_navigation"):
        summaries.append("No tab switching")
    if rules.get("disable_copy_paste"):
        summaries.append("Copy-paste blocked")
    if rules.get("fullscreen_mode"):
        summaries.append("Fullscreen required")
    if not summaries:
        summaries.append("Standard secure exam rules")
    return summaries


def _student_verification_status(student):
    status = student.id_proof_status or Student.IdProofStatus.NOT_UPLOADED
    review_notes = (student.id_proof_review_notes or "").strip()

    if status == Student.IdProofStatus.APPROVED:
        return {
            "code": status,
            "label": "Approved",
            "level": "success",
            "can_take_exams": True,
            "message": "Your ID proof has been approved by the Exam Cell. You can access secure exams normally.",
        }
    if status == Student.IdProofStatus.PENDING:
        return {
            "code": status,
            "label": "Pending Review",
            "level": "warning",
            "can_take_exams": False,
            "message": "Your ID proof is waiting for Exam Cell verification. Exam access stays locked until approval.",
        }
    if status == Student.IdProofStatus.REJECTED:
        return {
            "code": status,
            "label": "Rejected",
            "level": "danger",
            "can_take_exams": False,
            "message": review_notes or "Your ID proof was rejected. Upload a valid college ID proof and wait for a fresh review.",
        }
    return {
        "code": Student.IdProofStatus.NOT_UPLOADED,
        "label": "Not Uploaded",
        "level": "neutral",
        "can_take_exams": False,
        "message": "Upload your college ID proof to begin admin verification and unlock exam access.",
    }


def _student_can_start_exams(student):
    return _student_verification_status(student)["can_take_exams"]


def _paper_row(paper, now_india=None):
    now_india = now_india or timezone.now().astimezone(INDIA_TZ)
    start_dt, end_dt = _paper_window(paper)

    if not start_dt:
        availability = "live"
        status_label = "Flexible start"
    elif now_india < start_dt:
        availability = "upcoming"
        status_label = "Upcoming"
    elif now_india <= end_dt:
        availability = "live"
        status_label = "Live now"
    else:
        availability = "closed"
        status_label = "Closed"

    return {
        "paper": paper,
        "availability": availability,
        "status_label": status_label,
        "can_start": availability == "live",
        "start_dt": start_dt,
        "end_dt": end_dt,
        "start_label": start_dt.astimezone(INDIA_TZ).strftime("%d %b %Y, %I:%M %p") if start_dt else "Flexible start",
        "end_label": end_dt.astimezone(INDIA_TZ).strftime("%d %b %Y, %I:%M %p") if end_dt else "",
        "department_name": paper.department.name if paper.department else "General",
        "teacher_name": paper.teacher.name if paper.teacher else "Exam Cell",
        "rules_summary": _paper_rules_summary(paper),
    }


def _exam_catalog(student, department_filter="all"):
    papers = available_papers_for_student(student)
    if department_filter == "general":
        papers = papers.filter(department__isnull=True)
    elif department_filter.isdigit():
        papers = papers.filter(department_id=int(department_filter))

    now_india = timezone.now().astimezone(INDIA_TZ)
    rows = [_paper_row(paper, now_india=now_india) for paper in papers]
    rows = [row for row in rows if row["availability"] != "closed"]
    live_rows = [row for row in rows if row["availability"] == "live"]
    upcoming_rows = [row for row in rows if row["availability"] == "upcoming"]
    live_rows.sort(key=lambda row: row["end_dt"] or now_india)
    upcoming_rows.sort(key=lambda row: row["start_dt"] or now_india)

    department_filters = [{"value": "all", "label": "All eligible exams", "count": len(rows)}]
    if student.department_id:
        department_filters.append(
            {
                "value": str(student.department_id),
                "label": f"{student.department.name} exams",
                "count": sum(
                    1 for row in rows if row["paper"].department_id == student.department_id
                ),
            }
        )
    if any(row["paper"].department_id is None for row in rows):
        department_filters.append(
            {
                "value": "general",
                "label": "General exams",
                "count": sum(1 for row in rows if row["paper"].department_id is None),
            }
        )

    return {
        "rows": rows,
        "live_rows": live_rows,
        "upcoming_rows": upcoming_rows,
        "department_filters": department_filters,
        "selected_department": department_filter,
    }


def _recent_results(student, limit=None):
    queryset = (
        Exam.objects.filter(student=student, status="completed")
        .select_related("teacher", "department")
        .order_by("-completed_at", "-created_at")
    )
    return queryset[:limit] if limit else queryset


def _student_notifications(student, live_rows=None, upcoming_rows=None, limit=12):
    live_rows = live_rows if live_rows is not None else _exam_catalog(student)["live_rows"]
    upcoming_rows = upcoming_rows if upcoming_rows is not None else _exam_catalog(student)["upcoming_rows"]
    ongoing_attempts = (
        Exam.objects.filter(student=student, status="ongoing")
        .select_related("teacher", "department")
        .order_by("-started_at", "-created_at")
    )
    recent_results = list(_recent_results(student, limit=4))
    recent_events = list(
        CheatingEvent.objects.filter(student=student, cheating_flag=True)
        .select_related("exam")
        .order_by("-timestamp")[:4]
    )

    notifications = []

    for attempt in ongoing_attempts:
        notifications.append(
            {
                "kind": "ongoing",
                "title": "Exam attempt in progress",
                "message": f"{attempt.exam_name} is currently active. Re-enter the live exam interface to continue.",
                "level": "danger",
                "timestamp": attempt.started_at or attempt.created_at,
                "action_url": reverse("student_exam_start", args=[attempt.id]),
                "action_label": "Resume exam",
            }
        )

    for row in live_rows[:4]:
        notifications.append(
            {
                "kind": "live_exam",
                "title": "Exam available now",
                "message": f"{row['paper'].exam_name} is live and ready for identity verification.",
                "level": "success",
                "timestamp": row["start_dt"] or timezone.now(),
                "action_url": reverse("student_exam_instructions", args=[row["paper"].id]),
                "action_label": "View exam",
            }
        )

    for row in upcoming_rows[:4]:
        notifications.append(
            {
                "kind": "upcoming_exam",
                "title": "Upcoming exam reminder",
                "message": f"{row['paper'].exam_name} starts on {row['start_label']}.",
                "level": "warning",
                "timestamp": row["start_dt"],
                "action_url": reverse("student_exam_instructions", args=[row["paper"].id]),
                "action_label": "Check instructions",
            }
        )

    for result in recent_results:
        notifications.append(
            {
                "kind": "result",
                "title": "Result published",
                "message": f"{result.exam_name} has been evaluated. Your score is {result.percentage_score or 0}%.",
                "level": "primary",
                "timestamp": result.completed_at or result.created_at,
                "action_url": reverse("student_results"),
                "action_label": "View results",
            }
        )

    for event in recent_events:
        notifications.append(
            {
                "kind": "warning",
                "title": "Proctoring warning recorded",
                "message": f"{(event.event_type or 'Security event').replace('_', ' ').title()} was logged for {event.exam.exam_name if event.exam else 'an exam session'}.",
                "level": "danger",
                "timestamp": event.timestamp,
                "action_url": reverse("student_notifications"),
                "action_label": "View alerts",
            }
        )

    verification_status = _student_verification_status(student)
    if verification_status["code"] != Student.IdProofStatus.APPROVED:
        notifications.append(
            {
                "kind": "profile",
                "title": f"ID proof {verification_status['label'].lower()}",
                "message": verification_status["message"],
                "level": verification_status["level"],
                "timestamp": timezone.now(),
                "action_url": reverse("student_profile"),
                "action_label": "Open profile",
            }
        )

    return notifications[:limit]


def _student_context(request, student, active_page, title, subtitle, exam_catalog=None):
    exam_catalog = exam_catalog or _exam_catalog(student)
    completed_attempts = Exam.objects.filter(student=student, status="completed")
    all_attempts = Exam.objects.filter(student=student)
    ongoing_attempts = all_attempts.filter(status="ongoing")
    notifications = _student_notifications(
        student,
        live_rows=exam_catalog["live_rows"],
        upcoming_rows=exam_catalog["upcoming_rows"],
        limit=12,
    )

    average_score = completed_attempts.aggregate(avg=Avg("percentage_score"))["avg"] or 0
    return {
        "student": student,
        "active_page": active_page,
        "page_title": title,
        "page_subtitle": subtitle,
        "verification_status": _student_verification_status(student),
        "nav_stats": {
            "available": len(exam_catalog["rows"]),
            "upcoming": len(exam_catalog["upcoming_rows"]),
            "ongoing": ongoing_attempts.count(),
            "completed": completed_attempts.count(),
            "notifications": len(notifications),
            "warnings": CheatingEvent.objects.filter(student=student, cheating_flag=True).count(),
            "average_score": round(average_score, 2),
            "history": all_attempts.count(),
        },
        "department_filters": exam_catalog["department_filters"],
        "selected_department": exam_catalog["selected_department"],
        "portal_notifications": notifications[:5],
    }


def _complete_exam_attempt(request, student, exam):
    paper = get_question_source_exam(request, exam)
    total_questions = Question.objects.filter(exam=paper).count() if paper else 0
    correct_answers = StudentAnswer.objects.filter(
        student=student,
        exam=exam,
        is_correct=True,
    ).count()

    exam.status = "completed"
    exam.completed_at = timezone.now()
    exam.total_questions = total_questions
    exam.correct_answers = correct_answers
    exam.calculate_percentage()
    request.session.pop(f"paper_for_attempt_{exam.id}", None)
    return exam


# =========================================================
# STUDENT MODULE PAGES
# =========================================================


@login_required
def student_dashboard(request):
    student = _student(request)
    exam_catalog = _exam_catalog(student)
    completed_attempts = _recent_results(student, limit=5)
    ongoing_attempts = (
        Exam.objects.filter(student=student, status="ongoing")
        .select_related("teacher", "department")
        .order_by("-started_at", "-created_at")
    )
    recent_events = (
        CheatingEvent.objects.filter(student=student, cheating_flag=True)
        .select_related("exam")
        .order_by("-timestamp")[:5]
    )

    context = _student_context(
        request,
        student,
        active_page="dashboard",
        title="Student Dashboard",
        subtitle="",
        exam_catalog=exam_catalog,
    )
    context.update(
        {
            "live_exams": exam_catalog["live_rows"],
            "upcoming_exams": exam_catalog["upcoming_rows"],
            "ongoing_attempts": ongoing_attempts,
            "recent_results": completed_attempts,
            "recent_events": recent_events,
            "completed_count": context["nav_stats"]["completed"],
            "average_score": context["nav_stats"]["average_score"],
        }
    )
    return render(request, "student_dashboard.html", context)


@login_required
def student_profile(request):
    student = _student(request)
    if request.method == "POST":
        action = request.POST.get("action", "profile")
        if action == "profile":
            update_fields = ["name", "address", "location", "course", "academic_stage"]
            student.name = (request.POST.get("name") or student.name).strip() or student.name
            student.address = (request.POST.get("address") or "").strip() or None
            student.location = (request.POST.get("location") or "").strip() or None
            student.course = (
                (request.POST.get("course") or student.course or "").strip() or None
            )
            student.academic_stage = (
                (request.POST.get("academic_stage") or student.academic_stage or "").strip() or None
            )
            if request.FILES.get("id_proof"):
                student.id_proof = request.FILES["id_proof"]
                student.id_proof_status = Student.IdProofStatus.PENDING
                student.id_proof_review_notes = None
                student.id_proof_reviewed_at = None
                student.id_proof_reviewed_by = None
                update_fields.extend(
                    [
                        "id_proof",
                        "id_proof_status",
                        "id_proof_review_notes",
                        "id_proof_reviewed_at",
                        "id_proof_reviewed_by",
                    ]
                )
            student.save(update_fields=update_fields)
            if student.user:
                student.user.first_name = student.name
                student.user.save(update_fields=["first_name"])
            if "id_proof" in update_fields:
                messages.success(request, "Profile updated successfully. Your new ID proof is now pending admin verification.")
            else:
                messages.success(request, "Profile updated successfully.")
            return redirect("student_profile")

        current_password = request.POST.get("current_password") or ""
        new_password = request.POST.get("new_password") or ""
        confirm_password = request.POST.get("confirm_password") or ""

        if not request.user.check_password(current_password):
            messages.error(request, "Current password is incorrect.")
            return redirect("student_profile")
        if new_password != confirm_password:
            messages.error(request, "New password and confirmation do not match.")
            return redirect("student_profile")

        try:
            validate_password(new_password, user=request.user)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect("student_profile")

        request.user.set_password(new_password)
        request.user.save()
        update_session_auth_hash(request, request.user)
        messages.success(request, "Password changed successfully.")
        return redirect("student_profile")

    context = _student_context(
        request,
        student,
        active_page="profile",
        title="Profile and Identity Verification",
        subtitle="",
    )
    context["departments"] = Department.objects.order_by("name")
    return render(request, "student_profile.html", context)


@login_required
def student_exams(request):
    student = _student(request)
    department_filter = request.GET.get("department", "all")
    exam_catalog = _exam_catalog(student, department_filter=department_filter)
    context = _student_context(
        request,
        student,
        active_page="exams",
        title="Exam List",
        subtitle="",
        exam_catalog=exam_catalog,
    )
    context.update(
        {
            "exam_rows": exam_catalog["rows"],
            "live_exams": exam_catalog["live_rows"],
            "upcoming_exams": exam_catalog["upcoming_rows"],
        }
    )
    return render(request, "student_exams.html", context)


@login_required
def student_exam_instructions(request, exam_id):
    student = _student(request)
    exam = get_object_or_404(available_papers_for_student(student), id=exam_id)
    verification_status = _student_verification_status(student)
    context = _student_context(
        request,
        student,
        active_page="exams",
        title="Exam Instructions",
        subtitle="",
    )
    context.update(
        {
            "exam": exam,
            "exam_row": _paper_row(exam),
            "rules_summary": _paper_rules_summary(exam),
            "can_proceed_to_verification": verification_status["can_take_exams"],
        }
    )
    return render(request, "student_exam_instructions.html", context)


@login_required
def student_exam_verify(request, exam_id):
    student = _student(request)
    verification_status = _student_verification_status(student)
    if not verification_status["can_take_exams"]:
        messages.error(request, verification_status["message"])
        return redirect("student_profile")
    exam = get_object_or_404(available_papers_for_student(student), id=exam_id)
    context = _student_context(
        request,
        student,
        active_page="exams",
        title="Identity Verification",
        subtitle="",
    )
    context.update({"exam": exam, "exam_row": _paper_row(exam)})
    return render(request, "student_exam_verify.html", context)


@login_required
def pre_exam_check(request, exam_id):
    return redirect("student_exam_instructions", exam_id=exam_id)


@login_required
def start_exam(request, exam_id):
    student = _student(request)
    verification_status = _student_verification_status(student)
    if not verification_status["can_take_exams"]:
        return JsonResponse({"success": False, "error": verification_status["message"]}, status=403)
    paper = get_object_or_404(available_papers_for_student(student), id=exam_id)

    if not paper.questions.exists():
        return JsonResponse({"success": False, "error": "This exam has no questions yet."}, status=400)

    start_dt, end_dt = _paper_window(paper)
    now_india = timezone.now().astimezone(INDIA_TZ)
    if start_dt and now_india < start_dt:
        return JsonResponse({"success": False, "error": "Exam has not started yet."}, status=400)
    if end_dt and now_india > end_dt:
        return JsonResponse({"success": False, "error": "Exam window has ended."}, status=400)

    if Exam.objects.filter(
        student=student,
        exam_name=paper.exam_name,
        status__in=["ongoing", "completed"],
    ).exists():
        return JsonResponse({"success": False, "error": "Exam already taken or in progress."}, status=400)

    attempt = Exam.objects.create(
        student=student,
        teacher=paper.teacher,
        department=paper.department,
        exam_name=paper.exam_name,
        description=paper.description,
        instructions=paper.instructions,
        batch=paper.batch,
        rules=dict(paper.rules or {}),
        proctoring_settings={
            **dict(paper.proctoring_settings or {}),
            "teacher_paused": False,
            "teacher_paused_at": None,
            "paused_seconds": int((paper.proctoring_settings or {}).get("paused_seconds") or 0),
        },
        date=paper.date,
        time=paper.time,
        duration=paper.duration,
        max_warnings=paper.max_warnings,
        status="ongoing",
        started_at=timezone.now(),
    )
    request.session[f"paper_for_attempt_{attempt.id}"] = paper.id

    return JsonResponse(
        {
            "success": True,
            "redirect_url": reverse("student_exam_start", args=[attempt.id]),
        }
    )


@login_required
def student_exam(request, exam_id):
    student = _student(request)
    attempt = get_object_or_404(
        Exam.objects.select_related("department", "student", "student__department"),
        id=exam_id,
        student=student,
    )

    if attempt.status == "completed":
        return redirect("student_results")
    if attempt.status == "cancelled":
        messages.error(request, "This exam attempt was terminated.")
        return redirect("student_dashboard")
    if attempt.status != "ongoing":
        messages.error(request, "This exam attempt is not active.")
        return redirect("student_dashboard")

    paper = get_question_source_exam(request, attempt)
    if not paper:
        messages.error(request, "Question paper could not be resolved for this attempt.")
        return redirect("student_dashboard")

    questions = Question.objects.filter(exam=paper)
    saved_answers = {
        answer.question_id: answer.answer or ""
        for answer in StudentAnswer.objects.filter(student=student, exam=attempt)
    }

    context = {
        "student": student,
        "exam": attempt,
        "paper": paper,
        "questions": questions,
        "saved_answers": saved_answers,
        "saved_answers_json": json.dumps(saved_answers),
        "submit_url": reverse("submit_student_exam", args=[attempt.id]),
        "confirm_submit_url": reverse("student_exam_submit_page", args=[attempt.id]),
        "exam_status_url": reverse("student_exam_status", args=[attempt.id]),
    }
    return render(request, "exam.html", context)


@login_required
def student_exam_status(request, exam_id):
    student = _student(request)
    exam = get_object_or_404(Exam, id=exam_id, student=student)

    settings = dict(exam.proctoring_settings or {})
    teacher_paused = bool(settings.get("teacher_paused"))
    paused_seconds = int(settings.get("paused_seconds") or 0)
    paused_at = parse_datetime(settings.get("teacher_paused_at") or "") if settings.get("teacher_paused_at") else None

    if paused_at and timezone.is_naive(paused_at):
        paused_at = timezone.make_aware(paused_at, timezone.get_current_timezone())

    active_pause_seconds = 0
    if teacher_paused and paused_at:
        active_pause_seconds = max(0, int((timezone.now() - paused_at).total_seconds()))

    total_paused_seconds = paused_seconds + active_pause_seconds
    elapsed_seconds = 0
    if exam.started_at:
        elapsed_seconds = max(
            0,
            int((timezone.now() - exam.started_at).total_seconds()) - total_paused_seconds,
        )
    remaining_seconds = max(0, int((exam.duration or 60) * 60) - elapsed_seconds)

    redirect_url = None
    if exam.status == "completed":
        redirect_url = reverse("student_results")
    elif exam.status == "cancelled":
        redirect_url = reverse("student_dashboard")

    return JsonResponse(
        {
            "active": exam.status == "ongoing",
            "status": exam.status,
            "teacher_paused": teacher_paused,
            "warning_count": exam.warning_count,
            "max_warnings": exam.max_warnings,
            "remaining_seconds": remaining_seconds,
            "time_up": remaining_seconds == 0,
            "redirect_url": redirect_url,
        }
    )


@login_required
def student_exam_submit_page(request, exam_id):
    student = _student(request)
    exam = get_object_or_404(Exam, id=exam_id, student=student)
    if exam.status == "completed":
        return redirect("student_results")
    if exam.status != "ongoing":
        return redirect("student_dashboard")

    paper = get_question_source_exam(request, exam)
    questions = Question.objects.filter(exam=paper) if paper else Question.objects.none()
    saved_answers = StudentAnswer.objects.filter(student=student, exam=exam)
    answered_count = saved_answers.exclude(answer__isnull=True).exclude(answer="").count()

    if request.method == "POST":
        _complete_exam_attempt(request, student, exam)
        messages.success(request, "Exam submitted successfully.")
        return redirect("student_results")

    context = _student_context(
        request,
        student,
        active_page="exams",
        title="Exam Submission",
        subtitle="",
    )
    context.update(
        {
            "exam": exam,
            "paper": paper,
            "total_questions": questions.count(),
            "answered_count": answered_count,
            "unanswered_count": max(0, questions.count() - answered_count),
            "warning_events": CheatingEvent.objects.filter(exam=exam, student=student).order_by("-timestamp")[:5],
        }
    )
    return render(request, "student_submit_exam.html", context)


@login_required
def submit_student_exam(request, exam_id):
    student = _student(request)
    exam = get_object_or_404(Exam, id=exam_id, student=student)

    if exam.status != "ongoing":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse(
                {"success": False, "error": "This exam is no longer active."},
                status=400,
            )
        return redirect("student_results" if exam.status == "completed" else "student_dashboard")

    _complete_exam_attempt(request, student, exam)

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse(
            {
                "success": True,
                "redirect_url": reverse("student_results"),
            }
        )

    messages.success(request, "Exam submitted successfully.")
    return redirect("student_results")


@login_required
def student_results(request):
    student = _student(request)
    completed_exams = _recent_results(student)
    average_score = completed_exams.aggregate(avg=Avg("percentage_score"))["avg"] or 0
    best_score = completed_exams.order_by("-percentage_score").first()

    context = _student_context(
        request,
        student,
        active_page="results",
        title="Attended Exam Results",
        subtitle="",
    )
    context.update(
        {
            "exams": completed_exams,
            "average_score": round(average_score, 2),
            "pass_count": completed_exams.filter(percentage_score__gte=40).count(),
            "best_exam": best_score,
        }
    )
    return render(request, "student_results.html", context)


@login_required
def student_result(request):
    return redirect("student_results")


@login_required
def student_history(request):
    student = _student(request)
    attempts = (
        Exam.objects.filter(student=student)
        .select_related("teacher", "department")
        .order_by("-created_at")
    )

    context = _student_context(
        request,
        student,
        active_page="history",
        title="Exam History",
        subtitle="",
    )
    context["attempts"] = attempts
    return render(request, "student_history.html", context)


@login_required
def student_notifications(request):
    student = _student(request)
    exam_catalog = _exam_catalog(student)
    notifications = _student_notifications(
        student,
        live_rows=exam_catalog["live_rows"],
        upcoming_rows=exam_catalog["upcoming_rows"],
        limit=20,
    )
    context = _student_context(
        request,
        student,
        active_page="notifications",
        title="Notifications",
        subtitle="",
        exam_catalog=exam_catalog,
    )
    context["notifications"] = notifications
    return render(request, "student_notifications.html", context)
