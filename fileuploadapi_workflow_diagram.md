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
    allowed_extensions = ['csv', 'xml', 'json', 'xlsx', 'xls']
    |
    +-- Extension NOT in allowed? --> Return 400 Bad Request {"error": "File is not valid. Only CSV, XML, JSON, and Excel files are allowed."}
    |
    v
[5] Save Metadata to UploadedFile Model
    uploaded_file = UploadedFile.objects.create(
        filename=django_file.name,
        table_name=table_name,
        user=user,
        rows_added=0
    )
    |
    v
[6] Generate Unique File ID
    file_id = str(uuid.uuid4())
    |
    v
[7] Determine File Type
    file_type = django_file.name.split('.')[-1].lower() if '.' in django_file.name else 'unknown'
    |
    v
[8] Save File to Temporary Location
    temp_dir = tempfile.gettempdir()
    temp_file_path = os.path.join(temp_dir, f"{file_id}_{django_file.name}")
    with open(temp_file_path, 'wb') as temp_file:
        for chunk in django_file.chunks():
            temp_file.write(chunk)
    |
    v
[9] Save to WebhookLog
    webhook_log = WebhookLog.objects.create(
        file_name=django_file.name,
        file_id=file_id,
        user=user,
        source="file_upload",
        file_size=django_file.size,
        file_type=file_type,
        table_name=table_name,
        status='pending',
        file_path=temp_file_path
    )
    |
    v
[10] HTTP Request to Store File Details
     POST /api/store-file-details/ with file_id, filename, table_name, file_size, file_type, temp_path
     |
     +-- Request Failed? --> Return 500 Internal Server Error {"error": "Failed to store file details: <error>"}
     |
     v
[11] HTTP Request to Trigger Processing
     POST /api/webhook/trigger-processing/ with file_id
     |
     +-- Request Failed? --> Return 500 Internal Server Error {"error": "Failed to trigger processing: <error>"}
     |
     v
[12] Return Success Response
     Return 202 Accepted {
         "message": "File uploaded successfully. Processing started automatically.",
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
[1] Retrieve FileDetails and WebhookLog
    - Get FileDetails by file_id
    - Update status to 'processing'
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
    df.to_sql(table_name, engine, if_exists="append", index=False)
    |
    v
[5] Update WebhookLog Status
    webhook_log.status = 'temp_completed'
    webhook_log.save()
    |
    v
[6] Trigger Metadata Storage (HTTP Request)
    POST /api/webhook/store-metadata/ with file_id
    |
    v
[7] Store Metadata and Promote to Main DB
    - Update status to 'metadata_stored'
    - Trigger promote_to_main_db_task.delay(file_id)
    |
    v
[8] Promote to MAIN MySQL Table (etl_main_db)
    - Copy data from TEMP to MAIN DB
    - Update final status
    |
    v
[9] Update UploadedFile Model
    uploaded_file.rows_added = len(df)
    uploaded_file.save()
    |
    v
[10] Task Complete
