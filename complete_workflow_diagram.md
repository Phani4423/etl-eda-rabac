# Complete FileUploadAPIView Workflow Diagram

## Workflow Overview

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   FileUpload    │───▶│ StoreFileDetails│───▶│TriggerProcessing│
│   APIView       │    │   APIView       │    │  WebhookAPIView │
└─────────────────┘    └─────────────────┘    └─────────────────┘
         │                       │                       │
         ▼                       ▼                       ▼
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   FileDetails   │    │   WebhookLog    │    │   Celery Tasks  │
│   (Tracking)    │    │   (Metadata)    │    │   (Async ETL)   │
└─────────────────┘    └─────────────────┘    └─────────────────┘
         │                       │                       │
         ▼                       ▼                       ▼
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Temp File     │    │   MySQL DBs     │    │   UploadedFile  │
│   Storage       │    │   (new_etl_db   │    │   (Final Track) │
└─────────────────┘    │    & etl_main_db)│    └─────────────────┘
                       └─────────────────┘
```

## Detailed Workflow Steps

### POST /upload/ (FileUploadAPIView.post())
    │
    ├── 1. ABAC Permission Check
    │   ├── validate_permissions(request.user, "upload")
    │   ├── ✗ Denied → Return 403 {"error": "Access denied by ABAC policy."}
    │   └── ✓ Allowed → Continue
    │
    ├── 2. Input Validation (FileUploadSerializer)
    │   ├── Required: file (FileField)
    │   ├── Optional: table_name (CharField, default: "uploaded_data")
    │   ├── ✗ Invalid → Return 400 (serializer.errors)
    │   └── ✓ Valid → Continue
    │
    ├── 3. File Type Validation
    │   ├── Allowed: ['csv', 'xml', 'json', 'xlsx', 'xls']
    │   ├── ✗ Invalid → Return 400 {"error": "File is not valid..."}
    │   └── ✓ Valid → Continue
    │
    ├── 4. Generate File ID
    │   └── file_id = str(uuid.uuid4())
    │
    ├── 5. Temporary File Storage
    │   ├── temp_dir = tempfile.gettempdir()
    │   ├── temp_file_path = f"{temp_dir}/{file_id}_{django_file.name}"
    │   └── Write file chunks to temp_file_path
    │
    ├── 6. WebhookLog Creation
    │   ├── WebhookLog.objects.create()
    │   │   ├── file_name=django_file.name
    │   │   ├── file_id=file_id
    │   │   ├── user=request.user
    │   │   ├── source="file_upload"
    │   │   ├── file_size=django_file.size
    │   │   ├── file_type=file_extension
    │   │   ├── table_name=table_name
    │   │   ├── status='pending'
    │   │   └── file_path=temp_file_path
    │
    ├── 7. Celery Task Trigger
    │   └── process_webhook_task.delay(webhook.id)
    │
    └── 8. Immediate Response
        └── Return 202 Accepted
            {
                "message": "File uploaded and processing pipeline started",
                "file_id": file_id,
                "task_id": task.id,
                "table": table_name,
                "pipeline": ["upload", "validation", "main_db_storage"]
            }

### process_webhook_task(webhook_id)
    │
    ├── 1. Fetch Webhook & Update Status
    │   ├── webhook = WebhookLog.objects.get(id=webhook_id)
    │   ├── webhook.status = 'pending'
    │   ├── webhook.task_id = self.request.id
    │   └── webhook.save()
    │
    ├── 2. Route by Source
    │   ├── If source == 'file_upload':
    │   │   ├── Read temp file: file_bytes = open(webhook.file_path, 'rb').read()
    │   │   ├── process_upload_task.apply_async([file_bytes, table_name, user.id, webhook.id])
    │   │   └── Return {"status": "success", "subtask_id": subtask.id}
    │   │
    │   └── If source == 'random_users':
    │       ├── fetch_random_users_task.apply_async([count, user.id, webhook.id])
    │       └── Return {"status": "success", "subtask_id": subtask.id}
    │
    ├── 3. Cleanup
    │   ├── if webhook.file_path: os.remove(webhook.file_path)
    │   └── Return result

### process_upload_task(file_bytes, table_name, user_id, webhook_id)
    │
    ├── 1. User & Permission Validation
    │   ├── user = User.objects.get(id=user_id)
    │   ├── validate_permissions(user, "upload")
    │   ├── ✗ Denied → Return {"status": "error", "message": "Permission denied"}
    │   └── ✓ Allowed → Continue
    │
    ├── 2. Update Webhook Status
    │   ├── webhook.status = 'processing'
    │   └── webhook.save()
    │
    ├── 3. File Parsing
    │   ├── Try parsers: CSV → JSON → XML → Excel
    │   ├── df["uploaded_at"] = datetime.utcnow()
    │   ├── ✗ Failed → webhook.status = 'failed' → Return error
    │   └── ✓ Success → Continue
    │
    ├── 4. Data Validation
    │   ├── if df.empty: Return error
    │   └── ✓ Has data → Continue
    │
    ├── 5. MySQL Storage (new_etl_db)
    │   ├── engine = get_engine()  # mysql+pymysql://root:root@localhost:3306/new_etl_db
    │   ├── df.to_sql(table_name, engine, if_exists="append", index=False)
    │   └── Update UploadedFile.rows_added = len(df)
    │
    ├── 6. Create Validation Webhook
    │   ├── validation_webhook = WebhookLog.objects.create(...)
    │   │   ├── source='validation_pending'
    │   │   ├── status='pending'
    │   │   ├── stage='validation'
    │   │   └── parent_webhook=webhook
    │   └── validate_and_promote_task.apply_async([validation_webhook.id])
    │
    ├── 7. Update Status
    │   ├── webhook.status = 'success'
    │   └── webhook.save()
    │
    └── Return {"status": "success", "rows": len(df), "table": table_name}

### validate_and_promote_task(validation_webhook_id)
    │
    ├── 1. Fetch & Validate Permissions
    │   ├── validation_webhook = WebhookLog.objects.get(id=validation_webhook_id)
    │   ├── validate_permissions(user, "upload")
    │   ├── ✗ Denied → status='failed' → Return error
    │   └── ✓ Allowed → Continue
    │
    ├── 2. Data Retrieval
    │   ├── query = f"SELECT * FROM `{table_name}`"
    │   └── df = pd.read_sql(query, new_etl_engine)
    │
    ├── 3. Validation Checks
    │   ├── Null values in critical columns (first 3)
    │   ├── Data type consistency
    │   ├── Row count matches expected
    │   ├── ✗ Failed → status='failed_validation' → Return errors
    │   └── ✓ Passed → status='validated' → Continue
    │
    ├── 4. Trigger Promotion
    │   └── promote_to_main_db_task.apply_async([validation_webhook_id])
    │
    └── Return {"status": "validated", "message": "Data validated..."}

### promote_to_main_db_task(validation_webhook_id)
    │
    ├── 1. Setup Engines
    │   ├── new_etl_engine = get_engine()  # new_etl_db
    │   └── main_db_engine = create_engine(...)  # etl_main_db
    │
    ├── 2. Data Transfer
    │   ├── df = pd.read_sql(f"SELECT * FROM `{table_name}`", new_etl_engine)
    │   └── df.to_sql(table_name, main_db_engine, if_exists="replace", index=False)
    │
    ├── 3. Status Update
    │   ├── validation_webhook.status = 'stored'
    │   ├── uploaded_file.validation_result = 'stored_in_main_db'
    │   └── Save changes
    │
    └── Return {"status": "success", "message": "Data promoted...", "rows": len(df)}

## Data Models

### UploadedFile
├── user (ForeignKey → User)
├── filename (CharField)
├── uploaded_at (DateTimeField)
├── table_name (CharField)
├── rows_added (IntegerField)
└── validation_result (CharField)

### WebhookLog
├── file_name, file_id, user
├── source ('file_upload'/'random_users'/'validation_pending')
├── status ('pending'/'processing'/'success'/'failed'/etc.)
├── stage ('etl'/'validation')
├── table_name, count, file_size, file_type
├── task_id (Celery task ID)
├── file_path (temp file location)
├── parent_webhook (self-referencing for validation chain)
└── validation_errors (JSONField)

### FileUploadSerializer
├── file (FileField, required)
└── table_name (CharField, optional)

## Databases

### new_etl_db (MySQL)
├── Staging database for initial ETL
└── URL: mysql+pymysql://root:root@localhost:3306/new_etl_db

### etl_main_db (MySQL)
├── Production database for validated data
└── URL: mysql+pymysql://root:root@localhost:3306/etl_main_db
