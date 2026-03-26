import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from proctoring.models import Teacher, Student, Exam, CheatingEvent, Department
from django.utils import timezone
from django.contrib.auth.models import User
from django.contrib.auth.hashers import make_password

def seed():
    # Ensure a department exists
    dept, _ = Department.objects.get_or_create(name="Computer Science")
    
    # Ensure a teacher exists
    user_t, _ = User.objects.get_or_create(username="teacher@test.com", defaults={'email':"teacher@test.com", 'password': make_password("password123")})
    teacher, _ = Teacher.objects.get_or_create(user=user_t, defaults={'name': "Test Teacher", 'email': "teacher@test.com", 'employee_id': "T001", 'department': dept, 'subjects': "AI, Python"})
    
    # Ensure a student exists
    user_s, _ = User.objects.get_or_create(username="student@test.com", defaults={'email':"student@test.com", 'password': make_password("password123")})
    student, _ = Student.objects.get_or_create(user=user_s, defaults={'name': "Test Student", 'email': "student@test.com"})
    
    # Ensure a paper exists (Exam where student is None)
    paper, _ = Exam.objects.get_or_create(teacher=teacher, student__isnull=True, exam_name="Midterm AI", defaults={'description': "AI Fundamentals", 'status': "published", 'total_questions': 10})
    
    # Create some malpractice alerts
    CheatingEvent.objects.get_or_create(
        student=student, 
        exam=paper, 
        event_type='face_not_detected',
        defaults={
            'description': 'Face not detected for 15 seconds',
            'severity': 'high',
            'timestamp': timezone.now()
        }
    )
    
    CheatingEvent.objects.get_or_create(
        student=student, 
        exam=paper, 
        event_type='tab_switch',
        defaults={
            'description': 'Frequent tab switching detected (3 times)',
            'severity': 'medium',
            'timestamp': timezone.now() - timezone.timedelta(minutes=5)
        }
    )
    
    print("Successfully seeded teacher, student, Paper, and Malpractice Alerts!")

if __name__ == "__main__":
    seed()
