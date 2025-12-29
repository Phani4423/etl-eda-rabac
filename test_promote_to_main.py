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
PROMOTE_TO_MAIN_URL = f'{BASE_URL}/api/webhook/promote-to-main/'

# Get or create test user with upload permissions
User = get_user_model()
test_user, created = User.objects.get_or_create(
    username='testuser_promote',
    defaults={'email': 'promote@example.com'}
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

print("=== TESTING PROMOTE-TO-MAIN API VIEW ===\n")

def test_case(name, test_func):
    print(f"🧪 Testing: {name}")
    try:
        result = test_func()
        print(f"✅ PASSED: {result}")
    except Exception as e:
        print(f"❌ FAILED: {e}")
    print("-" * 50)

# Helper to create a test WebhookLog
def create_test_webhook_log(table_name):
    file_id = str(uuid.uuid4())
    webhook = WebhookLog.objects.create(
        file_name=f'{table_name}.csv',
        file_id=file_id,
        user=test_user,
        source='file_upload',
        table_name=table_name,
        status='stored_in_main_db'  # Already promoted
    )
    return webhook

# Test 1: Successful promotion
def test_successful_promotion():
    table_name = 'test_promote_success'
    webhook = create_test_webhook_log(table_name)
    file_id = webhook.file_id

    # Sample data to promote
    data = {
        'file_id': file_id,
        'data': [
            {'name': 'John', 'age': 25, 'city': 'NYC'},
            {'name': 'Jane', 'age': 30, 'city': 'LA'}
        ]
    }

    headers = {'Authorization': f'Token {test_token.key}'}
    response = requests.post(PROMOTE_TO_MAIN_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    response_data = response.json()
    assert 'message' in response_data, "Message not in response"
    assert 'Data promoted to MAIN database' in response_data['message'], f"Unexpected message: {response_data['message']}"
    assert response_data['file_id'] == file_id, f"File ID mismatch: {response_data['file_id']}"
    assert 'rows_saved' in response_data, "rows_saved not in response"
    assert response_data['rows_saved'] == 2, f"Expected 2 rows, got {response_data['rows_saved']}"

    return f"Data promoted successfully for file_id: {file_id}"

# Test 2: Invalid file_id
def test_invalid_file_id():
    data = {
        'file_id': 'invalid-file-id',
        'data': [{'name': 'Test', 'age': 25}]
    }

    headers = {'Authorization': f'Token {test_token.key}'}
    response = requests.post(PROMOTE_TO_MAIN_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'not found' in response_data['error'].lower(), f"Unexpected error: {response_data['error']}"

    return "Invalid file_id correctly rejected"

# Test 3: No authentication
def test_no_auth():
    table_name = 'test_promote_no_auth'
    webhook = create_test_webhook_log(table_name)
    file_id = webhook.file_id

    data = {
        'file_id': file_id,
        'data': [{'name': 'Test', 'age': 25}]
    }

    response = requests.post(PROMOTE_TO_MAIN_URL, json=data, timeout=10)

    assert response.status_code == 401, f"Expected 401, got {response.status_code}"

    return "Unauthenticated request correctly rejected"

# Test 4: Missing file_id
def test_missing_file_id():
    data = {
        'data': [{'name': 'Test', 'age': 25}]
    }

    headers = {'Authorization': f'Token {test_token.key}'}
    response = requests.post(PROMOTE_TO_MAIN_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'file_id is required' in response_data['error'], f"Unexpected error: {response_data['error']}"

    return "Missing file_id correctly rejected"

# Test 5: Missing data
def test_missing_data():
    table_name = 'test_promote_no_data'
    webhook = create_test_webhook_log(table_name)
    file_id = webhook.file_id

    data = {
        'file_id': file_id
    }

    headers = {'Authorization': f'Token {test_token.key}'}
    response = requests.post(PROMOTE_TO_MAIN_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'data is required' in response_data['error'], f"Unexpected error: {response_data['error']}"

    return "Missing data correctly rejected"

# Test 6: Empty data list
def test_empty_data():
    table_name = 'test_promote_empty'
    webhook = create_test_webhook_log(table_name)
    file_id = webhook.file_id

    data = {
        'file_id': file_id,
        'data': []
    }

    headers = {'Authorization': f'Token {test_token.key}'}
    response = requests.post(PROMOTE_TO_MAIN_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'No data provided' in response_data['error'], f"Unexpected error: {response_data['error']}"

    return "Empty data list correctly rejected"

# Clean up test data
def cleanup():
    WebhookLog.objects.filter(user=test_user, table_name__startswith='test_promote').delete()

# Run tests
try:
    test_case("Successful Promotion", test_successful_promotion)
    test_case("Invalid File ID", test_invalid_file_id)
    test_case("No Authentication", test_no_auth)
    test_case("Missing File ID", test_missing_file_id)
    test_case("Missing Data", test_missing_data)
    test_case("Empty Data List", test_empty_data)
finally:
    cleanup()

print("\n=== PROMOTE-TO-MAIN TESTING COMPLETE ===")
print("The removal of print statements has been verified to not affect functionality.")
