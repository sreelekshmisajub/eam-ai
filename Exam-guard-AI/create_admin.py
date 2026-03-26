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
from proctoring.models import Admin, UserProfile

def create_admin_user():
    """Create admin user if not exists"""
    
    # Check if admin user exists
    admin_user = User.objects.filter(username='admin@example.com').first()
    
    if admin_user:
        print("=== EXISTING ADMIN USER ===")
        print(f"Username: {admin_user.username}")
        print(f"Email: {admin_user.email}")
        print("Password: (already set - you can reset if needed)")
        
        # Reset password
        admin_user.set_password('admin123')
        admin_user.save()
        print("Password has been reset to: admin123")
        
    else:
        print("=== CREATING NEW ADMIN USER ===")
        
        # Create admin user
        admin_user = User.objects.create_superuser(
            username='admin@example.com',
            email='admin@example.com',
            password='admin123',
            first_name='Admin',
            last_name='User'
        )
        
        # Create user profile
        profile = UserProfile.objects.create(
            user=admin_user,
            role='admin'
        )
        
        # Create admin profile
        admin = Admin.objects.create(
            user=admin_user,
            profile=profile,
            employee_id='ADMIN001',
            name='Admin User',
            email='admin@example.com',
            phone='1234567890',
            department='Exam Cell'
        )
        
        print("Admin user created successfully!")
    
    print("\n=== ADMIN LOGIN CREDENTIALS ===")
    print("Username: admin@example.com")
    print("Password: admin123")
    print("Role: Administrator")
    print("\nYou can now login at: http://127.0.0.1:8000/login/")

if __name__ == '__main__':
    create_admin_user()
