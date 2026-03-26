from django.urls import path
from . import views
from . import auth_views
from . import registration_views
from . import dashboard_views
from . import student_views

urlpatterns = [
    # Public Pages
    path("", views.home, name="home"),
    path("login/", views.login_page, name="login"),
    path("accounts/login/", views.login_page),
    path("register/", registration_views.registration, name="common_registration"),
    path("register/student/", registration_views.registration, name="student_register_page"),
    path("registration/", registration_views.registration, name="registration"),
    
    # Home and Authentication
    path("role-login/", auth_views.role_login, name="role_login"),
    path("logout/", auth_views.logout_view, name="logout"),
    
    # Registration
    path("admin/register/", registration_views.admin_registration, name="admin_registration"),
    path("teacher/register/", registration_views.teacher_registration, name="teacher_registration_page"),
    path("admin/teachers/", dashboard_views.manage_teachers, name="admin_teachers"),
    path("admin/departments/", dashboard_views.admin_departments, name="admin_departments"),
    path("admin/students/", dashboard_views.admin_students, name="admin_students"),
    path("admin/delete-student/<int:student_id>/", dashboard_views.delete_student, name="delete_student"),
    path("admin/student-verification/", dashboard_views.admin_student_verification, name="admin_student_verification"),
    path("admin/exams/", dashboard_views.admin_exam_monitoring, name="admin_exams"),
    path("admin/malpractice-reports/", dashboard_views.admin_malpractice_review, name="admin_malpractice_reports"),
    path("admin/malpractice-evidence/", dashboard_views.admin_evidence_viewer, name="admin_malpractice_evidence"),
    path("admin/performance-analytics/", dashboard_views.admin_performance_analytics, name="admin_performance_analytics"),
    path("admin/malpractice-trends/", dashboard_views.admin_malpractice_trends, name="admin_malpractice_trends"),
    path("admin/reports/", dashboard_views.admin_reports, name="admin_reports"),
    path("admin/reports/export/results/", dashboard_views.admin_export_results_report, name="admin_export_results_report"),
    path("admin/reports/export/malpractice/", dashboard_views.admin_export_malpractice_report, name="admin_export_malpractice_report"),
    path("admin/reports/export/performance/", dashboard_views.admin_export_performance_report, name="admin_export_performance_report"),
    path("admin/settings/", dashboard_views.admin_settings, name="admin_settings"),
    path("admin/manage-teachers/", dashboard_views.manage_teachers, name="manage_teachers"),
    path("admin/delete-teacher/<int:teacher_id>/", dashboard_views.delete_teacher, name="delete_teacher"),
    path("admin/toggle-teacher/<int:teacher_id>/", dashboard_views.toggle_teacher_status, name="toggle_teacher_status"),
    path("admin/malpractice/", dashboard_views.admin_malpractice_review, name="admin_malpractice"),
    
    # API Endpoints
    path("api/colleges/", registration_views.colleges_api, name="colleges_api"),
    
    # Dashboards
    path("admin/dashboard/", dashboard_views.admin_dashboard, name="admin_dashboard"),
    path("teacher/dashboard/", dashboard_views.teacher_dashboard, name="teacher_dashboard"),
    path("student/dashboard/", student_views.student_dashboard, name="student_dashboard"),
    
    # Legacy compatibility (keep existing URLs)
    path("dashboard/", views.dashboard, name="dashboard"),
    path("exam/", views.exam, name="exam"),
    path("video_feed/", views.video_feed, name="video_feed"),
    path("analyze_frame/", views.analyze_frame, name="analyze_frame"),
    path("save_answer/", views.save_answer, name="save_answer"),
    path("check_warning_status/", views.check_warning_status, name="check_warning_status"),
    path("record_tab_switch/", views.record_tab_switch, name="record_tab_switch"),
    path("reset_warnings/", views.reset_warnings, name="reset_warnings"),
    path("adjust_proctoring_settings/", views.adjust_proctoring_settings, name="adjust_proctoring_settings"),
    path("verify_photo/", views.verify_photo, name="verify_photo"),
    path("upload_audio_evidence/", views.upload_audio_evidence, name="upload_audio_evidence"),
    path("start_calibration/", views.start_calibration, name="start_calibration"),
    path("collect_baseline_data/", views.collect_baseline_data, name="collect_baseline_data"),
    path("complete_calibration/", views.complete_calibration, name="complete_calibration"),
    path("adaptive_proctoring_check/", views.adaptive_proctoring_check, name="adaptive_proctoring_check"),
    path("submit_exam/", views.submit_exam, name="submit_exam"),
    path("exam_submission_success/", views.exam_submission_success, name="exam_submission_success"),
    path("result/", views.result, name="result"),
    
    # Teacher Exam Management
    path("teacher/create-exam/", dashboard_views.create_exam, name="create_exam"),
    path("teacher/profile/", dashboard_views.teacher_profile, name="teacher_profile"),
    path("teacher/question-bank/", dashboard_views.question_bank, name="teacher_question_bank"),
    path("teacher/add-question/<int:exam_id>/", dashboard_views.add_question, name="add_question"),
    path("teacher/schedule-exam/", dashboard_views.schedule_exam, name="schedule_exam"),
    path("teacher/exam-control/", dashboard_views.exam_control, name="teacher_exam_control"),
    path("teacher/malpractice/", dashboard_views.teacher_malpractice, name="teacher_malpractice"),
    path("teacher/evidence/", dashboard_views.teacher_evidence, name="teacher_evidence"),
    path("teacher/results/", dashboard_views.teacher_results, name="teacher_results"),
    path("teacher/analytics/", dashboard_views.teacher_analytics, name="teacher_analytics"),
    path("teacher/reports/", dashboard_views.teacher_reports, name="teacher_reports"),
    path("teacher/reports/export/results/", dashboard_views.teacher_export_results_report, name="teacher_export_results_report"),
    path("teacher/reports/export/malpractice/", dashboard_views.teacher_export_malpractice_report, name="teacher_export_malpractice_report"),
    path("teacher/reports/export/performance/", dashboard_views.teacher_export_performance_report, name="teacher_export_performance_report"),
    path("teacher/exams/", dashboard_views.teacher_exams, name="teacher_exams"),
    path("teacher/publish/<int:exam_id>/", dashboard_views.publish_exam, name="publish_exam"),
    path("teacher/live-monitor/", dashboard_views.live_monitoring, name="teacher_live_monitor"),
    path("teacher/live-monitoring/", dashboard_views.live_monitoring, name="live_monitoring"),
    path("teacher/terminate-attempt/<int:attempt_id>/", dashboard_views.terminate_attempt, name="terminate_attempt"),
    
    # Student Exam Flow
    path("student/profile/", student_views.student_profile, name="student_profile"),
    path("student/exams/", student_views.student_exams, name="student_exams"),
    path("student/results/", student_views.student_results, name="student_results"),
    path("student/history/", student_views.student_history, name="student_history"),
    path("student/notifications/", student_views.student_notifications, name="student_notifications"),
    path("student/precheck/<int:exam_id>/", student_views.pre_exam_check, name="pre_exam_check"),
    path("student/exam/<int:exam_id>/instructions/", student_views.student_exam_instructions, name="student_exam_instructions"),
    path("student/exam/<int:exam_id>/verify/", student_views.student_exam_verify, name="student_exam_verify"),
    path("student/start/<int:exam_id>/", student_views.start_exam, name="start_exam"),
    path("student/exam/<int:exam_id>/", student_views.student_exam, name="student_exam"),
    path("student/exam/<int:exam_id>/start/", student_views.student_exam, name="student_exam_start"),
    path("student/exam-status/<int:exam_id>/", student_views.student_exam_status, name="student_exam_status"),
    path("student/exam/<int:exam_id>/submit/", student_views.student_exam_submit_page, name="student_exam_submit_page"),
    path("student/submit/<int:exam_id>/", student_views.submit_student_exam, name="submit_student_exam"),
    path("student/result/", student_views.student_result, name="student_result"),
    
    # Static pages
    path("create-exam/", views.create_exam_page, name="create_exam_page"),
    path("schedule-exam/", views.schedule_exam_page, name="schedule_exam_page"),
    path("pre-exam/<int:exam_id>/", views.pre_exam_page, name="pre_exam_page"),
    path("report/<int:student_id>/", views.report_page, name="report_page"),
    path("report/<int:student_id>/download/", views.download_report, name="download_report"),
    
    # Separate registration pages entries removed as they were duplicates of lines above
    
    # Separate login pages
    path("login/teacher/", views.teacher_login_page, name="teacher_login"),
    path("login/student/", views.student_login_page, name="student_login"),
]
