import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from django.contrib.auth.models import User
from proctoring.models import UserProfile, Student, Teacher, Admin

print("--- Users ---")
for user in User.objects.all():
    print(f"ID: {user.id}, Username: {user.username}, Email: {user.email}")
    try:
        profile = UserProfile.objects.get(user=user)
        print(f"  Profile Role: {profile.role}")
    except UserProfile.DoesNotExist:
        print("  No UserProfile")

print("\n--- Students ---")
for student in Student.objects.all():
    print(f"Student: {student.name}, Email: {student.email}, User: {student.user.username if student.user else 'None'}")
