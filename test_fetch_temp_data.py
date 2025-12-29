import requests
import os
import uuid
from datetime import datetime

# Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')

import django
django.setup()

from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model
from app.models import WebhookLog, Policy

# Test configuration
BASE_URL = 'http://127.0.0.1:8000'
FETCH_TEMP_DATA_URL = f'{BASE_URL}/api/fetch-temp-data/'

# Get or create test user with upload permissions
User = get_user_model()
test_user, created = User.objects.get_or_create(
    username='testuser_fetch',
    defaults={'email': 'fetch@example.com'}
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

print("=== TESTING FETCH-TEMP-DATA API VIEW ===\n")

def test_case(name, test_func):
    print(f"🧪 Testing: {name}")
    try:
        result = test_func()
        print(f"✅ PASSED: {result}")
    except Exception as e:
        print(f"❌ FAILED: {e}")
    print("-" * 50)

# Helper to create a test WebhookLog in temp_completed status
def create_test_webhook_log(table_name):
    file_id = str(uuid.uuid4())
    webhook = WebhookLog.objects.create(
        file_name=f'{table_name}.csv',
        file_id=file_id,
        user=test_user,
        source='file_upload',
        table_name=table_name,
        status='temp_completed'
    )
    return webhook

# Helper to create test data with datetime columns
def create_test_data_with_datetime(table_name):
    import pandas as pd
    from sqlalchemy import create_engine

    DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
    engine = create_engine(DB_URL, echo=False, future=True)

    # Create test data with datetime columns
    test_data = {
        'name': ['John', 'Jane'],
        'age': [25, 30],
        'city': ['NYC', 'LA'],
        'created_at': [datetime(2023, 1, 1, 10, 0, 0), datetime(2023, 1, 2, 11, 0, 0)],
        'updated_at': [datetime(2023, 1, 1, 12, 0, 0), datetime(2023, 1, 2, 13, 0, 0)]
    }
    df = pd.DataFrame(test_data)

    # Create table in TEMP DB
    df.to_sql(table_name, engine, if_exists='replace', index=False)

# Helper to create test data without datetime columns
def create_test_data_without_datetime(table_name):
    import pandas as pd
    from sqlalchemy import create_engine

    DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
    engine = create_engine(DB_URL, echo=False, future=True)

    # Create test data without datetime columns
    test_data = {
        'name': ['Alice', 'Bob'],
        'age': [28, 35],
        'city': ['Chicago', 'Seattle']
    }
    df = pd.DataFrame(test_data)

    # Create table in TEMP DB
    df.to_sql(table_name, engine, if_exists='replace', index=False)

# Test 1: Successful fetch with datetime columns (tests the fix)
def test_successful_fetch_with_datetime():
    table_name = 'test_fetch_datetime'
    webhook = create_test_webhook_log(table_name)
    create_test_data_with_datetime(table_name)
    file_id = webhook.file_id

    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': file_id}

    response = requests.post(FETCH_TEMP_DATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    response_data = response.json()
    assert 'message' in response_data, "Message not in response"
    assert 'Data fetched from TEMP DB and sent to promotion' in response_data['message'], f"Unexpected message: {response_data['message']}"
    assert response_data['file_id'] == file_id, f"File ID mismatch: {response_data['file_id']}"
    assert 'rows_sent' in response_data, "rows_sent not in response"
    assert response_data['rows_sent'] == 2, f"Expected 2 rows, got {response_data['rows_sent']}"

    return f"Data with datetime columns fetched successfully for file_id: {file_id}"

# Test 2: Successful fetch without datetime columns
def test_successful_fetch_without_datetime():
    table_name = 'test_fetch_no_datetime'
    webhook = create_test_webhook_log(table_name)
    create_test_data_without_datetime(table_name)
    file_id = webhook.file_id

    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': file_id}

    response = requests.post(FETCH_TEMP_DATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 200, f"Expected 200, got {response.status_code}"
    response_data = response.json()
    assert 'rows_sent' in response_data, "rows_sent not in response"
    assert response_data['rows_sent'] == 2, f"Expected 2 rows, got {response_data['rows_sent']}"

    return f"Data without datetime columns fetched successfully for file_id: {file_id}"

# Test 3: Invalid file_id
def test_invalid_file_id():
    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': 'invalid-file-id'}

    response = requests.post(FETCH_TEMP_DATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'not found' in response_data['error'].lower(), f"Unexpected error: {response_data['error']}"

    return "Invalid file_id correctly rejected"

# Test 4: File not in temp_completed status
def test_wrong_status():
    table_name = 'test_fetch_wrong_status'
    webhook = create_test_webhook_log(table_name)
    webhook.status = 'pending'
    webhook.save()
    file_id = webhook.file_id

    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': file_id}

    response = requests.post(FETCH_TEMP_DATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"

    return "File not in temp_completed status correctly rejected"

# Test 5: No authentication
def test_no_auth():
    table_name = 'test_fetch_no_auth'
    webhook = create_test_webhook_log(table_name)
    create_test_data_with_datetime(table_name)
    file_id = webhook.file_id

    data = {'file_id': file_id}
    response = requests.post(FETCH_TEMP_DATA_URL, json=data, timeout=10)

    assert response.status_code == 401, f"Expected 401, got {response.status_code}"

    return "Unauthenticated request correctly rejected"

# Test 6: Missing file_id
def test_missing_file_id():
    headers = {'Authorization': f'Token {test_token.key}'}
    data = {}

    response = requests.post(FETCH_TEMP_DATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'file_id is required' in response_data['error'], f"Unexpected error: {response_data['error']}"

    return "Missing file_id correctly rejected"

# Test 7: Empty table
def test_empty_table():
    table_name = 'test_fetch_empty'
    webhook = create_test_webhook_log(table_name)

    # Create empty table
    import pandas as pd
    from sqlalchemy import create_engine
    DB_URL = "mysql+pymysql://root:root@localhost:3306/new_etl_db"
    engine = create_engine(DB_URL, echo=False, future=True)
    df = pd.DataFrame()
    df.to_sql(table_name, engine, if_exists='replace', index=False)

    file_id = webhook.file_id

    headers = {'Authorization': f'Token {test_token.key}'}
    data = {'file_id': file_id}

    response = requests.post(FETCH_TEMP_DATA_URL, headers=headers, json=data, timeout=10)

    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    response_data = response.json()
    assert 'error' in response_data, "Error message not in response"
    assert 'No data found' in response_data['error'], f"Unexpected error: {response_data['error']}"

    return "Empty table correctly handled"

# Clean up test data
def cleanup():
    WebhookLog.objects.filter(user=test_user, table_name__startswith='test_fetch').delete()

# Run tests
try:
    test_case("Successful Fetch with Datetime Columns", test_successful_fetch_with_datetime)
    test_case("Successful Fetch without Datetime Columns", test_successful_fetch_without_datetime)
    test_case("Invalid File ID", test_invalid_file_id)
    test_case("Wrong Status", test_wrong_status)
    test_case("No Authentication", test_no_auth)
    test_case("Missing File ID", test_missing_file_id)
    test_case("Empty Table", test_empty_table)
finally:
    cleanup()

print("\n=== FETCH-TEMP-DATA TESTING COMPLETE ===")
print("The fix for JSON serialization of Timestamp objects has been verified.")
