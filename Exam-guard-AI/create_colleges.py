#!/usr/bin/env python
import os
import sys
import django

# Add the project directory to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Set Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')

import django
django.setup()

from proctoring.models import College

def create_sample_colleges():
    """Create sample colleges for testing"""
    
    colleges_data = [
        {
            'name': 'Indian Institute of Technology Bombay',
            'domain': 'iitb.ac.in'
        },
        {
            'name': 'Indian Institute of Technology Delhi',
            'domain': 'iitd.ac.in'
        },
        {
            'name': 'Indian Institute of Technology Madras',
            'domain': 'iitm.ac.in'
        },
        {
            'name': 'National Institute of Technology Karnataka',
            'domain': 'nitk.edu.in'
        },
        {
            'name': 'Anna University',
            'domain': 'annauniv.edu'
        },
        {
            'name': 'University of Delhi',
            'domain': 'du.ac.in'
        },
        {
            'name': 'Bangalore University',
            'domain': 'bengaluruuniversity.ac.in'
        },
        {
            'name': 'Mumbai University',
            'domain': 'mu.ac.in'
        }
    ]
    
    print("=== Creating Sample Colleges ===")
    
    for college_data in colleges_data:
        college, created = College.objects.get_or_create(
            domain=college_data['domain'],
            defaults={
                'name': college_data['name'],
                'is_active': True
            }
        )
        
        if created:
            print(f"Created: {college.name} ({college.domain})")
        else:
            print(f"Already exists: {college.name} ({college.domain})")
    
    print(f"\nTotal colleges in database: {College.objects.count()}")
    print("\n=== Sample Colleges Created ===")
    print("Students can now register with these college email domains:")
    for college in College.objects.filter(is_active=True):
        print(f"  - {college.name}: @{college.domain}")

if __name__ == '__main__':
    create_sample_colleges()
