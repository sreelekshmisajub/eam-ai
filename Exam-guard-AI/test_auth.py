import os
import django
from django.contrib.auth import authenticate

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from django.contrib.auth.models import User

# Test student
email = 'sia1@gmail.com'
password = 'testpassword123'

user = User.objects.filter(username=email).first()
if user:
    print(f"User found: {user.username}")
    user.set_password(password)
    user.save()
    print("Password reset.")
    
    auth_user = authenticate(username=email, password=password)
    print(f"Authentication result: {auth_user}")
else:
    print("User not found.")
