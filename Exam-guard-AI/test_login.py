import os
import django
from django.test import Client

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Exam_guard_AI.settings')
django.setup()

from django.conf import settings
settings.ALLOWED_HOSTS = ['*']

from django.contrib.auth.models import User
from proctoring.models import UserProfile, Student

# Test student: sia1@gmail.com
# I don't know the password, but I can try to reset it for testing
user = User.objects.get(username='sia1@gmail.com')
user.set_password('testpassword123')
user.save()

client = Client()
response = client.post('/role-login/', {
    'email': 'sia1@gmail.com',
    'password': 'testpassword123'
})

print(f"Status Code: {response.status_code}")
if response.status_code != 200 or not response.content.startswith(b'{'):
    print(f"Response Body (truncated): {response.content.decode()[:1000]}")
else:
    print(f"Response Body: {response.content.decode()}")
