import requests
import os

# Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')

import django
django.setup()

from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model

# Get or create a test user and token
User = get_user_model()
user, created = User.objects.get_or_create(
    username='testuser',
    defaults={'email': 'test@example.com'}
)
if created:
    user.set_password('testpass123')
    user.save()

token, _ = Token.objects.get_or_create(user=user)

print(f"Using token: {token.key}")

# Test file upload
url = 'http://127.0.0.1:8000/api/upload/'
headers = {
    'Authorization': f'Token {token.key}'
}

files = {
    'file': open('test_upload.csv', 'rb')
}
data = {
    'table_name': 'test_table'
}

print("Testing file upload...")
response = requests.post(url, headers=headers, files=files, data=data)

print(f"Status Code: {response.status_code}")
print(f"Response: {response.text}")

if response.status_code == 202:
    data = response.json()
    file_id = data.get('file_id')
    task_id = data.get('task_id')
    print(f"Upload successful! File ID: {file_id}, Task ID: {task_id}")
else:
    print("Upload failed!")
