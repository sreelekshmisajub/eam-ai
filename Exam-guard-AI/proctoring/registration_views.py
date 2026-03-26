from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.decorators import login_required, user_passes_test
from django.views.decorators.csrf import csrf_exempt
from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.views.decorators.http import require_http_methods
from django.utils.text import slugify
import cv2
import numpy as np
import re
import uuid

from .face_utils import decode_base64_image, extract_face_signature
from .models import Admin, Teacher, Student, Exam, CheatingEvent, UserProfile, College, Department


TEACHER_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z .'-]{2,254}$")
TEACHER_EMPLOYEE_ID_PATTERN = re.compile(r"^[A-Za-z0-9/_-]{3,50}$")
TEACHER_SUBJECTS_PATTERN = re.compile(r"^[A-Za-z0-9,&()./\- ]{3,500}$")

def _registration_context():
    return {
        "departments": Department.objects.order_by("name"),
    }


def _render_registration(request, status=200):
    return render(request, "register.html", _registration_context(), status=status)


def _normalize_compact_text(value):
    return " ".join((value or "").split())


def _validate_teacher_name(name):
    normalized_name = _normalize_compact_text(name)
    if not normalized_name:
        raise ValidationError("Full name is required.")
    if not TEACHER_NAME_PATTERN.fullmatch(normalized_name):
        raise ValidationError("Enter a valid full name using letters, spaces, apostrophes, periods, or hyphens.")
    return normalized_name


def _validate_teacher_email(email):
    normalized_email = (email or "").strip().lower()
    if not normalized_email:
        raise ValidationError("Email address is required.")
    try:
        validate_email(normalized_email)
    except ValidationError as exc:
        raise ValidationError(exc.messages[0])
    return normalized_email


def _validate_teacher_employee_id(employee_id):
    normalized_employee_id = (employee_id or "").strip().upper()
    if not normalized_employee_id:
        raise ValidationError("Employee ID is required.")
    if not TEACHER_EMPLOYEE_ID_PATTERN.fullmatch(normalized_employee_id):
        raise ValidationError("Employee ID can only use letters, numbers, /, _, and -.")
    return normalized_employee_id


def _validate_teacher_subjects(subjects):
    normalized_subjects = _normalize_compact_text(subjects)
    if not normalized_subjects:
        raise ValidationError("Subjects are required.")
    if not TEACHER_SUBJECTS_PATTERN.fullmatch(normalized_subjects):
        raise ValidationError("Subjects can only use letters, numbers, commas, spaces, and & ( ) . / -")
    return normalized_subjects


# =========================================================
# ROLE-BASED REGISTRATION
# =========================================================

@csrf_exempt
def registration(request):
    """Student registration page"""
    if request.method == "POST":
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        
        name = request.POST.get("name", "").strip()
        student_id = request.POST.get("student_id", "").strip().upper()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        department_name = request.POST.get("department", "").strip()
        course = request.POST.get("course", "").strip()
        academic_stage = request.POST.get("academic_stage", "").strip()
        address = request.POST.get("address", "").strip()
        location = request.POST.get("location", "").strip()
        captured_photo_data = request.POST.get("captured_photo", "").strip()
        photo_file = request.FILES.get("photo")
        id_proof = request.FILES.get("id_proof")

        if not all([name, student_id, email, password, department_name, course, academic_stage, address]):
            if is_ajax:
                return JsonResponse({"success": False, "error": "All fields are required"})
            messages.error(request, "All fields are required")
            return _render_registration(request, status=400)

        if not captured_photo_data and not photo_file:
            if is_ajax:
                return JsonResponse({"success": False, "error": "Capture your face using the webcam or upload a clear image"})
            messages.error(request, "Capture your face using the webcam or upload a clear image")
            return _render_registration(request, status=400)

        if not id_proof:
            if is_ajax:
                return JsonResponse({"success": False, "error": "Upload your college ID proof for admin verification"})
            messages.error(request, "Upload your college ID proof for admin verification")
            return _render_registration(request, status=400)

        try:
            validate_password(password)
        except ValidationError as exc:
            error_message = " ".join(exc.messages)
            if is_ajax:
                return JsonResponse({"success": False, "error": error_message})
            messages.error(request, error_message)
            return _render_registration(request, status=400)

        if User.objects.filter(username__iexact=email).exists():
            if is_ajax:
                return JsonResponse({"success": False, "error": "User with this email already exists"})
            messages.error(request, "User with this email already exists")
            return _render_registration(request, status=400)

        if Student.objects.filter(email__iexact=email).exists():
            if is_ajax:
                return JsonResponse({"success": False, "error": "Student with this email already registered"})
            messages.error(request, "Student with this email already registered")
            return _render_registration(request, status=400)

        if Student.objects.filter(student_id__iexact=student_id).exists():
            if is_ajax:
                return JsonResponse({"success": False, "error": "Student ID already registered"})
            messages.error(request, "Student ID already registered")
            return _render_registration(request, status=400)

        try:
            department, _ = Department.objects.get_or_create(name=department_name)

            face_signature = None
            stored_photo = None

            if captured_photo_data:
                captured_image = decode_base64_image(captured_photo_data)
                face_signature = extract_face_signature(captured_image)
                if not face_signature:
                    raise ValueError("No clear face was detected in the captured image")

                success, encoded_image = cv2.imencode(".jpg", captured_image)
                if not success:
                    raise ValueError("Unable to prepare the captured image for storage")

                filename = f"{slugify(name) or 'student'}-{uuid.uuid4().hex[:8]}.jpg"
                stored_photo = ContentFile(encoded_image.tobytes(), name=filename)
            else:
                uploaded_bytes = photo_file.read()
                photo_file.seek(0)
                uploaded_image = cv2.imdecode(np.frombuffer(uploaded_bytes, np.uint8), cv2.IMREAD_COLOR)
                face_signature = extract_face_signature(uploaded_image)
                if not face_signature:
                    raise ValueError("Upload a clear image that contains a visible face")
                stored_photo = photo_file

            user = User.objects.create_user(
                username=email,
                email=email,
                password=password,
                first_name=name,
            )

            profile = UserProfile.objects.create(
                user=user,
                role='student'
            )

            Student.objects.create(
                user=user,
                profile=profile,
                name=name,
                student_id=student_id,
                registration_id=student_id,
                email=email,
                address=address,
                location=location or None,
                department=department,
                course=course,
                academic_stage=academic_stage,
                photo=stored_photo,
                id_proof=id_proof,
                id_proof_status=Student.IdProofStatus.PENDING,
                face_encoding=face_signature,
            )

            if is_ajax:
                return JsonResponse({
                    "success": True, 
                    "message": "Registration successful. Your account is awaiting Exam Cell ID verification before you can take exams.",
                    "redirect_url": "/login/",
                })

            messages.success(request, "Registration successful. You can now log in, and the Exam Cell will verify your ID proof before exam access is enabled.")
            return redirect("login")

        except Exception as e:
            if is_ajax:
                return JsonResponse({"success": False, "error": f"Registration failed: {str(e)}"})
            messages.error(request, f"Registration failed: {str(e)}")
            return _render_registration(request, status=400)

    return _render_registration(request)

@require_http_methods(["GET"])
def colleges_api(request):
    """API endpoint to get list of approved colleges"""
    try:
        colleges = College.objects.filter(is_active=True).values('id', 'name', 'domain')
        return JsonResponse(list(colleges), safe=False)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
@user_passes_test(lambda u: u.is_superuser)
@csrf_exempt
def admin_registration(request):
    """Admin registration - only for super admins"""
    if request.method == "POST":
        name = request.POST.get("name")
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password")
        employee_id = request.POST.get("employee_id")
        department = request.POST.get("department", "Exam Cell")

        if not all([name, email, password, employee_id]):
            return JsonResponse({
                "success": False,
                "error": "All fields are required"
            })

        try:
            # Create user
            user = User.objects.create_user(
                username=email,
                email=email,
                password=password,
                is_staff=True,
                is_superuser=True,
            )

            # Create admin profile
            profile = UserProfile.objects.create(
                user=user,
                role='admin',
                employee_id=employee_id
            )

            # Create admin
            from .models import Department
            dept_name = "Exam Cell"
            if department:
                try:
                    dept_name = Department.objects.get(id=department).name
                except (Department.DoesNotExist, ValueError):
                    dept_name = str(department)

            admin = Admin.objects.create(
                user=user,
                profile=profile,
                employee_id=employee_id,
                name=name,
                email=email,
                department=dept_name,
            )

            return JsonResponse({
                "success": True,
                "message": "Admin registration successful"
            })

        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": f"Registration failed: {str(e)}"
            })

    return JsonResponse({
        "success": False,
        "error": "Only POST method allowed"
    })

def is_admin(user):
    """Check if user is admin"""
    return (
        user.is_authenticated
        and UserProfile.objects.filter(user=user, role='admin').exists()
        and Admin.objects.filter(user=user, is_active=True).exists()
    )

@login_required
@user_passes_test(is_admin)
def teacher_registration(request):
    """Teacher registration - only for admins"""
    if request.method == "GET":
        # Show the admin teacher registration form
        departments = Department.objects.all()
        admin = Admin.objects.filter(user=request.user).first()
        return render(request, "admin_teacher_register.html", {
            'departments': departments,
            'admin': admin,
            'active_page': 'teachers',
            'page_title': 'Create Teacher Account',
            'page_subtitle': 'Register a teacher and place them under Exam Cell management.',
            'nav_stats': {
                'teachers': Teacher.objects.count(),
                'students': Student.objects.count(),
                'exams': Exam.objects.filter(student__isnull=False).count(),
                'live': Exam.objects.filter(student__isnull=False, status='ongoing').count(),
                'alerts': CheatingEvent.objects.filter(cheating_flag=True).count(),
            },
        })
    
    if request.method == "POST":
        try:
            name = _validate_teacher_name(request.POST.get("name"))
            email = _validate_teacher_email(request.POST.get("email"))
            employee_id = _validate_teacher_employee_id(request.POST.get("employee_id"))
            subjects = _validate_teacher_subjects(request.POST.get("subjects"))
            password = request.POST.get("password") or ""
            validate_password(password)

            department_id = request.POST.get("department")
            department_qs = Department.objects.filter(id=department_id) if department_id else Department.objects.none()
            dept_obj = department_qs.first()
            if not dept_obj:
                raise ValidationError("Select a valid department.")
        except ValidationError as exc:
            error_message = " ".join(exc.messages) if getattr(exc, "messages", None) else str(exc)
            return JsonResponse({
                "success": False,
                "error": error_message
            }, status=400)

        if User.objects.filter(username__iexact=email).exists():
            return JsonResponse({
                "success": False,
                "error": "User with this email already exists"
            }, status=400)

        if Teacher.objects.filter(email__iexact=email).exists() or Teacher.objects.filter(employee_id__iexact=employee_id).exists():
            return JsonResponse({
                "success": False,
                "error": "Teacher email or employee ID already exists"
            }, status=400)

        try:
            # Create user
            user = User.objects.create_user(
                username=email,
                email=email,
                password=password,
                is_staff=True,
            )

            profile = UserProfile.objects.create(
                user=user,
                role='teacher',
                employee_id=employee_id
            )

            teacher = Teacher.objects.create(
                user=user,
                profile=profile,
                employee_id=employee_id,
                name=name,
                email=email,
                department=dept_obj,
                subjects=subjects,
                created_by=Admin.objects.filter(user=request.user).first(),
            )

            return JsonResponse({
                "success": True,
                "message": "Teacher registration successful"
            })

        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": f"Registration failed: {str(e)}"
            }, status=500)

    return JsonResponse({
        "success": False,
        "error": "Only POST method allowed"
    }, status=405)
