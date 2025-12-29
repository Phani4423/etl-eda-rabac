import requests
import os
import pandas as pd
import numpy as np

# Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')

import django
django.setup()

from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model
from sqlalchemy import create_engine

# Get or create a test user and token
User = get_user_model()
user, created = User.objects.get_or_create(
    username='testuser',
    defaults={'email': 'test@example.com'}
)
if created:
    user.set_password('testpass123')
    user.save()

# Create or update policy for the test user to allow reading
from app.models import Policy
policy, policy_created = Policy.objects.get_or_create(
    user=user,
    defaults={
        'can_upload': True,
        'can_read': True,  # Enable read permission for database records
        'can_delete': False,
        'can_read_all_files': False,
        'can_add_user': False,
        'can_delete_user': False,
        'can_set_permissions': False,
    }
)
if not policy_created:
    policy.can_read = True  # Ensure read permission is enabled
    policy.save()

token, _ = Token.objects.get_or_create(user=user)

print(f"Using token: {token.key}")

# MySQL connection
DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
engine = create_engine(DB_URL, echo=False, future=True)

# Create a test table with NaN values
test_data = {
    'name': ['Alice', 'Bob', 'Charlie'],
    'age': [25, np.nan, 35],  # NaN value
    'salary': [50000, 60000, np.nan]  # NaN value
}
df = pd.DataFrame(test_data)
df.to_sql('test_nan_table', engine, if_exists='replace', index=False)

print("Created test table with NaN values")

# Test GET /database-records/?table_name=test_nan_table
url_get = 'http://127.0.0.1:8000/api/database-records/?table_name=test_nan_table'
headers = {
    'Authorization': f'Token {token.key}'
}

print("Testing GET /database-records/...")
response_get = requests.get(url_get, headers=headers)

print(f"GET Status Code: {response_get.status_code}")
if response_get.status_code == 200:
    data = response_get.json()
    print("GET Response records:")
    for record in data['records']:
        print(record)
    # Check if NaN values are converted to None
    for record in data['records']:
        if record['age'] is None or record['salary'] is None:
            print("✓ NaN values properly converted to None in GET")
            break
else:
    print(f"GET failed: {response_get.text}")

# Test POST /database-records/
url_post = 'http://127.0.0.1:8000/api/database-records/'
data_post = {
    'table_name': 'test_nan_table'
}

print("\nTesting POST /database-records/...")
response_post = requests.post(url_post, headers=headers, json=data_post)

print(f"POST Status Code: {response_post.status_code}")
if response_post.status_code == 200:
    data = response_post.json()
    print("POST Response records:")
    for record in data['records']:
        print(record)
    # Check if NaN values are converted to None
    for record in data['records']:
        if record['age'] is None or record['salary'] is None:
            print("✓ NaN values properly converted to None in POST")
            break
else:
    print(f"POST failed: {response_post.text}")

# Test error cases
print("\nTesting error cases...")

# Missing table_name in GET
url_get_error = 'http://127.0.0.1:8000/api/database-records/'
response_get_error = requests.get(url_get_error, headers=headers)
print(f"GET without table_name - Status: {response_get_error.status_code}")
if response_get_error.status_code == 400:
    print("✓ GET properly handles missing table_name")

# Missing table_name in POST
response_post_error = requests.post(url_post, headers=headers, json={})
print(f"POST without table_name - Status: {response_post_error.status_code}")
if response_post_error.status_code == 400:
    print("✓ POST properly handles missing table_name")

# Non-existent table
data_invalid = {'table_name': 'non_existent_table'}
response_invalid = requests.post(url_post, headers=headers, json=data_invalid)
print(f"POST with invalid table - Status: {response_invalid.status_code}")
if response_invalid.status_code == 500:
    print("✓ POST properly handles non-existent table")

print("\nTesting completed.")
