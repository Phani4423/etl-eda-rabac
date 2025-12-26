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
def process_upload_task(self, file_bytes, table_name, user_id=None, webhook_id=None):
    """
    Process uploaded file bytes and save to MySQL table using pandas.
    ABAC enforced.
    """
    import io
    from app.models import User, UploadedFile, WebhookLog

    if user_id is None:
        return {"status": "error", "message": "User not provided"}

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
        # Try reading as CSV, JSON, XML, Excel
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
            # Update webhook status to failed
            if webhook_id:
                try:
                    webhook = WebhookLog.objects.get(id=webhook_id)
                    webhook.status = 'failed'
                    webhook.save()
                except WebhookLog.DoesNotExist:
                    pass
            return {
                "status": "error",
                "message": f"Unsupported or unreadable file format. Last error: {last_error}",
            }

        if df.empty:
            # Update webhook status to failed
            if webhook_id:
                try:
                    webhook = WebhookLog.objects.get(id=webhook_id)
                    webhook.status = 'failed'
                    webhook.save()
                except WebhookLog.DoesNotExist:
                    pass
            return {"status": "error", "message": "File contains no data"}

        engine = get_engine()

        #  1. Store actual data
        df.to_sql(table_name, con=engine, if_exists="append", index=False)

        #  2. UPDATE UploadedFile with row count
        uploaded_file = (
            UploadedFile.objects
            .filter(user_id=user_id, table_name=table_name)
            .order_by("-uploaded_at")
            .first()
        )

        if uploaded_file:
            uploaded_file.rows_added = len(df)
            uploaded_file.save()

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
            "rows": len(df),
            "table": table_name,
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
            subtask = process_upload_task.apply_async(args=[file_bytes, webhook.table_name, user.id, webhook.id])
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
def promote_to_main_db_task(self, validation_webhook_id):
    """
    Copy validated data from new_etl_db to etl_main_db.
    """
    from app.models import WebhookLog, UploadedFile
    import sqlalchemy

    try:
        validation_webhook = WebhookLog.objects.get(id=validation_webhook_id)
        user = validation_webhook.user

        if not validate_permissions(user, "upload"):
            validation_webhook.status = 'failed'
            validation_webhook.validation_errors = {"error": "Permission denied by ABAC"}
            validation_webhook.save()
            return {"status": "error", "message": "Permission denied by ABAC"}

        table_name = validation_webhook.table_name

        # Engines for both databases
        new_etl_engine = get_engine()
        main_db_url = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/etl_main_db"
        main_db_engine = create_engine(main_db_url)

        # Read data from new_etl_db
        query = f"SELECT * FROM `{table_name}`"
        df = pd.read_sql(query, new_etl_engine)

        # Store in etl_main_db
        df.to_sql(table_name, con=main_db_engine, if_exists="replace", index=False)

        # Update webhook status
        validation_webhook.status = 'stored'
        validation_webhook.save()

        # Update UploadedFile with main_db_storage indication
        uploaded_file = UploadedFile.objects.filter(
            user=user,
            table_name=table_name
        ).order_by('-uploaded_at').first()
        if uploaded_file:
            uploaded_file.validation_result = 'stored_in_main_db'
            uploaded_file.save()

        return {"status": "success", "message": f"Data promoted to main database table '{table_name}'", "rows": len(df)}

    except Exception as e:
        try:
            validation_webhook.status = 'failed'
            validation_webhook.validation_errors = {"error": str(e)}
            validation_webhook.save()
        except:
            pass
        return {"status": "error", "message": str(e)}
