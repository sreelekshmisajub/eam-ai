#!/usr/bin/env python
import os
import sys
import django
import os

# Add the project directory to Python path
sys.path.append('C:\\Users\\ADMIN\\Downloads\\new_pro\\Exam guard AI\\Exam-Proctoring-System\\Exam-guard-AI')

# Set Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')

import django
from django.core.management import execute_from_command_line
from django.contrib.auth.models import User
from proctoring.models import Department

def create_test_data():
    """Create test admin user and departments"""
    # Create admin user if not exists
    if not User.objects.filter(username='admin@example.com').exists():
        admin_user = User.objects.create_superuser(
            username='admin@example.com',
            email='admin@example.com',
            password='admin123',
            is_staff=True,
            is_superuser=True
        )
        print("Created admin user")
    
    # Create some test departments
    departments_data = [
        {'name': 'Computer Science', 'description': 'Computer Science and Engineering'},
        {'name': 'Mathematics', 'description': 'Mathematics Department'},
        {'name': 'Physics', 'description': 'Physics Department'},
        {'name': 'Chemistry', 'description': 'Chemistry Department'},
    ]
    
    for dept_data in departments_data:
        if not Department.objects.filter(name=dept_data['name']).exists():
            dept = Department.objects.create(**dept_data)
            print(f"Created department: {dept.name}")
    
    print(f"Created {Department.objects.count()} departments")

if __name__ == '__main__':
    create_test_data()
