import requests
import os
import uuid

# Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')

import django
django.setup()

from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model
from app.models import WebhookLog, Policy

# Test configuration
BASE_URL = 'http://127.0.0.1:8000'
STORE_METADATA_URL = f'{BASE_URL}/api/store-metadata/'

# Get or create test user with upload permissions
User = get_user_model()
test_user, created = User.objects.get_or_create(
    username='testuser_store',
    defaults={'email': 'store@example.com'}
)
if created:
    test_user.set_password('testpass123')
    test_user.save()

test_token, _ = Token.objects.get_or_create(user=test_user)

# Create or update policy for test user with upload permissions
policy, created = Policy.objects.get_or_create(
    user=test_user,
    defaults={
        'can_upload': True,
        'can_read': True,
        'can_delete': False,
        'can_read_all_files': False,
        'can_add_user': False,
        'can_delete_user': False,
        'can_set_permissions': False,
    }
)
if not created:
    policy.can_upload = True
    policy.can_read = True
    policy.save()

print("=== TESTING STORE-METADATA API VIEW ===\n")

def test_case(name, test_func):
    print(f"🧪 Testing: {name}")
    try:
        result = test_func()
        print(f"✅ PASSED: {result}")
    except Exception as e:
        print(f"❌ FAILED: {e}")
    print("-" * 50)

# Helper to create a test WebhookLog in temp_completed status
def create_test_webhook_log():
    file_id = str(uuid.uuid4())
    webhook = WebhookLog.objects.create(
        file_name='test_file.csv',
        file_id=file_id,
        user=test_user,
        source='file_upload',
        table_name='test_store_metadata',
        status='temp_completed'
    )

    # Create test table in TEMP DB for the test
    import pandas as pd
    from sqlalchemy import create_engine

    DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
    engine = create_engine(DB_URL, echo=False, future=True)

    # Create test data
    test_data = {
        'name': ['John', 'Jane'],
        'age': [25, 30],
        'city': ['NYC', 'LA']
    }
    df = pd.DataFrame(test_data)

    # Create table in TEMP DB
    df.to_sql('test_store_metadata', engine, if_exists='replace', index=False)

    return webhook

# Test 1: Successful store metadata
def test_successful_store_metadata():
    # Create a test webhook log
    webhook = create_test_webhook_log()
    file_id = webhook.file_id

    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': file_id}

    response = requests.post(STORE_METADATA_URL, headers=headers, json=data, timeout=10)

    if response.status_code != 202:
        print(f"Response status: {response.status_code}")
        print(f"Response text: {response.text}")
    assert response.status_code == 202, f"Expected 202, got {response.status_code}"
    response_data = response.json()
    assert 'message' in response_data, "Message not in response"
    assert 'Metadata stored successfully, triggering data fetch from TEMP DB' in response_data['message'], f"Unexpected message: {response_data['message']}"
    assert response_data['file_id'] == file_id, f"File ID mismatch: {response_data['file_id']}"
    assert response_data['status'] == 'METADATA_STORED', f"Unexpected status: {response_data['status']}"
    assert 'task_id' not in response_data, "task_id should not be in response"

    # Check that webhook status was updated
    webhook.refresh_from_db()
    assert webhook.status == 'metadata_stored', f"Webhook status not updated: {webhook.status}"

    return f"Metadata stored successfully for file_id: {file_id}"

# Test 2: Invalid file_id
def test_invalid_file_id():
    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': 'invalid-file-id'}

    response = requests.post(STORE_METADATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'not found' in response_data['error'].lower(), f"Unexpected error: {response_data['error']}"

    return "Invalid file_id correctly rejected"

# Test 3: File not in temp_completed status
def test_wrong_status():
    # Create webhook with wrong status
    webhook = create_test_webhook_log()
    webhook.status = 'pending'
    webhook.save()
    file_id = webhook.file_id

    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': file_id}

    response = requests.post(STORE_METADATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"

    return "File not in temp_completed status correctly rejected"

# Test 4: No authentication
def test_no_auth():
    webhook = create_test_webhook_log()
    file_id = webhook.file_id

    data = {'file_id': file_id}
    response = requests.post(STORE_METADATA_URL, json=data, timeout=10)

    assert response.status_code == 401, f"Expected 401, got {response.status_code}"

    return "Unauthenticated request correctly rejected"

# Test 5: Missing file_id
def test_missing_file_id():
    headers = {'Authorization': f'Token {test_token.key}'}
    data = {}

    response = requests.post(STORE_METADATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'file_id is required' in response_data['error'], f"Unexpected error: {response_data['error']}"

    return "Missing file_id correctly rejected"

# Clean up test data
def cleanup():
    WebhookLog.objects.filter(user=test_user, table_name='test_store_metadata').delete()

# Run tests
try:
    test_case("Successful Store Metadata", test_successful_store_metadata)
    test_case("Invalid File ID", test_invalid_file_id)
    test_case("Wrong Status", test_wrong_status)
    test_case("No Authentication", test_no_auth)
    test_case("Missing File ID", test_missing_file_id)
finally:
    cleanup()

print("\n=== STORE-METADATA TESTING COMPLETE ===")
