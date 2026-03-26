from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import datetime
import pytz

# =========================================================
# TIMEZONE CONFIG (INDIA)
# =========================================================
INDIA_TZ = pytz.timezone("Asia/Kolkata")


def get_india_time():
    return timezone.now().astimezone(INDIA_TZ)


# =========================================================
# USER ROLES
# =========================================================
class UserRole(models.TextChoices):
    ADMIN = 'admin', 'Admin (Exam Cell)'
    TEACHER = 'teacher', 'Teacher (Exam Conductor)'
    STUDENT = 'student', 'Student (Exam Candidate)'

# =========================================================
# COLLEGE MANAGEMENT
# =========================================================
class College(models.Model):
    name = models.CharField(max_length=200)
    domain = models.CharField(max_length=100, unique=True, help_text="College email domain (e.g., college.edu)")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.name} ({self.domain})"
    
    class Meta:
        verbose_name = "College"
        verbose_name_plural = "Colleges"

# =========================================================
# USER PROFILE (UNIFIED ROLE MANAGEMENT)
# =========================================================
class Department(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return self.name

class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=UserRole.choices)
    employee_id = models.CharField(max_length=50, null=True, blank=True)
    
    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"
    
    class Meta:
        verbose_name = "User Profile"
        verbose_name_plural = "User Profiles"

# =========================================================
# ADMIN (EXAM CELL)
# =========================================================
class Admin(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="admin",
        null=True,
        blank=True
    )
    profile = models.OneToOneField(
        UserProfile,
        on_delete=models.CASCADE,
        related_name="admin_profile",
        null=True,
        blank=True
    )
    employee_id = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, null=True, blank=True)
    department = models.CharField(max_length=100, default="Exam Cell")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.name} ({self.profile.get_role_display() if self.profile else 'Admin'})"
    
    class Meta:
        verbose_name = "Admin"
        verbose_name_plural = "Admins"

# =========================================================
# TEACHER (EXAM CONDUCTOR)
# =========================================================
class Teacher(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="teacher",
        null=True,
        blank=True
    )
    profile = models.OneToOneField(
        UserProfile,
        on_delete=models.CASCADE,
        related_name="teacher_profile",
        null=True,
        blank=True
    )
    employee_id = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, null=True, blank=True)
    registration_id = models.CharField(max_length=20, unique=True, null=True, blank=True)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, null=True, blank=True)
    subjects = models.CharField(max_length=500, help_text="Comma-separated subjects")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_teachers"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"{self.name} ({self.profile.get_role_display() if self.profile else 'Teacher'})"
    
    class Meta:
        verbose_name = "Teacher"
        verbose_name_plural = "Teachers"

# =========================================================
# STUDENT (EXAM CANDIDATE)
# =========================================================
class Student(models.Model):
    class IdProofStatus(models.TextChoices):
        NOT_UPLOADED = "not_uploaded", "Not Uploaded"
        PENDING = "pending", "Pending Review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="student",
        null=True,
        blank=True
    )
    profile = models.OneToOneField(
        UserProfile,
        on_delete=models.CASCADE,
        related_name="student_profile",
        null=True,
        blank=True
    )
    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    address = models.TextField(null=True, blank=True)
    location = models.CharField(max_length=255, null=True, blank=True)
    registration_id = models.CharField(max_length=20, unique=True, null=True, blank=True)
    
    # Student authentication fields
    student_id = models.CharField(max_length=50, unique=True, null=True, blank=True, help_text="College student ID")
    college = models.ForeignKey(College, on_delete=models.PROTECT, null=True, blank=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="students",
    )
    course = models.CharField(
        max_length=150,
        null=True,
        blank=True,
        help_text="Program or course name",
    )
    academic_stage = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text="Current year or semester",
    )
    
    photo = models.ImageField(upload_to="student_photos/")
    id_proof = models.FileField(upload_to="student_ids/", null=True, blank=True)
    id_proof_status = models.CharField(
        max_length=20,
        choices=IdProofStatus.choices,
        default=IdProofStatus.NOT_UPLOADED,
    )
    id_proof_review_notes = models.TextField(null=True, blank=True)
    id_proof_reviewed_at = models.DateTimeField(null=True, blank=True)
    id_proof_reviewed_by = models.ForeignKey(
        Admin,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_students",
    )
    face_encoding = models.JSONField(null=True, blank=True)
    
    feedback = models.TextField(null=True, blank=True, max_length=1000)
    timestamp = models.DateTimeField(default=get_india_time)
    
    def __str__(self):
        return f"{self.name} ({self.student_id or self.email})"

    @property
    def is_id_verified(self):
        return self.id_proof_status == self.IdProofStatus.APPROVED


# =========================================================
# LOCATION TRACKING
# =========================================================
class LocationTracking(models.Model):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="location_logs"
    )
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    accuracy = models.FloatField(null=True, blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)

    timestamp = models.DateTimeField(default=get_india_time)

    def __str__(self):
        return f"{self.student.name} @ {self.timestamp}"


# =========================================================
# EXAM (ONE ATTEMPT = ONE EXAM)
# =========================================================
class Exam(models.Model):
    STATUS_CHOICES = [
        ("ongoing", "Ongoing"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="exams",
        null=True,
        blank=True
    )

    teacher = models.ForeignKey(
        Teacher,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exams"
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exam_papers",
    )

    exam_name = models.CharField(max_length=255, default="Online Proctored Exam")
    description = models.TextField(null=True, blank=True)
    instructions = models.TextField(null=True, blank=True)
    batch = models.CharField(max_length=50, null=True, blank=True)
    section = models.CharField(max_length=10, null=True, blank=True)
    rules = models.JSONField(default=dict, blank=True)
    proctoring_settings = models.JSONField(default=dict, blank=True)
    
    # Timing
    date = models.DateField(null=True, blank=True)
    time = models.TimeField(null=True, blank=True)
    duration = models.IntegerField(default=60, help_text="Duration in minutes")

    total_questions = models.IntegerField(default=0)
    correct_answers = models.IntegerField(default=0)
    percentage_score = models.FloatField(null=True, blank=True)

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("published", "Published"),
        ("ongoing", "Ongoing"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="draft"
    )

    exam_location = models.ForeignKey(
        LocationTracking,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exam_location"
    )

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    warning_count = models.IntegerField(default=0)
    max_warnings = models.IntegerField(default=10)
    created_at = models.DateTimeField(auto_now_add=True)

    def calculate_percentage(self):
        if self.total_questions > 0:
            self.percentage_score = round(
                (self.correct_answers / self.total_questions) * 100, 2
            )
        else:
            self.percentage_score = 0.0
        self.save()

    @property
    def grade(self):
        p = self.percentage_score or 0
        if p >= 90: return "A+"
        if p >= 80: return "A"
        if p >= 70: return "B"
        if p >= 60: return "C"
        if p >= 50: return "D"
        if p >= 40: return "E"
        return "F"

    def __str__(self):
        if self.student:
            return f"{self.exam_name} - {self.student.name}"
        return f"{self.exam_name} - Paper Template"


class Question(models.Model):
    QUESTION_TYPES = [
        ("mcq", "Multiple Choice"),
        ("one_word", "One Word"),
        ("one_line", "One Line"),
        ("paragraph", "Paragraph"),
    ]

    DIFFICULTY_LEVELS = [
        ("easy", "Easy"),
        ("medium", "Medium"),
        ("hard", "Hard"),
    ]

    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        related_name="questions",
        null=True,
        blank=True
    )
    teacher = models.ForeignKey(
        Teacher,
        on_delete=models.SET_NULL,
        related_name="questions",
        null=True,
        blank=True,
    )
    text = models.TextField()
    topic = models.CharField(max_length=120, null=True, blank=True)
    question_type = models.CharField(
        max_length=20,
        choices=QUESTION_TYPES,
        default="mcq"
    )
    difficulty = models.CharField(
        max_length=10,
        choices=DIFFICULTY_LEVELS,
        default="medium"
    )

    # MCQ options
    option_a = models.TextField(null=True, blank=True)
    option_b = models.TextField(null=True, blank=True)
    option_c = models.TextField(null=True, blank=True)
    option_d = models.TextField(null=True, blank=True)

    correct_answer = models.TextField()
    marks = models.IntegerField(default=1)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_options(self):
        if self.question_type == "mcq":
            return [
                ("A", self.option_a),
                ("B", self.option_b),
                ("C", self.option_c),
                ("D", self.option_d),
            ]
        return []

    def __str__(self):
        return f"{self.question_type.upper()} - {self.text[:40]}"


# =========================================================
# STUDENT ANSWERS (ONE-BY-ONE FLOW)
# =========================================================
class StudentAnswer(models.Model):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="answers"
    )
    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        related_name="answers",
        null=True,
        blank=True
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="student_answers"
    )

    answer = models.TextField(null=True, blank=True)
    is_skipped = models.BooleanField(default=False)

    is_correct = models.BooleanField(default=False)
    is_reviewed = models.BooleanField(default=False)
    marks_obtained = models.IntegerField(default=0)

    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("student", "exam", "question")

    def __str__(self):
        return f"{self.student.name} → Q{self.question.id}"


# =========================================================
# BEHAVIORAL BASELINE MODEL
# =========================================================
class BehavioralBaseline(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, null=True, blank=True)
    
    # Calibration metrics (2-3 minutes)
    head_movement_frequency = models.FloatField(default=0.0, help_text="Head movements per minute")
    eye_blink_rate = models.FloatField(default=0.0, help_text="Blinks per minute")
    typing_rhythm = models.FloatField(default=0.0, help_text="Keystrokes per minute variance")
    mouse_movement_pattern = models.JSONField(default=dict, help_text="Mouse movement coordinates and speed")
    
    # Baseline timestamps
    calibration_start = models.DateTimeField(default=get_india_time)
    calibration_end = models.DateTimeField(null=True, blank=True)
    
    # Baseline status
    is_calibrated = models.BooleanField(default=False)
    confidence_score = models.FloatField(default=0.0, help_text="Calibration confidence 0-1")
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = "Behavioral Baseline"
        verbose_name_plural = "Behavioral Baselines"


# =========================================================
# BEHAVIORAL ANOMALY MODEL
# =========================================================
class BehavioralAnomaly(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE)
    baseline = models.ForeignKey(BehavioralBaseline, on_delete=models.CASCADE)
    
    # Anomaly types
    ANOMALY_TYPES = [
        ('head_movement', 'Abnormal Head Movement'),
        ('eye_blink', 'Unusual Eye Activity'),
        ('typing_pattern', 'Irregular Typing Rhythm'),
        ('mouse_behavior', 'Suspicious Mouse Movement'),
        ('gaze_pattern', 'Unusual Gaze Direction'),
        ('absence_behavior', 'Unusual Absence Patterns'),
    ]
    
    anomaly_type = models.CharField(max_length=20, choices=ANOMALY_TYPES)
    severity = models.CharField(max_length=10, choices=[('low', 'Low'), ('medium', 'Medium'), ('high', 'High')])
    
    # Anomaly metrics
    deviation_score = models.FloatField(default=0.0, help_text="Deviation from baseline (0-1)")
    confidence = models.FloatField(default=0.0, help_text="AI confidence in anomaly detection")
    
    # Context
    timestamp = models.DateTimeField(default=get_india_time)
    duration = models.FloatField(default=0.0, help_text="Duration of anomaly in seconds")
    
    # AI decision
    is_false_positive = models.BooleanField(default=False, help_text="Flagged as potential false positive")
    requires_review = models.BooleanField(default=True, help_text="Needs human review")
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = "Behavioral Anomaly"
        verbose_name_plural = "Behavioral Anomalies"


# =========================================================
# CHEATING EVENTS
# =========================================================
class CheatingEvent(models.Model):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="cheating_events",
        null=True,
        blank=True
    )
    exam = models.ForeignKey(
        'Exam',
        on_delete=models.CASCADE,
        related_name="cheating_events",
        null=True,
        blank=True
    )

    event_type = models.CharField(max_length=50, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    severity = models.CharField(max_length=20, choices=[('low', 'Low'), ('medium', 'Medium'), ('high', 'High')], default='medium')
    cheating_flag = models.BooleanField(default=False)

    detected_objects = models.JSONField(default=list)
    tab_switch_count = models.IntegerField(default=0)

    timestamp = models.DateTimeField(default=get_india_time)

    def __str__(self):
        return f"{self.student} - {self.event_type}"


class CheatingImage(models.Model):
    event = models.ForeignKey(
        CheatingEvent,
        on_delete=models.CASCADE,
        related_name="images"
    )
    image = models.ImageField(upload_to="cheating_images/")
    timestamp = models.DateTimeField(default=get_india_time)


class CheatingAudio(models.Model):
    event = models.ForeignKey(
        CheatingEvent,
        on_delete=models.CASCADE,
        related_name="audios"
    )
    audio = models.FileField(upload_to="cheating_audios/", null=True, blank=True)
    timestamp = models.DateTimeField(default=get_india_time)
