import json
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase, APIClient
from rest_framework import status
from unittest.mock import patch, MagicMock
from .models import UploadedFile, FileDetails, WebhookLog, Policy
import pandas as pd
import io

User = get_user_model()


class ViewsTestCase(APITestCase):
    def setUp(self):
        self.client = APIClient()
        # Create test user
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123',
            role='user'
        )
        # Create manager user
        self.manager = User.objects.create_user(
            username='manager',
            email='manager@example.com',
            password='manager123',
            role='manager'
        )
        # Create policies
        Policy.objects.get_or_create(user=self.user, defaults={'can_upload': True, 'can_read': True})
        Policy.objects.get_or_create(user=self.manager, defaults={'can_upload': True, 'can_read': True, 'can_add_user': True, 'can_set_permissions': True})

    def test_get_allowed_features(self):
        from .views import get_allowed_features
        features = get_allowed_features(self.user)
        self.assertIn('upload_file', features)
        self.assertIn('uploaded_files', features)
        self.assertNotIn('user_management', features)

    def test_me_api_view(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(reverse('me'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('username', response.data)
        self.assertIn('features', response.data)

    def test_user_features_api_view(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(reverse('my-features'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('allowed_features', response.data)

    def test_login_api_view_success(self):
        data = {'email': 'test@example.com', 'password': 'testpass123'}
        response = self.client.post(reverse('login'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('token', response.data)

    def test_login_api_view_invalid_credentials(self):
        data = {'email': 'test@example.com', 'password': 'wrongpass'}
        response = self.client.post(reverse('login'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_uploaded_files_list_api_view(self):
        self.client.force_authenticate(user=self.user)
        # Create test uploaded file
        UploadedFile.objects.create(
            filename='test.csv',
            table_name='test_table',
            user=self.user,
            rows_added=10
        )
        response = self.client.get(reverse('uploaded-files'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreater(len(response.data), 0)

    def test_uploaded_files_list_api_view_no_permission(self):
        # Create user without read permission
        no_read_user = User.objects.create_user(
            username='noread',
            email='noread@example.com',
            password='pass123'
        )
        Policy.objects.create(user=no_read_user, can_read=False)
        self.client.force_authenticate(user=no_read_user)
        response = self.client.get(reverse('uploaded-files'))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    @patch('app.views.requests.post')
    def test_file_upload_api_view(self, mock_post):
        self.client.force_authenticate(user=self.user)
        # Mock the HTTP requests
        mock_post.return_value.status_code = 201
        mock_post.return_value.json.return_value = {'task_id': 'test-task-id'}

        # Create a simple CSV file
        csv_content = "name,age\nJohn,25\nJane,30"
        file = io.BytesIO(csv_content.encode())
        file.name = 'test.csv'

        data = {'file': file, 'table_name': 'test_table'}
        response = self.client.post(reverse('file-upload'), data, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn('task_id', response.data)

    def test_file_upload_api_view_invalid_file_type(self):
        self.client.force_authenticate(user=self.user)
        file = io.BytesIO(b'invalid content')
        file.name = 'test.txt'
        data = {'file': file}
        response = self.client.post(reverse('file-upload'), data, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_database_records_api_view_get(self):
        self.client.force_authenticate(user=self.user)
        # Mock the database query
        with patch('app.views.pd.read_sql') as mock_read_sql:
            mock_df = pd.DataFrame({'id': [1, 2], 'name': ['John', 'Jane']})
            mock_read_sql.return_value = mock_df

            response = self.client.get(reverse('database-records') + '?table_name=test_table')
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIn('records', response.data)

    def test_database_records_api_view_post(self):
        self.client.force_authenticate(user=self.user)
        with patch('app.views.pd.read_sql') as mock_read_sql:
            mock_df = pd.DataFrame({'id': [1, 2], 'name': ['John', 'Jane']})
            mock_read_sql.return_value = mock_df

            data = {'table_name': 'test_table'}
            response = self.client.post(reverse('database-records'), data, format='json')
            self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_database_records_api_view_no_permission(self):
        no_read_user = User.objects.create_user(
            username='noread2',
            email='noread2@example.com',
            password='pass123'
        )
        Policy.objects.create(user=no_read_user, can_read=False)
        self.client.force_authenticate(user=no_read_user)
        response = self.client.get(reverse('database-records') + '?table_name=test_table')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_management_api_view_get_manager(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.get(reverse('user-management'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data, list)

    def test_user_management_api_view_get_no_permission(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(reverse('user-management'))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_management_api_view_post_manager(self):
        self.client.force_authenticate(user=self.manager)
        data = {
            'username': 'newuser',
            'email': 'new@example.com',
            'password': 'newpass123',
            'role': 'user'
        }
        response = self.client.post(reverse('user-management'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('User created successfully', response.data['message'])

    def test_user_management_api_view_delete_manager(self):
        self.client.force_authenticate(user=self.manager)
        delete_user = User.objects.create_user(
            username='deleteuser',
            email='delete@example.com',
            password='pass123'
        )
        response = self.client.delete(reverse('user-management') + f'?id={delete_user.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @patch('app.tasks.process_upload_task.delay')
    def test_url_file_upload_api_view(self, mock_task):
        self.client.force_authenticate(user=self.user)
        mock_task.return_value.id = 'test-task-id'
        data = {'url': 'http://example.com/test.csv', 'table_name': 'test_table'}
        response = self.client.post(reverse('upload-url'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertIn('task_id', response.data)

    def test_api_endpoints_api_view(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(reverse('api-endpoints'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('endpoints', response.data)
        self.assertGreater(response.data['total_endpoints'], 0)

    @patch('app.tasks.process_temp_db_task.delay')
    def test_start_processing_webhook_api_view(self, mock_task):
        self.client.force_authenticate(user=self.user)
        mock_task.return_value.id = 'test-task-id'
        # Create webhook log
        webhook = WebhookLog.objects.create(
            file_id='test-file-id',
            user=self.user,
            status='pending',
            table_name='test_table'
        )
        data = {'file_id': 'test-file-id'}
        response = self.client.post(reverse('start-processing'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

    @patch('app.views.requests.post')
    def test_store_metadata_api_view(self, mock_post):
        self.client.force_authenticate(user=self.user)
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {'status': 'success'}
        # Create webhook log
        webhook = WebhookLog.objects.create(
            file_id='test-file-id',
            user=self.user,
            status='temp_completed',
            table_name='test_table'
        )
        data = {'file_id': 'test-file-id'}
        response = self.client.post(reverse('store-metadata'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

    def test_store_file_details_api_view(self):
        self.client.force_authenticate(user=self.user)
        data = {
            'file_id': 'test-file-id',
            'filename': 'test.csv',
            'file_size': 1024,
            'file_type': 'csv',
            'temp_path': '/tmp/test.csv'
        }
        response = self.client.post(reverse('store-file-details'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    @patch('app.tasks.process_temp_db_task.delay')
    def test_trigger_processing_webhook_api_view(self, mock_task):
        self.client.force_authenticate(user=self.user)
        mock_task.return_value.id = 'test-task-id'
        # Create file details
        file_details = FileDetails.objects.create(
            file_id='test-file-id',
            filename='test.csv',
            user=self.user,
            status='stored'
        )
        data = {'file_id': 'test-file-id'}
        response = self.client.post(reverse('trigger-processing'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

    @patch('app.views.requests.post')
    @patch('app.views.pd.read_sql')
    def test_fetch_temp_data_api_view(self, mock_read_sql, mock_post):
        self.client.force_authenticate(user=self.user)
        mock_post.return_value.status_code = 200
        mock_df = pd.DataFrame({'id': [1, 2], 'name': ['John', 'Jane']})
        mock_read_sql.return_value = mock_df
        # Create webhook log
        webhook = WebhookLog.objects.create(
            file_id='test-file-id',
            user=self.user,
            status='temp_completed',
            table_name='test_table'
        )
        data = {'file_id': 'test-file-id'}
        response = self.client.post(reverse('fetch-temp-data'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @patch('app.views.etl_main_engine')
    def test_promote_to_main_webhook_api_view(self, mock_engine):
        self.client.force_authenticate(user=self.user)
        mock_conn = MagicMock()
        mock_engine.begin.return_value.__enter__.return_value = mock_conn
        # Create webhook log
        webhook = WebhookLog.objects.create(
            file_id='test-file-id',
            user=self.user,
            status='pending',
            table_name='test_table'
        )
        data = {
            'file_id': 'test-file-id',
            'data': [{'id': 1, 'name': 'John'}, {'id': 2, 'name': 'Jane'}]
        }
        response = self.client.post(reverse('promote-to-main'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_user_permissions_api_view_get(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(reverse('user-permissions'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('permissions', response.data)

    def test_user_permissions_api_view_post_manager(self):
        self.client.force_authenticate(user=self.manager)
        data = {
            'user_id': self.user.id,
            'allowed_operations': ['upload', 'read']
        }
        response = self.client.post(reverse('user-permissions'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_user_permissions_api_view_post_no_permission(self):
        self.client.force_authenticate(user=self.user)
        data = {
            'user_id': self.manager.id,
            'allowed_operations': ['upload', 'read']
        }
        response = self.client.post(reverse('user-permissions'), data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_task_status_api_view(self):
        with patch('app.views.AsyncResult') as mock_async:
            mock_result = MagicMock()
            mock_result.status = 'SUCCESS'
            mock_result.get.return_value = {'status': 'completed'}
            mock_async.return_value = mock_result

            response = self.client.get(reverse('task-status', kwargs={'task_id': 'test-task-id'}))
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIn('status', response.data)
