import os
import io
import uuid
from datetime import datetime

# Third-Party Imports
import requests
import pandas as pd
from celery import shared_task
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from django.db import IntegrityError

from app.models import UploadedFile
from .abac import validate_permissions
from data.celery import app

API_NINJAS_RANDOM_USER_API_URL = "https://api.api-ninjas.com/v2/randomuser"
API_NINJAS_KEY = "wauPMBxuKFuh+IbSVCcyVg==IFt4kF99StYj9wp8"
MYSQL_USER = os.environ.get("MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "root")
MYSQL_HOST = os.environ.get("MYSQL_HOST", "localhost")
MYSQL_PORT = os.environ.get("MYSQL_PORT", "3306")
MYSQL_DB = "new_etl_db"


# Helper Functions
def get_engine():
    url = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
    return create_engine(url)


# Celery Tasks


@shared_task(bind=True)
def process_temp_db_task(self, file_id):
    """
    Celery Task #1 - TEMP DB Processing
    Read the uploaded file using file_id, validate schema and clean data,
    insert parsed data into TEMP database tables only.
    Update UploadedFile.status = TEMP_COMPLETED.
    After success, automatically trigger Webhook #2.
    """
    from app.models import User, UploadedFile, WebhookLog
    from django.utils import timezone

    try:
        # Get webhook log by file_id
        webhook = WebhookLog.objects.get(file_id=file_id)
        user = webhook.user

        if not validate_permissions(user, "upload"):
            webhook.status = 'permission_denied'
            webhook.save()
            return {"status": "error", "message": "Permission denied by ABAC"}

        # Check if status is PENDING
        uploaded_file = UploadedFile.objects.filter(
            user=user,
            filename=webhook.file_name,
            status='PENDING'
        ).first()

        if not uploaded_file:
            webhook.status = 'failed'
            webhook.save()
            return {"status": "error", "message": "No PENDING file found"}

        # Read file from temp location
        if not webhook.file_path or not os.path.exists(webhook.file_path):
            webhook.status = 'failed'
            webhook.save()
            return {"status": "error", "message": "File not found"}

        with open(webhook.file_path, 'rb') as f:
            file_bytes = f.read()

        # Parse file
        parsers = [
            lambda c: pd.read_csv(io.BytesIO(c)),
            lambda c: pd.read_json(io.BytesIO(c)),
            lambda c: pd.read_xml(io.BytesIO(c)),
            lambda c: pd.read_excel(io.BytesIO(c)),
        ]

        df = None
        last_error = None

        for parser in parsers:
            try:
                df = parser(file_bytes)
                df["uploaded_at"] = datetime.utcnow()
                break
            except Exception as e:
                last_error = e

        if df is None:
            webhook.status = 'failed_parsing'
            webhook.validation_errors = {"error": f"Unsupported or unreadable file format. Last error: {last_error}"}
            webhook.save()
            return {
                "status": "error",
                "message": f"Unsupported or unreadable file format. Last error: {last_error}",
            }

        if df.empty:
            webhook.status = 'failed'
            webhook.validation_errors = {"error": "File contains no data"}
            webhook.save()
            return {"status": "error", "message": "File contains no data"}

        # Validate schema (basic validation - can be extended)
        # For now, just check if required columns exist (customize as needed)
        # Add your schema validation logic here

        # Insert into TEMP DB (new_etl_db)
        engine = get_engine()  # This should point to TEMP DB
        table_name = webhook.table_name

        df.to_sql(table_name, con=engine, if_exists="replace", index=False)

        # Update UploadedFile
        uploaded_file.rows_added = len(df)
        uploaded_file.status = 'TEMP_COMPLETED'
        uploaded_file.completed_at = timezone.now()
        uploaded_file.save()

        # Update webhook
        webhook.status = 'temp_completed'
        webhook.row_count = len(df)
        webhook.database = 'new_etl_db'
        webhook.metadata = {
            'columns': list(df.columns),
            'dtypes': df.dtypes.astype(str).to_dict(),
            'created_at': datetime.utcnow().isoformat()
        }
        webhook.save()

        # Clean up temp file
        if os.path.exists(webhook.file_path):
            os.remove(webhook.file_path)

        # Automatically trigger Webhook #2 via HTTP request to make it visible in ngrok
        import requests
        from django.conf import settings
        from rest_framework.authtoken.models import Token

        # Get user's token for authentication
        try:
            token = Token.objects.get(user=user)
        except Token.DoesNotExist:
            # If no token, create one
            token = Token.objects.create(user=user)

        headers = {
            'Authorization': f'Token {token.key}',
            'Content-Type': 'application/json'
        }

        # Make HTTP request to promote-to-main endpoint
        # Assuming ngrok is tunneling localhost:8000
        base_url = getattr(settings, 'BASE_URL', 'https://unsectarian-moralless-merissa.ngrok-free.dev')
        promote_url = f'{base_url}/api/webhook/promote-to-main/'

        print(f"🔗 TASK TRIGGERING PROMOTE-TO-MAIN WEBHOOK: {promote_url}")
        print(f"📤 REQUEST DATA: {{'file_id': '{file_id}'}}")
        print(f"🔑 HEADERS: Authorization: Token {token.key[:10]}...")

        try:
            response = requests.post(promote_url, json={'file_id': file_id}, headers=headers, timeout=10)
            print(f"📥 PROMOTE-TO-MAIN RESPONSE STATUS: {response.status_code}")
            print(f"📥 PROMOTE-TO-MAIN RESPONSE BODY: {response.text}")

            if response.status_code == 202:
                promote_data = response.json()
                promote_task_id = promote_data.get('task_id')
                print(f"✅ PROMOTE-TO-MAIN WEBHOOK TRIGGERED SUCCESSFULLY - Task ID: {promote_task_id}")
            else:
                print(f"❌ Failed to trigger promote-to-main: {response.status_code} {response.text}")
                raise Exception(f"Failed to trigger promote-to-main: {response.text}")
        except requests.exceptions.RequestException as e:
            print(f"❌ Request failed: {e}")
            raise Exception(f"Failed to trigger promote-to-main: {e}")

        return {
            "status": "success",
            "rows": len(df),
            "table": table_name,
            "message": "Data stored in TEMP DB successfully, triggering MAIN DB promotion"
        }

    except Exception as e:
        try:
            webhook.status = 'failed'
            webhook.validation_errors = {"error": str(e)}
            webhook.save()
        except:
            pass
        return {"status": "error", "message": str(e)}





@shared_task(bind=True)
def process_webhook_task(self, webhook_id):
    """
    Process a webhook by fetching its data and executing the appropriate Celery task.
    Updates webhook status accordingly.
    """
    from app.models import WebhookLog, User

    try:
        # Fetch webhook data
        webhook = WebhookLog.objects.get(id=webhook_id)
        user = webhook.user

        # Update status to processing
        webhook.status = 'pending'  # Keep as pending during processing
        webhook.task_id = self.request.id  # Store current task ID
        webhook.save()

        result = None

        if webhook.source == 'file_upload':
            # Process file upload
            if not webhook.file_path:
                raise ValueError("File path not found in webhook")

            # Read file from temp location
            with open(webhook.file_path, 'rb') as f:
                file_bytes = f.read()

            # Execute file processing task asynchronously
            subtask = process_temp_db_task.apply_async(args=[webhook.file_id])
            result = {"status": "success", "message": "File upload task queued", "subtask_id": subtask.id}

        elif webhook.source == 'random_users':
            # Process random users fetch asynchronously
            subtask = fetch_random_users_task.apply_async(args=[webhook.count, user.id, webhook.id])
            result = {"status": "success", "message": "Random users fetch task queued", "subtask_id": subtask.id}

        else:
            raise ValueError(f"Unknown source: {webhook.source}")

        # Update webhook status based on result
        if result and result.get('status') == 'success':
            webhook.status = 'success'
        else:
            webhook.status = 'failed'

        webhook.save()

        # Clean up temp file if it exists
        if webhook.file_path and os.path.exists(webhook.file_path):
            os.remove(webhook.file_path)

        return result

    except Exception as e:
        # Update webhook status to failed
        try:
            webhook.status = 'failed'
            webhook.save()
        except:
            pass  # Webhook might not exist or already failed

        return {"status": "error", "message": str(e)}
# Scenario 2: Real-Time API Ingestion with ABAC


# Updated: expects user instance as argument


# Task: Log file upload to MySQL table if user has 'read' permission
from celery import shared_task
from datetime import datetime
from app.models import User


@shared_task(bind=True)
def log_file_upload_task(self, user_id, file_type, file_count, organization):
    """
    Log file upload details to MySQL table.
    This task ALWAYS logs uploads (no ABAC restriction).
    """

    if user_id is None:
        return {"status": "error", "message": "User not provided"}

    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return {"status": "error", "message": "User not found"}

    try:
        engine = get_engine()

        # ✅ Use transaction (AUTO-COMMIT)
        with engine.begin() as conn:
            insert_sql = (
                "INSERT INTO file_upload_log "
                "(user_name, file_type, file_count, organization, upload_datetime) "
                "VALUES (%s, %s, %s, %s, %s)"
            )
            conn.execute(
                insert_sql,
                (user.username, file_type, file_count, organization, datetime.now()),
            )

        return {
            "status": "success",
            "message": "File upload logged",
            "user": user.username,
            "rows": file_count,
        }

    except Exception as e:
        return {"status": "error", "message": str(e)}

@shared_task(bind=True)
def fetch_random_users_task(self, count, user_id, webhook_id=None):
    """
    Fetch random users from API and store in MySQL.
    """
    from app.models import User, WebhookLog
    import sqlalchemy

    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return {"status": "error", "message": "User not found"}

    if not validate_permissions(user, "upload"):
        return {"status": "error", "message": "Permission denied by ABAC"}

    # Update webhook status to processing
    if webhook_id:
        try:
            webhook = WebhookLog.objects.get(id=webhook_id)
            webhook.status = 'processing'
            webhook.save()
        except WebhookLog.DoesNotExist:
            pass

    try:
        headers = {"X-Api-Key": API_NINJAS_KEY}
        response = requests.get(
            API_NINJAS_RANDOM_USER_API_URL,
            headers=headers,
            params={"count": count},
            timeout=10,
        )
        response.raise_for_status()

        users = response.json()

        # ✅ CRITICAL FIX
        if not isinstance(users, list):
            # Update webhook status to failed
            if webhook_id:
                try:
                    webhook = WebhookLog.objects.get(id=webhook_id)
                    webhook.status = 'failed'
                    webhook.save()
                except WebhookLog.DoesNotExist:
                    pass
            return {"status": "error", "message": "API returned unexpected format"}

        df = pd.DataFrame(users)
        df["fetched_at"] = datetime.utcnow()

        engine = get_engine()
        table_name = "random_users"

        df.to_sql(table_name, con=engine, if_exists="append", index=False)

        # Update webhook status to success and create staging webhook
        if webhook_id:
            try:
                webhook = WebhookLog.objects.get(id=webhook_id)
                webhook.status = 'success'
                webhook.save()

                # Generate unique file_id for staging webhook
                max_retries = 10
                for _ in range(max_retries):
                    file_id = str(uuid.uuid4())
                    try:
                        staging_webhook = WebhookLog.objects.create(
                            file_name=webhook.file_name,
                            file_id=file_id,
                            user=webhook.user,
                            source='staging_completed',
                            status='pending',
                            stage='pre_validation',
                            table_name=table_name,
                            row_count=len(df),
                            database='new_etl_db',
                            parent_webhook=webhook,
                            metadata={
                                'columns': list(df.columns),
                                'dtypes': df.dtypes.astype(str).to_dict(),
                                'created_at': datetime.utcnow().isoformat()
                            }
                        )
                        break
                    except IntegrityError:
                        continue
                else:
                    # If all retries failed, raise an error
                    raise Exception("Failed to generate unique file_id after multiple retries")

                # Chain to validation task
                validation_task = validate_and_promote_task.apply_async(args=[staging_webhook.id])

            except WebhookLog.DoesNotExist:
                pass

        return {
            "status": "success",
            "message": f"Random user data successfully stored in table '{table_name}'",
            "table": table_name,
            "rows": len(df),
        }

    except Exception as e:
        # Update webhook status to failed
        if webhook_id:
            try:
                webhook = WebhookLog.objects.get(id=webhook_id)
                webhook.status = 'failed'
                webhook.save()
            except WebhookLog.DoesNotExist:
                pass
        return {"status": "error", "message": str(e)}


@shared_task(bind=True)
def validate_and_promote_task(self, staging_webhook_id):
    """
    Validate data from new_etl_db and promote to main_db if validation passes.
    """
    from app.models import WebhookLog, UploadedFile
    import sqlalchemy

    try:
        staging_webhook = WebhookLog.objects.get(id=staging_webhook_id)
        user = staging_webhook.user

        if not validate_permissions(user, "upload"):
            staging_webhook.status = 'permission_denied'
            staging_webhook.validation_errors = {"error": "Permission denied by ABAC"}
            staging_webhook.save()
            return {"status": "error", "message": "Permission denied by ABAC"}

        # Update status to processing
        staging_webhook.status = 'processing'
        staging_webhook.save()

        table_name = staging_webhook.table_name

        # Validation passed (only ABAC permission check performed), promote to main_db
        staging_webhook.status = 'validated'
        staging_webhook.save()

        # Update UploadedFile validation_result
        uploaded_file = UploadedFile.objects.filter(
            user=user,
            table_name=table_name
        ).order_by('-uploaded_at').first()
        if uploaded_file:
            uploaded_file.validation_result = 'passed'
            uploaded_file.save()

        # Chain to promote task
        promote_task = promote_to_main_db_task.apply_async(args=[staging_webhook_id])

        return {"status": "validated", "message": "Data validated successfully, promoting to main database"}

    except Exception as e:
        try:
            staging_webhook.status = 'failed'
            staging_webhook.validation_errors = {"error": str(e)}
            staging_webhook.save()
        except:
            pass
        return {"status": "error", "message": str(e)}


@shared_task(bind=True)
def promote_to_main_db_task(self, file_id):
    """
    Celery Task #2 - MAIN DB Promotion
    Read data from TEMP database, re-validate business rules,
    insert into MAIN database with transactions and rollback on failure.
    Update UploadedFile.status = SUCCESS.
    """
    from app.models import WebhookLog, UploadedFile
    from django.utils import timezone
    from django.db import transaction

    try:
        # Get webhook log by file_id
        webhook = WebhookLog.objects.get(file_id=file_id)
        user = webhook.user

        if not validate_permissions(user, "upload"):
            webhook.status = 'permission_denied'
            webhook.validation_errors = {"error": "Permission denied by ABAC"}
            webhook.save()
            return {"status": "error", "message": "Permission denied by ABAC"}

        # Check if status is TEMP_COMPLETED
        uploaded_file = UploadedFile.objects.filter(
            user=user,
            filename=webhook.file_name,
            status='TEMP_COMPLETED'
        ).first()

        if not uploaded_file:
            webhook.status = 'failed'
            webhook.validation_errors = {"error": "File not ready for promotion"}
            webhook.save()
            return {"status": "error", "message": "File not ready for promotion"}

        table_name = webhook.table_name

        # Engines for both databases
        temp_engine = get_engine()  # TEMP DB
        main_db_url = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/etl_main_db"
        main_engine = create_engine(main_db_url)

        # Read data from TEMP DB
        query = f"SELECT * FROM `{table_name}`"
        df = pd.read_sql(query, temp_engine)

        # Re-validate business rules (extend as needed)
        if df.empty:
            webhook.status = 'failed'
            webhook.validation_errors = {"error": "No data found in TEMP DB"}
            webhook.save()
            return {"status": "error", "message": "No data found in TEMP DB"}

        # Insert into MAIN DB with transaction
        with main_engine.begin() as conn:
            df.to_sql(table_name, con=conn, if_exists="replace", index=False)

        # Update webhook status
        webhook.status = 'stored_in_main_db'
        webhook.save()

        # Update UploadedFile
        uploaded_file.status = 'SUCCESS'
        uploaded_file.promoted_at = timezone.now()
        uploaded_file.validation_result = 'passed'
        uploaded_file.save()

        return {
            "status": "success",
            "message": f"Data promoted to MAIN database table '{table_name}'",
            "rows": len(df)
        }

    except Exception as e:
        try:
            webhook.status = 'promotion_failed'
            webhook.validation_errors = {"error": str(e)}
            webhook.save()
        except:
            pass
        return {"status": "error", "message": str(e)}
