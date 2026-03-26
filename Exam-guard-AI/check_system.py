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

def check_system():
    """Check the current state of the system"""
    print("=== SYSTEM CHECK ===")
    
    # Check users
    users = User.objects.all()
    print(f"Total users: {users.count()}")
    for user in users:
        print(f"  - {user.username} (is_active: {user.is_active}, is_staff: {user.is_staff})")
    
    # Check teachers
    teachers = Teacher.objects.all()
    print(f"\nTotal teachers: {teachers.count()}")
    for teacher in teachers:
        print(f"  - {teacher.name} ({teacher.email})")
    
    # Check departments
    departments = Department.objects.all()
    print(f"\nTotal departments: {departments.count()}")
    for dept in departments:
        print(f"  - {dept.name}")
    
    # Create test teacher if needed
    if teachers.count() == 0:
        print("\n=== CREATING TEST TEACHER ===")
        
        # Create department
        dept, created = Department.objects.get_or_create(
            name='Computer Science',
            defaults={'description': 'Computer Science and Engineering'}
        )
        print(f"Department: {dept.name} (created: {created})")
        
        # Create user
        user, created = User.objects.get_or_create(
            username='teacher@example.com',
            defaults={
                'email': 'teacher@example.com',
                'first_name': 'John',
                'last_name': 'Doe',
            }
        )
        if created:
            user.set_password('teacher123')
            user.save()
            print("Created teacher user")
        else:
            print("Teacher user already exists")
        
        # Create user profile
        profile, created = UserProfile.objects.get_or_create(
            user=user,
            defaults={'role': 'teacher'}
        )
        print(f"User profile: {created}")
        
        # Create teacher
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
        
        print(f"\n=== TEST TEACHER CREATED ===")
        print(f"Login: teacher@example.com")
        print(f"Password: teacher123")
    
    print("\n=== END CHECK ===")

if __name__ == '__main__':
    check_system()
