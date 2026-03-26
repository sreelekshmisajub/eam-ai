import base64
import json
import shutil
import tempfile
from datetime import timedelta
from unittest.mock import patch

import cv2
import numpy as np
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .face_utils import verify_face_match
from .models import Admin, BehavioralAnomaly, BehavioralBaseline, CheatingAudio, CheatingEvent, Department, Exam, Question, Student, Teacher, UserProfile


class StudentAuthFlowTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.settings_ctx = self.settings(MEDIA_ROOT=self.temp_media)
        self.settings_ctx.enable()

    def tearDown(self):
        self.settings_ctx.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    @patch("proctoring.registration_views.extract_face_signature")
    @patch("proctoring.registration_views.decode_base64_image")
    def test_student_registration_with_webcam_capture_creates_profile(self, mock_decode, mock_extract):
        mock_decode.return_value = np.zeros((200, 200, 3), dtype=np.uint8)
        mock_extract.return_value = {
            "vector": [0.9, 0.1, 0.4],
            "histogram": [0.5, 0.3, 0.2],
        }

        response = self.client.post(
            reverse("student_register_page"),
            data={
                "name": "Asha Nair",
                "student_id": "CSE2401",
                "email": "asha@example.edu",
                "password": "StrongPass1",
                "department": "Computer Science",
                "course": "B.Tech Computer Science",
                "academic_stage": "Semester 6",
                "address": "Kochi, Kerala",
                "captured_photo": "data:image/jpeg;base64,dummy",
                "id_proof": SimpleUploadedFile(
                    "college-id.pdf",
                    b"%PDF-1.4 student id",
                    content_type="application/pdf",
                ),
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])

        student = Student.objects.get(email="asha@example.edu")
        self.assertEqual(student.student_id, "CSE2401")
        self.assertEqual(student.registration_id, "CSE2401")
        self.assertEqual(student.department.name, "Computer Science")
        self.assertEqual(student.course, "B.Tech Computer Science")
        self.assertEqual(student.academic_stage, "Semester 6")
        self.assertIsNotNone(student.face_encoding)
        self.assertTrue(bool(student.id_proof))
        self.assertEqual(student.id_proof_status, Student.IdProofStatus.PENDING)
        self.assertTrue(student.user.check_password("StrongPass1"))

    def test_student_can_login_with_college_id(self):
        department = Department.objects.create(name="Electronics")
        user = User.objects.create_user(
            username="student@example.edu",
            email="student@example.edu",
            password="StrongPass1",
        )
        profile = UserProfile.objects.create(user=user, role="student")
        Student.objects.create(
            user=user,
            profile=profile,
            name="Student User",
            email="student@example.edu",
            student_id="ECE111",
            registration_id="ECE111",
            department=department,
            academic_stage="Year 2",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
        )

        response = self.client.post(
            reverse("role_login"),
            data={
                "identifier": "ECE111",
                "password": "StrongPass1",
                "role": "student",
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["redirect_url"], "/student/dashboard/")

    @patch("proctoring.views.decode_base64_image")
    @patch("proctoring.views.extract_face_signature")
    def test_verify_photo_uses_stored_face_signature(self, mock_extract, mock_decode):
        signature = {
            "box": [30, 30, 120, 120],
            "vector": [0.6, 0.1, 0.3, 0.7],
            "histogram": [0.2, 0.5, 0.3, 0.4],
            "gradient_vector": [0.4, 0.3, 0.7, 0.8],
            "lbp_histogram": [0.1, 0.4, 0.3, 0.2],
            "face_image": [0] * (96 * 96),
            "face_shape": [96, 96],
            "embedding": [0.01] * 128,
        }
        mock_decode.return_value = np.zeros((200, 200, 3), dtype=np.uint8)
        mock_extract.return_value = signature

        department = Department.objects.create(name="Mechanical")
        user = User.objects.create_user(
            username="verify@example.edu",
            email="verify@example.edu",
            password="StrongPass1",
        )
        profile = UserProfile.objects.create(user=user, role="student")
        Student.objects.create(
            user=user,
            profile=profile,
            name="Verify Student",
            email="verify@example.edu",
            student_id="ME101",
            registration_id="ME101",
            department=department,
            academic_stage="Semester 2",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            face_encoding=signature,
        )

        self.client.force_login(user)
        response = self.client.post(
            reverse("verify_photo"),
            data=json.dumps({"captured_photo": "data:image/jpeg;base64,dummy"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertTrue(payload["verified"])
        self.assertGreater(payload["match_score"], 0.0)
        self.assertIsNotNone(payload["face_distance"])
        self.assertLessEqual(payload["face_distance"], 0.47)


class FaceVerificationHeuristicsTests(TestCase):
    @patch("proctoring.face_utils.get_face_lbph_confidence", return_value=None)
    @patch("proctoring.face_utils.get_face_correlation_similarity", return_value=0.74)
    @patch("proctoring.face_utils.get_face_template_similarity", return_value=0.67)
    @patch("proctoring.face_utils.get_face_embedding_distance", return_value=None)
    @patch("proctoring.face_utils.compare_face_signatures", return_value=0.72)
    def test_verify_face_match_accepts_strong_visual_match_without_embeddings(
        self,
        _mock_similarity,
        _mock_distance,
        _mock_template,
        _mock_correlation,
        _mock_lbph,
    ):
        result = verify_face_match({"reference": True}, {"probe": True})

        self.assertTrue(result["verified"])
        self.assertEqual(result["match_score"], 0.72)
        self.assertIsNone(result["face_distance"])
        self.assertTrue(result["template_similarity"] >= 0.64)
        self.assertTrue(result["correlation_similarity"] >= 0.70)

    @patch("proctoring.face_utils.get_face_lbph_confidence", return_value=None)
    @patch("proctoring.face_utils.get_face_correlation_similarity", return_value=0.66)
    @patch("proctoring.face_utils.get_face_template_similarity", return_value=0.61)
    @patch("proctoring.face_utils.get_face_embedding_distance", return_value=None)
    @patch("proctoring.face_utils.compare_face_signatures", return_value=0.72)
    def test_verify_face_match_rejects_weak_visual_match_without_embeddings(
        self,
        _mock_similarity,
        _mock_distance,
        _mock_template,
        _mock_correlation,
        _mock_lbph,
    ):
        result = verify_face_match({"reference": True}, {"probe": True})

        self.assertFalse(result["verified"])


class AdminDepartmentManagementTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="Computer Science")
        self.admin_user = User.objects.create_user(
            username="admin@example.com",
            email="admin@example.com",
            password="StrongPass1",
            is_staff=True,
            is_superuser=True,
        )
        admin_profile = UserProfile.objects.create(user=self.admin_user, role="admin", employee_id="ADM01")
        Admin.objects.create(
            user=self.admin_user,
            profile=admin_profile,
            employee_id="ADM01",
            name="Exam Cell Admin",
            email="admin@example.com",
        )
        self.client.force_login(self.admin_user)

    def test_admin_departments_page_can_create_department(self):
        response = self.client.post(
            reverse("admin_departments"),
            data={
                "department_name": "Civil Engineering",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Department.objects.filter(name="Civil Engineering").exists())

    def test_admin_departments_page_rejects_duplicate_name_with_case_and_spacing_changes(self):
        response = self.client.post(
            reverse("admin_departments"),
            data={
                "department_name": "  computer   science  ",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Department.objects.filter(name__iexact="Computer Science").count(), 1)
        messages = list(response.context["messages"])
        self.assertTrue(any("already exists" in str(message) for message in messages))

    def test_admin_departments_page_rejects_invalid_characters(self):
        response = self.client.post(
            reverse("admin_departments"),
            data={
                "department_name": "Civil Engineering!!!",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Department.objects.filter(name="Civil Engineering!!!").exists())
        messages = list(response.context["messages"])
        self.assertTrue(any("Use only letters" in str(message) for message in messages))

    def test_admin_departments_page_rejects_numeric_only_name(self):
        response = self.client.post(
            reverse("admin_departments"),
            data={
                "department_name": "12345",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Department.objects.filter(name="12345").exists())
        messages = list(response.context["messages"])
        self.assertTrue(any("must contain at least one letter" in str(message) for message in messages))

    def test_admin_departments_page_can_update_department(self):
        response = self.client.post(
            reverse("admin_departments"),
            data={
                "action": "update",
                "department_id": str(self.department.id),
                "department_name": "Computer Science and Engineering",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.department.refresh_from_db()
        self.assertEqual(self.department.name, "Computer Science and Engineering")
        messages = list(response.context["messages"])
        self.assertTrue(any("updated" in str(message) for message in messages))

    def test_admin_departments_page_rejects_duplicate_name_on_update(self):
        other_department = Department.objects.create(name="Mechanical Engineering")

        response = self.client.post(
            reverse("admin_departments"),
            data={
                "action": "update",
                "department_id": str(other_department.id),
                "department_name": " computer   science ",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        other_department.refresh_from_db()
        self.assertEqual(other_department.name, "Mechanical Engineering")
        messages = list(response.context["messages"])
        self.assertTrue(any("already exists" in str(message) for message in messages))

    def test_admin_departments_page_can_delete_unused_department(self):
        removable_department = Department.objects.create(name="Biotechnology")

        response = self.client.post(
            reverse("admin_departments"),
            data={
                "action": "delete",
                "department_id": str(removable_department.id),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Department.objects.filter(id=removable_department.id).exists())
        messages = list(response.context["messages"])
        self.assertTrue(any("deleted successfully" in str(message) for message in messages))

    def test_admin_departments_page_blocks_delete_when_department_is_in_use(self):
        user = User.objects.create_user(
            username="teacher@example.com",
            email="teacher@example.com",
            password="StrongPass1",
        )
        profile = UserProfile.objects.create(user=user, role="teacher", employee_id="EMP100")
        Teacher.objects.create(
            user=user,
            profile=profile,
            employee_id="EMP100",
            name="Teacher In Use",
            email="teacher@example.com",
            department=self.department,
            subjects="Physics",
        )

        response = self.client.post(
            reverse("admin_departments"),
            data={
                "action": "delete",
                "department_id": str(self.department.id),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(Department.objects.filter(id=self.department.id).exists())
        messages = list(response.context["messages"])
        self.assertTrue(any("cannot be deleted" in str(message) for message in messages))

    def test_admin_teacher_registration_rejects_invalid_employee_id(self):
        response = self.client.post(
            reverse("teacher_registration_page"),
            data={
                "name": "Teacher Valid",
                "email": "teacher.valid@example.com",
                "password": "StrongPass1",
                "employee_id": "EMP 01!",
                "department": str(self.department.id),
                "subjects": "Mathematics, Physics",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertFalse(payload["success"])
        self.assertIn("Employee ID", payload["error"])
        self.assertFalse(Teacher.objects.filter(email="teacher.valid@example.com").exists())

    def test_admin_teacher_registration_page_includes_csrf_token(self):
        response = self.client.get(reverse("teacher_registration_page"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_admin_teacher_registration_accepts_valid_payload(self):
        response = self.client.post(
            reverse("teacher_registration_page"),
            data={
                "name": "Teacher Valid",
                "email": "teacher.valid@example.com",
                "password": "StrongPass1",
                "employee_id": "EMP-100",
                "department": str(self.department.id),
                "subjects": "Mathematics, Physics",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertTrue(Teacher.objects.filter(email="teacher.valid@example.com").exists())

    @patch("proctoring.dashboard_views.save_system_config")
    def test_admin_settings_rejects_out_of_range_warning_limit(self, mock_save_system_config):
        response = self.client.post(
            reverse("admin_settings"),
            data={
                "max_warnings": "40",
                "grace_period": "5",
                "cooldown": "3",
                "webcam_monitoring": "on",
                "auto_submit": "on",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        mock_save_system_config.assert_not_called()
        messages = list(response.context["messages"])
        self.assertTrue(any("Maximum warnings" in str(message) for message in messages))

    def test_admin_settings_requires_at_least_one_safeguard(self):
        response = self.client.post(
            reverse("admin_settings"),
            data={
                "max_warnings": "8",
                "grace_period": "5",
                "cooldown": "3",
                "auto_submit": "on",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        messages = list(response.context["messages"])
        self.assertTrue(any("Enable at least one monitoring" in str(message) for message in messages))

    def test_admin_evidence_viewer_shows_only_real_flagged_media(self):
        attempt = Exam.objects.create(
            student=Student.objects.create(
                name="Evidence Student",
                email="evidence.student@example.com",
                student_id="STU100",
                registration_id="REG100",
                department=self.department,
                academic_stage="Semester 5",
                photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            ),
            teacher=Teacher.objects.create(
                employee_id="EMP200",
                name="Evidence Teacher",
                email="evidence.teacher@example.com",
                department=self.department,
                subjects="Networks",
            ),
            department=self.department,
            exam_name="Signals Midterm",
            status="ongoing",
        )
        real_event = CheatingEvent.objects.create(
            student=attempt.student,
            exam=attempt,
            event_type="unauthorized_device",
            description="Phone detected",
            severity="high",
            cheating_flag=True,
        )
        CheatingImage.objects.create(
            event=real_event,
            image=SimpleUploadedFile("evidence.jpg", b"image-bytes", content_type="image/jpeg"),
        )
        CheatingAudio.objects.create(
            event=real_event,
            audio=SimpleUploadedFile("clip.webm", b"audio-bytes", content_type="audio/webm"),
        )

        placeholder_event = CheatingEvent.objects.create(
            student=attempt.student,
            exam=attempt,
            event_type="audio_anomaly",
            description="Placeholder record",
            severity="medium",
            cheating_flag=True,
        )
        CheatingAudio.objects.create(event=placeholder_event)

        ignored_event = CheatingEvent.objects.create(
            student=attempt.student,
            exam=attempt,
            event_type="gaze_alert",
            description="Not a flagged case",
            severity="low",
            cheating_flag=False,
        )
        CheatingImage.objects.create(
            event=ignored_event,
            image=SimpleUploadedFile("ignored.jpg", b"ignored-bytes", content_type="image/jpeg"),
        )

        response = self.client.get(reverse("admin_malpractice_evidence"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["image_count"], 1)
        self.assertEqual(response.context["audio_count"], 1)
        self.assertEqual(response.context["image_records"].count(), 1)
        self.assertEqual(response.context["audio_records"].count(), 1)
        self.assertContains(response, "Signals Midterm")
        self.assertNotContains(response, "Placeholder record")

    def test_admin_student_rejection_requires_review_reason(self):
        student_user = User.objects.create_user(
            username="student.review@example.com",
            email="student.review@example.com",
            password="StrongPass1",
        )
        student_profile = UserProfile.objects.create(user=student_user, role="student")
        student = Student.objects.create(
            user=student_user,
            profile=student_profile,
            name="Student Review",
            email="student.review@example.com",
            student_id="CSE123",
            registration_id="CSE123",
            department=self.department,
            academic_stage="Semester 3",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            id_proof=SimpleUploadedFile("id-proof.pdf", b"%PDF-1.4 proof", content_type="application/pdf"),
            id_proof_status=Student.IdProofStatus.PENDING,
        )

        response = self.client.post(
            reverse("admin_student_verification"),
            data={
                "student_id": student.id,
                "action": "reject",
                "review_notes": "too short",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        student.refresh_from_db()
        self.assertEqual(student.id_proof_status, Student.IdProofStatus.PENDING)
        messages = list(response.context["messages"])
        self.assertTrue(any("rejection reason" in str(message) for message in messages))

    def test_admin_student_verification_keeps_selected_filter_after_review(self):
        student_user = User.objects.create_user(
            username="student.keepfilter@example.com",
            email="student.keepfilter@example.com",
            password="StrongPass1",
        )
        student_profile = UserProfile.objects.create(user=student_user, role="student")
        student = Student.objects.create(
            user=student_user,
            profile=student_profile,
            name="Student Keep Filter",
            email="student.keepfilter@example.com",
            student_id="ECE200",
            registration_id="ECE200",
            department=self.department,
            academic_stage="Semester 4",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            id_proof=SimpleUploadedFile("id-proof.pdf", b"%PDF-1.4 proof", content_type="application/pdf"),
            id_proof_status=Student.IdProofStatus.PENDING,
        )

        response = self.client.post(
            reverse("admin_student_verification"),
            data={
                "student_id": student.id,
                "action": "approve",
                "review_notes": "Verified against student record.",
                "return_status": "pending",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.endswith("?status=pending") or response.url.endswith("/admin/student-verification/"))
        student.refresh_from_db()
        self.assertEqual(student.id_proof_status, Student.IdProofStatus.APPROVED)

    def test_admin_student_verification_hides_review_actions_when_id_not_uploaded(self):
        student_user = User.objects.create_user(
            username="student.noproof@example.com",
            email="student.noproof@example.com",
            password="StrongPass1",
        )
        student_profile = UserProfile.objects.create(user=student_user, role="student")
        Student.objects.create(
            user=student_user,
            profile=student_profile,
            name="Student No Proof",
            email="student.noproof@example.com",
            student_id="ME300",
            registration_id="ME300",
            department=self.department,
            academic_stage="Semester 2",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            id_proof_status=Student.IdProofStatus.NOT_UPLOADED,
        )

        response = self.client.get(reverse("admin_student_verification") + "?status=not_uploaded")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Approve and reject actions are available after the student uploads an ID proof.")
        self.assertNotContains(response, 'name="action" value="approve"', html=False)
        self.assertNotContains(response, 'name="action" value="reject"', html=False)

    def test_admin_can_delete_student_from_admin_students_page(self):
        student_user = User.objects.create_user(
            username="student.remove@example.com",
            email="student.remove@example.com",
            password="StrongPass1",
        )
        student_profile = UserProfile.objects.create(user=student_user, role="student")
        student = Student.objects.create(
            user=student_user,
            profile=student_profile,
            name="Student Remove",
            email="student.remove@example.com",
            student_id="CS400",
            registration_id="CS400",
            department=self.department,
            academic_stage="Semester 7",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
        )

        response = self.client.post(reverse("delete_student", args=[student.id]), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Student.objects.filter(id=student.id).exists())
        self.assertFalse(User.objects.filter(id=student_user.id).exists())
        messages = list(response.context["messages"])
        self.assertTrue(any("removed successfully" in str(message) for message in messages))


class TeacherModuleTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="Computer Science")
        self.other_department = Department.objects.create(name="Electronics")

        self.teacher_user = User.objects.create_user(
            username="teacher@example.com",
            email="teacher@example.com",
            password="StrongPass1",
            is_staff=True,
        )
        teacher_profile = UserProfile.objects.create(user=self.teacher_user, role="teacher", employee_id="T100")
        self.teacher = Teacher.objects.create(
            user=self.teacher_user,
            profile=teacher_profile,
            employee_id="T100",
            name="Teacher One",
            email="teacher@example.com",
            department=self.department,
            subjects="AI, ML",
        )

        self.student_user = User.objects.create_user(
            username="student@example.com",
            email="student@example.com",
            password="StrongPass1",
        )
        student_profile = UserProfile.objects.create(user=self.student_user, role="student")
        self.student = Student.objects.create(
            user=self.student_user,
            profile=student_profile,
            name="Student One",
            email="student@example.com",
            student_id="CSE001",
            registration_id="CSE001",
            department=self.department,
            academic_stage="Semester 6",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            id_proof_status=Student.IdProofStatus.APPROVED,
        )

    def test_teacher_dashboard_route_renders(self):
        self.client.force_login(self.teacher_user)
        response = self.client.get(reverse("teacher_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Question Bank")
        self.assertContains(response, "Live Monitoring")

    def test_create_exam_accepts_one_word_questions(self):
        self.client.force_login(self.teacher_user)
        response = self.client.post(
            reverse("create_exam"),
            data=json.dumps(
                {
                    "title": "AI Basics",
                    "subject": "Artificial Intelligence",
                    "department_id": self.department.id,
                    "duration": 45,
                    "instructions": "Answer carefully",
                    "status": "draft",
                    "questions": [
                        {
                            "text": "Capital of India?",
                            "type": "one_word",
                            "topic": "GK",
                            "marks": 2,
                            "correct_answer": "Delhi",
                        }
                    ],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        exam = Exam.objects.get(exam_name="AI Basics", student__isnull=True)
        question = exam.questions.get()
        self.assertEqual(question.question_type, "one_word")
        self.assertEqual(question.correct_answer, "Delhi")
        self.assertEqual(exam.department, self.department)

    def test_student_available_exams_are_filtered_by_department(self):
        matching_exam = Exam.objects.create(
            teacher=self.teacher,
            department=self.department,
            exam_name="CSE Exam",
            description="CSE only",
            duration=30,
            status="published",
        )
        Question.objects.create(
            exam=matching_exam,
            teacher=self.teacher,
            text="What is AI?",
            question_type="one_word",
            correct_answer="Artificial Intelligence",
        )

        other_exam = Exam.objects.create(
            teacher=self.teacher,
            department=self.other_department,
            exam_name="ECE Exam",
            description="ECE only",
            duration=30,
            status="published",
        )
        Question.objects.create(
            exam=other_exam,
            teacher=self.teacher,
            text="Voltage unit?",
            question_type="one_word",
            correct_answer="Volt",
        )

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("student_exams"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CSE Exam")
        self.assertNotContains(response, "ECE Exam")

    def test_exam_status_reports_teacher_pause(self):
        paper = Exam.objects.create(
            teacher=self.teacher,
            department=self.department,
            exam_name="Paused Exam",
            description="Pause flow",
            duration=30,
            status="published",
        )
        Question.objects.create(
            exam=paper,
            teacher=self.teacher,
            text="Capital of Kerala?",
            question_type="one_word",
            correct_answer="Thiruvananthapuram",
        )

        attempt = Exam.objects.create(
            student=self.student,
            teacher=self.teacher,
            department=self.department,
            exam_name=paper.exam_name,
            description=paper.description,
            duration=paper.duration,
            status="ongoing",
            started_at=timezone.now(),
            proctoring_settings={
                "teacher_paused": True,
                "teacher_paused_at": timezone.now().isoformat(),
                "paused_seconds": 0,
            },
        )

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("student_exam_status", args=[attempt.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["teacher_paused"])
        self.assertEqual(payload["status"], "ongoing")


class StudentModuleTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="Computer Science")
        self.admin_user = User.objects.create_user(
            username="admin-verifier@example.com",
            email="admin-verifier@example.com",
            password="StrongPass1",
            is_staff=True,
            is_superuser=True,
        )
        admin_profile = UserProfile.objects.create(user=self.admin_user, role="admin", employee_id="ADM200")
        self.admin = Admin.objects.create(
            user=self.admin_user,
            profile=admin_profile,
            employee_id="ADM200",
            name="Exam Cell Verifier",
            email="admin-verifier@example.com",
        )
        self.teacher_user = User.objects.create_user(
            username="teacher2@example.com",
            email="teacher2@example.com",
            password="StrongPass1",
            is_staff=True,
        )
        teacher_profile = UserProfile.objects.create(user=self.teacher_user, role="teacher", employee_id="T101")
        self.teacher = Teacher.objects.create(
            user=self.teacher_user,
            profile=teacher_profile,
            employee_id="T101",
            name="Teacher Two",
            email="teacher2@example.com",
            department=self.department,
            subjects="Networks",
        )

        self.student_user = User.objects.create_user(
            username="student2@example.com",
            email="student2@example.com",
            password="StrongPass1",
        )
        student_profile = UserProfile.objects.create(user=self.student_user, role="student")
        self.student = Student.objects.create(
            user=self.student_user,
            profile=student_profile,
            name="Student Two",
            email="student2@example.com",
            student_id="CSE002",
            registration_id="CSE002",
            department=self.department,
            academic_stage="Semester 4",
            photo=SimpleUploadedFile("face.jpg", b"face-bytes", content_type="image/jpeg"),
            id_proof=SimpleUploadedFile("id-proof.pdf", b"%PDF-1.4 proof", content_type="application/pdf"),
            id_proof_status=Student.IdProofStatus.APPROVED,
        )

        self.paper = Exam.objects.create(
            teacher=self.teacher,
            department=self.department,
            exam_name="Operating Systems",
            description="Core subject paper",
            instructions="Keep the camera on.",
            duration=30,
            status="published",
            rules={
                "webcam_required": True,
                "audio_monitoring": True,
                "disable_navigation": True,
                "disable_copy_paste": True,
            },
        )
        Question.objects.create(
            exam=self.paper,
            teacher=self.teacher,
            text="Kernel type?",
            question_type="one_word",
            correct_answer="Monolithic",
        )

    def test_student_module_routes_render(self):
        self.client.force_login(self.student_user)

        dashboard_response = self.client.get(reverse("student_dashboard"))
        exams_response = self.client.get(reverse("student_exams"))
        profile_response = self.client.get(reverse("student_profile"))
        notifications_response = self.client.get(reverse("student_notifications"))

        self.assertEqual(dashboard_response.status_code, 200)
        self.assertEqual(exams_response.status_code, 200)
        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(notifications_response.status_code, 200)
        self.assertContains(dashboard_response, "Student Dashboard")
        self.assertContains(exams_response, "Filter Exams")
        self.assertContains(profile_response, "Profile Details")
        self.assertContains(notifications_response, "Notifications")

    def test_precheck_redirects_to_instructions_page(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("pre_exam_check", args=[self.paper.id]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse("student_exam_instructions", args=[self.paper.id]),
        )

    def test_start_exam_uses_new_start_route(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("start_exam", args=[self.paper.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        attempt = Exam.objects.get(student=self.student, exam_name="Operating Systems")
        self.assertEqual(
            payload["redirect_url"],
            reverse("student_exam_start", args=[attempt.id]),
        )

    def test_student_profile_can_store_id_proof(self):
        self.client.force_login(self.student_user)
        response = self.client.post(
            reverse("student_profile"),
            data={
                "action": "profile",
                "name": "Student Two",
                "academic_stage": "Semester 5",
                "location": "Main Campus",
                "address": "Hostel Block A",
                "id_proof": SimpleUploadedFile(
                    "student-card.pdf",
                    b"%PDF-1.4 id proof",
                    content_type="application/pdf",
                ),
            },
        )

        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.academic_stage, "Semester 5")
        self.assertEqual(self.student.location, "Main Campus")
        self.assertTrue(bool(self.student.id_proof))
        self.assertEqual(self.student.id_proof_status, Student.IdProofStatus.PENDING)

    def test_start_exam_requires_admin_approval(self):
        self.student.id_proof_status = Student.IdProofStatus.PENDING
        self.student.save(update_fields=["id_proof_status"])

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("start_exam", args=[self.paper.id]))

        self.assertEqual(response.status_code, 403)
        payload = response.json()
        self.assertFalse(payload["success"])
        self.assertIn("waiting for Exam Cell verification", payload["error"])

    def test_unapproved_student_cannot_see_available_exam_cards(self):
        self.student.id_proof_status = Student.IdProofStatus.PENDING
        self.student.save(update_fields=["id_proof_status"])

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("student_exams"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Operating Systems")

    def test_admin_can_approve_student_id_proof(self):
        self.student.id_proof_status = Student.IdProofStatus.PENDING
        self.student.save(update_fields=["id_proof_status"])

        self.client.force_login(self.admin_user)
        response = self.client.post(
            reverse("admin_student_verification"),
            data={
                "student_id": self.student.id,
                "action": "approve",
                "review_notes": "College ID matches the registration record.",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.id_proof_status, Student.IdProofStatus.APPROVED)
        self.assertEqual(self.student.id_proof_reviewed_by, self.admin)
        self.assertIn("matches", self.student.id_proof_review_notes)

    @patch("proctoring.views.run_gaze_analysis")
    @patch("proctoring.views.run_object_detection")
    @patch("proctoring.views.run_audio_analysis")
    def test_analyze_frame_logs_audio_anomaly_and_returns_live_ai_signals(
        self,
        mock_audio_analysis,
        mock_object_detection,
        mock_gaze_analysis,
    ):
        attempt = Exam.objects.create(
            student=self.student,
            teacher=self.teacher,
            department=self.department,
            exam_name=self.paper.exam_name,
            description=self.paper.description,
            instructions=self.paper.instructions,
            duration=self.paper.duration,
            status="ongoing",
            started_at=timezone.now() - timedelta(seconds=15),
            rules={
                "webcam_required": True,
                "audio_monitoring": True,
            },
            max_warnings=5,
        )

        mock_gaze_analysis.return_value = {
            "gaze": "center",
            "away": False,
            "confidence": 0.0,
            "available": True,
        }
        mock_object_detection.return_value = {
            "available": True,
            "labels": [],
            "person_count": 1,
            "detected_objects": [],
        }
        mock_audio_analysis.return_value = {
            "audio_detected": True,
            "level": 0.36,
            "threshold": 0.14,
            "reason": "audio_anomaly",
            "severity": "high",
            "available": True,
        }

        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        ok, buffer = cv2.imencode(".jpg", frame)
        self.assertTrue(ok)
        image_data = "data:image/jpeg;base64," + base64.b64encode(buffer.tobytes()).decode("utf-8")

        self.client.force_login(self.student_user)
        response = self.client.post(
            reverse("analyze_frame"),
            data=json.dumps(
                {
                    "image": image_data,
                    "audio_level": 0.36,
                    "microphone_ready": True,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertTrue(payload["audio_alert"])
        self.assertEqual(payload["audio_reason"], "audio_anomaly")
        self.assertEqual(payload["gaze_direction"], "center")

        attempt.refresh_from_db()
        self.assertEqual(attempt.warning_count, 1)
        event = CheatingEvent.objects.get(exam=attempt)
        self.assertIn("Audio anomaly detected", event.description)
        self.assertTrue(CheatingAudio.objects.filter(event=event).exists())

    def test_behavioral_calibration_flow_creates_baseline_and_warning_event(self):
        attempt = Exam.objects.create(
            student=self.student,
            teacher=self.teacher,
            department=self.department,
            exam_name=self.paper.exam_name,
            description=self.paper.description,
            instructions=self.paper.instructions,
            duration=self.paper.duration,
            status="ongoing",
            started_at=timezone.now() - timedelta(seconds=20),
            max_warnings=5,
        )

        self.client.force_login(self.student_user)
        start_response = self.client.post(
            reverse("start_calibration"),
            data={"exam_id": attempt.id},
        )
        self.assertEqual(start_response.status_code, 200)
        start_payload = start_response.json()
        self.assertTrue(start_payload["success"])

        baseline = BehavioralBaseline.objects.get(id=start_payload["baseline_id"])
        self.assertEqual(baseline.exam, attempt)

        self.client.post(
            reverse("collect_baseline_data"),
            data={
                "baseline_id": baseline.id,
                "data_type": "typing_rhythm",
                "typing_variance": 1.0,
            },
        )
        self.client.post(
            reverse("collect_baseline_data"),
            data={
                "baseline_id": baseline.id,
                "data_type": "mouse_pattern",
                "mouse_data": json.dumps({"avg_speed": 10.0, "samples": 8}),
            },
        )
        complete_response = self.client.post(
            reverse("complete_calibration"),
            data={"baseline_id": baseline.id},
        )
        self.assertEqual(complete_response.status_code, 200)

        adaptive_response = self.client.post(
            reverse("adaptive_proctoring_check"),
            data={
                "exam_id": attempt.id,
                "typing_variance": 3.2,
                "mouse_pattern": json.dumps({"avg_speed": 30.0, "samples": 12}),
            },
        )
        self.assertEqual(adaptive_response.status_code, 200)
        adaptive_payload = adaptive_response.json()
        self.assertTrue(adaptive_payload["success"])
        self.assertGreaterEqual(adaptive_payload["anomalies_detected"], 1)

        attempt.refresh_from_db()
        self.assertEqual(attempt.warning_count, 1)
        self.assertTrue(BehavioralAnomaly.objects.filter(exam=attempt).exists())
        self.assertTrue(
            CheatingEvent.objects.filter(exam=attempt, event_type="behavioral_anomaly").exists()
        )

    def test_upload_audio_evidence_attaches_clip_to_event(self):
        attempt = Exam.objects.create(
            student=self.student,
            teacher=self.teacher,
            department=self.department,
            exam_name=self.paper.exam_name,
            description=self.paper.description,
            instructions=self.paper.instructions,
            duration=self.paper.duration,
            status="ongoing",
            started_at=timezone.now() - timedelta(seconds=20),
        )
        event = CheatingEvent.objects.create(
            student=self.student,
            exam=attempt,
            event_type="audio_anomaly",
            description="Audio anomaly detected",
            severity="high",
            cheating_flag=True,
        )
        audio_record = CheatingAudio.objects.create(event=event)

        self.client.force_login(self.student_user)
        response = self.client.post(
            reverse("upload_audio_evidence"),
            data={
                "event_id": event.id,
                "audio": SimpleUploadedFile(
                    "clip.webm",
                    b"fake-audio-data",
                    content_type="audio/webm",
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["success"])
        audio_record.refresh_from_db()
        self.assertTrue(bool(audio_record.audio))
