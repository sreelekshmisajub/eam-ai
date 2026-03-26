#!/usr/bin/env python
import os
import sys
import django

# Add the project directory to Python path
sys.path.append('C:\\Users\\ADMIN\\Downloads\\new_pro\\Exam guard AI\\Exam-Proctoring-System\\Exam-guard-AI')

# Set Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')

import django
django.setup()

from django.contrib.auth.models import User
from proctoring.models import Teacher, UserProfile, Department

def create_test_teacher():
    """Create a test teacher user"""
    # Create or get a test department
    dept, created = Department.objects.get_or_create(
        name='Computer Science',
        defaults={'description': 'Computer Science and Engineering'}
    )
    print(f"Department: {dept.name} (created: {created})")
    
    # Create user if not exists
    if not User.objects.filter(username='teacher@example.com').exists():
        user = User.objects.create_user(
            username='teacher@example.com',
            email='teacher@example.com',
            password='teacher123',
            first_name='John',
            last_name='Doe'
        )
        print("Created teacher user")
    else:
        user = User.objects.get(username='teacher@example.com')
        print("Teacher user already exists")
    
    # Create user profile if not exists
    profile, created = UserProfile.objects.get_or_create(
        user=user,
        defaults={'role': 'teacher'}
    )
    print(f"User profile: {created}")
    
    # Create teacher if not exists
    teacher, created = Teacher.objects.get_or_create(
        user=user,
        defaults={
            'profile': profile,
            'employee_id': 'TEA001',
            'name': 'John Doe',
            'email': 'teacher@example.com',
            'department': dept,
            'subjects': 'Computer Science, Programming',
            'registration_id': 'TEA12345678'
        }
    )
    print(f"Teacher: {teacher.name} (created: {created})")
    
    print(f"Test teacher created successfully!")
    print(f"Login: teacher@example.com")
    print(f"Password: teacher123")

if __name__ == '__main__':
    create_test_teacher()
