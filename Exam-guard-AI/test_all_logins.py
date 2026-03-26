import os
import django
from django.test import Client

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from django.conf import settings
settings.ALLOWED_HOSTS = ['*']

from django.contrib.auth.models import User
from proctoring.models import UserProfile, Student, Teacher, Admin

client = Client()

for user in User.objects.all():
    print(f"Testing login for {user.username}...")
    # Since we can't know the password, we set it to 'test'
    user.set_password('test')
    user.save()
    
    response = client.post('/role-login/', {
        'email': user.username,
        'password': 'test'
    }, follow=True)
    
    print(f"  Status: {response.status_code}")
    if response.status_code == 200:
        if b'"success": true' in response.content:
            print("  Login: SUCCESS")
            # Check if redirect URL works
            try:
                data = response.json()
                redirect_url = data.get('redirect_url')
                print(f"  Redirect URL: {redirect_url}")
                res_redir = client.get(redirect_url)
                print(f"  Dashboard Status: {res_redir.status_code}")
                if res_redir.status_code != 200:
                    print(f"  Dashboard Error: {res_redir.content[:200]}")
            except Exception as e:
                print(f"  Error parsing JSON: {e}")
        else:
            print(f"  Login: FAILED ({response.content})")
    else:
        print(f"  Login: ERROR ({response.content[:200]})")
