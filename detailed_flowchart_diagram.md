# Detailed File Upload Flowchart with Two-Endpoint Architecture

## Current Implementation Analysis

```
POST /api/file-upload/ (FileUploadAPIView.post())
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
├── 4. Create File Details Storage
│   ├── UploadedFile.objects.create()
│   │   ├── filename=django_file.name
│   │   ├── table_name=table_name
│   │   ├── user=user
│   │   └── rows_added=0
│   └── Continue
│
├── 5. Generate Unique Identifiers
│   ├── file_id = str(uuid.uuid4())
│   ├── file_type = extension detection
│   └── Continue
│
├── 6. Save File to Temporary Location
│   ├── temp_file_path = os.path.join(temp_dir, f"{file_id}_{django_file.name}")
│   ├── Write file chunks to temp location
│   └── Continue
│
├── 7. Create WebhookLog Entry
│   ├── WebhookLog.objects.create()
│   │   ├── file_name=django_file.name
│   │   ├── file_id=file_id
│   │   ├── user=user
│   │   ├── source="file_upload"
│   │   ├── file_size=django_file.size
│   │   ├── file_type=file_type
│   │   ├── table_name=table_name
│   │   ├── status='pending'
│   │   └── file_path=temp_file_path
│   └── Continue
│
├── 8. Trigger Start Processing Webhook
│   ├── HTTP POST to /api/webhook/start-processing/
│   ├── Headers: Authorization Token
│   ├── Body: {'file_id': file_id}
│   ├── ✓ Success (202) → Get task_id
│   └── ✗ Failed → Return 500 error
│
└── 9. Return Success Response
    ├── {
    │     "message": "File uploaded successfully. Processing started automatically.",
    │     "file_id": file_id,
    │     "task_id": task_id,
    │     "status": "PROCESSING_STARTED"
    │   }
    └── HTTP 202 ACCEPTED
```

## Proposed Two-Endpoint Architecture

```
POST /api/file-upload/ (FileUploadAPIView.post())
│
├── 1-7. Same as above (validation, file storage, webhook creation)
│
├── 8. Create File Details Endpoint Call
│   ├── HTTP POST to /api/store-file-details/
│   ├── Body: {
│   │     'file_id': file_id,
│   │     'filename': django_file.name,
│   │     'table_name': table_name,
│   │     'file_size': django_file.size,
│   │     'file_type': file_type,
│   │     'temp_path': temp_file_path
│   │   }
│   └── Continue
│
└── 9. Trigger Processing Webhook
    ├── HTTP POST to /api/webhook/trigger-processing/
    ├── Body: {'file_id': file_id}
    └── Return success response
```

## New Endpoints to Create

### 1. Store File Details Endpoint
```python
class StoreFileDetailsAPIView(APIView):
    """
    POST /api/store-file-details/

    Stores detailed file information uploaded by user.
    Creates or updates file metadata entry.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Validate user permissions
        # Store file details in database
        # Return file_details_id or confirmation
        pass
```

### 2. Trigger Processing Webhook
```python
class TriggerProcessingWebhookAPIView(APIView):
    """
    POST /api/webhook/trigger-processing/

    Takes file details from store-file-details endpoint
    and passes to Celery for background processing.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Get file_id from request
        # Retrieve file details from database
        # Trigger Celery task with file details
        # Return task_id
        pass
```

## Complete Flow with Two Endpoints

```
User Uploads File
    ↓
FileUploadAPIView.post()
    ↓
Validations (ABAC, Input, File Type)
    ↓
Save File to Temp Location
    ↓
HTTP POST /api/store-file-details/
    ↓
StoreFileDetailsAPIView
├── Validate permissions
├── Create/Update file details record
└── Return file_details_id
    ↓
HTTP POST /api/webhook/trigger-processing/
    ↓
TriggerProcessingWebhookAPIView
├── Get file details by file_details_id
├── Trigger Celery process_temp_db_task
└── Return task_id
    ↓
Celery Background Processing
├── process_temp_db_task
├── HTTP POST /api/store-metadata/
├── StoreMetadataAPIView
├── HTTP POST /api/webhook/promote-to-main/
└── promote_to_main_db_task
```

## Benefits of Two-Endpoint Architecture

1. **Separation of Concerns**: File storage vs processing trigger
2. **Better Error Handling**: Each endpoint can fail independently
3. **Reusability**: Store-file-details can be called from other upload methods
4. **Audit Trail**: Complete tracking of file lifecycle
5. **Scalability**: Each endpoint can be optimized separately

## Implementation Checklist

- [ ] Create StoreFileDetailsAPIView
- [ ] Create TriggerProcessingWebhookAPIView
- [ ] Update FileUploadAPIView to use new endpoints
- [ ] Add URL patterns for new endpoints
- [ ] Test complete flow
- [ ] Update documentation

Would you like me to implement these new endpoints and update the FileUploadAPIView to use this two-endpoint architecture?
