import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from django.contrib.auth.models import User
from proctoring.models import UserProfile, Student, Teacher, Admin

print("--- Fixing Missing UserProfiles ---")
for user in User.objects.all():
    try:
        profile = UserProfile.objects.get(user=user)
    except UserProfile.DoesNotExist:
        print(f"User {user.username} is missing UserProfile. Attempting to detect role...")
        
        # Try to detect role based on linked objects
        role = None
        if Student.objects.filter(user=user).exists():
            role = 'student'
        elif Teacher.objects.filter(user=user).exists():
            role = 'teacher'
        elif Admin.objects.filter(user=user).exists():
            role = 'admin'
        
        if role:
            UserProfile.objects.create(user=user, role=role)
            print(f"  Created {role} profile for {user.username}")
        else:
            print(f"  Could not detect role for {user.username}. Skipping.")

print("\n--- Fixing Missing Linked Objects ---")
for profile in UserProfile.objects.all():
    user = profile.user
    if profile.role == 'student' and not Student.objects.filter(user=user).exists():
        print(f"Creating missing Student object for {user.username}")
        Student.objects.create(user=user, profile=profile, name=user.username, email=user.email)
    elif profile.role == 'teacher' and not Teacher.objects.filter(user=user).exists():
        print(f"Creating missing Teacher object for {user.username}")
        Teacher.objects.create(user=user, profile=profile, employee_id=f"T-{user.id}", name=user.username, email=user.email)
    elif profile.role == 'admin' and not Admin.objects.filter(user=user).exists():
        print(f"Creating missing Admin object for {user.username}")
        Admin.objects.create(user=user, profile=profile, employee_id=f"A-{user.id}", name=user.username, email=user.email)
