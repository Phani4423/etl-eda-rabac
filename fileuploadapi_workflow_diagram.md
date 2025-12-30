FileUploadAPIView Workflow
==========================

POST /upload/
    |
    v
[1] Check ABAC Permissions (validate_permissions(user, "upload"))
    |
    +-- No Permission? --> Return 403 Forbidden {"error": "Access denied by ABAC policy."}
    |
    v
[2] Validate Serializer (FileUploadSerializer)
    |
    +-- Invalid? --> Return 400 Bad Request (serializer.errors)
    |
    v
[3] Extract File & Table Name
    django_file = serializer.validated_data["file"]
    table_name = serializer.validated_data.get("table_name") or "uploaded_data"
    |
    v
[4] Validate File Extension
    file_extension = django_file.name.split('.')[-1].lower() if '.' in django_file.name else 'unknown'
    allowed_extensions = ['csv', 'xlsx', 'xls']
    |
    +-- Extension NOT in allowed? --> Return 400 Bad Request {"error": "only accept excel and csv files"}
    |
    v
[5] Generate Unique File ID
    file_id = str(uuid.uuid4())
    |
    v
[6] Determine File Type
    file_type = django_file.name.split('.')[-1].lower() if '.' in django_file.name else 'unknown'
    |
    v
[7] Save File to Temporary Location
    temp_dir = tempfile.gettempdir()
    temp_file_path = os.path.join(temp_dir, f"{file_id}_{django_file.name}")
    with open(temp_file_path, 'wb') as temp_file:
        for chunk in django_file.chunks():
            temp_file.write(chunk)
    |
    v
[8] HTTP Request to Store File Details
     POST /api/store-file-details/ with file_id, filename, table_name, file_size, file_type, temp_path
     |
     +-- Request Failed? --> Return 500 Internal Server Error {"error": "Failed to store file details: <error>"}
     |
     v
[9] HTTP Request to Trigger Processing
     POST /api/webhook/trigger-processing/ with file_id
     |
     +-- Request Failed? --> Return 500 Internal Server Error {"error": "Failed to trigger processing: <error>"}
     |
     v
[10] Return Success Response
     Return 202 Accepted {
         "message": "File uploaded successfully. Metadata stored and processing started automatically.",
         "file_id": file_id,
         "task_id": task_id,
         "status": "PROCESSING_STARTED"
     }
     |
     +-- Exception Occurred? --> Return 500 Internal Server Error {"error": str(e)}

Background Processing (Celery Task):
====================================
process_temp_db_task.delay(file_id)
    |
    v
[1] Retrieve WebhookLog and UploadedFile
    - Get WebhookLog by file_id
    - Get UploadedFile with status 'PENDING'
    |
    v
[2] Load File from Temporary Path
    - Read file from temp_path
    - Parse as DataFrame (CSV, JSON, XML, Excel)
    - Add uploaded_at timestamp
    |
    v
[3] Validate DataFrame
    - Check if not empty
    |
    v
[4] Load to TEMP MySQL Table (new_etl_db)
    df.to_sql(table_name, engine, if_exists="replace", index=False)
    |
    v
[5] Update UploadedFile and WebhookLog
    - uploaded_file.rows_added = len(df)
    - uploaded_file.status = 'TEMP_COMPLETED'
    - webhook.status = 'temp_completed'
    - webhook.metadata = {'columns': ..., 'dtypes': ..., 'created_at': ...}
    - Clean up temp file
    |
    v
[6] HTTP Request to Fetch Temp Data
    POST /api/fetch-temp-data/ with file_id
    |
    v
[7] Fetch Data from TEMP DB
    - Query TEMP DB for data
    - Convert to list of dicts
    |
    v
[8] HTTP Request to Promote to Main
    POST /api/webhook/promote-to-main/ with file_id and data
    |
    v
[9] Promote to MAIN MySQL Table (etl_main_db)
    - Convert data to DataFrame
    - df.to_sql(table_name, main_engine, if_exists="replace", index=False)
    |
    v
[10] Update Models
     - webhook.status = 'stored_in_main_db'
     - uploaded_file.status = 'SUCCESS'
     - uploaded_file.promoted_at = timezone.now()
     |
     v
[11] Task Complete
