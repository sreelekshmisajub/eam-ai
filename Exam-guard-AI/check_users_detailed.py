import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from django.contrib.auth.models import User
from proctoring.models import UserProfile, Student, Teacher, Admin

print("--- User Detailed Check ---")
for user in User.objects.all():
    print(f"User: {user.username} (ID: {user.id})")
    try:
        profile = UserProfile.objects.get(user=user)
        print(f"  Role: {profile.role}")
        
        if profile.role == 'admin':
            try:
                Admin.objects.get(user=user)
                print("  Admin Object: OK")
            except Admin.DoesNotExist:
                print("  Admin Object: MISSING")
        elif profile.role == 'teacher':
            try:
                Teacher.objects.get(user=user)
                print("  Teacher Object: OK")
            except Teacher.DoesNotExist:
                print("  Teacher Object: MISSING")
        elif profile.role == 'student':
            try:
                Student.objects.get(user=user)
                print("  Student Object: OK")
            except Student.DoesNotExist:
                print("  Student Object: MISSING")
    except UserProfile.DoesNotExist:
        print("  UserProfile: MISSING")
