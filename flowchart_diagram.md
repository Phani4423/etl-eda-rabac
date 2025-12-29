# ETL RABAC File Upload Flowchart

## Complete Endpoint Triggering Sequence

```
┌─────────────────┐
│   FILE UPLOAD   │
│                 │
│ POST /api/file- │
│ upload/         │
│ (FileUpload-    │
│  APIView)       │
└─────────┬───────┘
          │
          │ 1. Validates ABAC permissions
          │ 2. Saves file to temp location
          │ 3. Creates WebhookLog entry
          │ 4. Automatically triggers HTTP request to:
          │
          v
┌─────────────────┐
│ START PROCESSING│
│                 │
│ POST /api/web-  │
│ hook/start-     │
│ processing/     │
│ (StartProcessing│
│  WebhookAPIView)│
└─────────┬───────┘
          │
          │ 1. Validates ABAC permissions
          │ 2. Checks webhook status = 'pending'
          │ 3. Starts Celery task:
          │
          v
┌─────────────────┐
│ TEMP DB PROCESS │
│                 │
│ process_temp_db_│
│ task (Celery)   │
└─────────┬───────┘
          │
          │ 1. Validates ABAC permissions
          │ 2. Reads uploaded file
          │ 3. Parses and validates data
          │ 4. Stores in TEMP DB (new_etl_db)
          │ 5. Updates status to 'temp_completed'
          │ 6. Automatically triggers HTTP request to:
          │
          v
┌─────────────────┐
│ STORE METADATA  │
│                 │
│ POST /api/store-│
│ metadata/       │
│ (StoreMetadata- │
│  APIView)       │
└─────────┬───────┘
          │
          │ 1. Validates ABAC permissions
          │ 2. Checks webhook status = 'temp_completed'
          │ 3. Updates status to 'metadata_stored'
          │ 4. Automatically triggers HTTP request to:
          │
          v
┌─────────────────┐
│ PROMOTE TO MAIN │
│                 │
│ POST /api/web-  │
│ hook/promote-   │
│ to-main/        │
│ (PromoteToMain- │
│  WebhookAPIView)│
└─────────┬───────┘
          │
          │ 1. Validates ABAC permissions
          │ 2. Checks webhook status = 'metadata_stored'
          │ 3. Starts Celery task:
          │
          v
┌─────────────────┐
│ MAIN DB PROMOTE │
│                 │
│ promote_to_main_│
│ db_task (Celery)│
└─────────┬───────┘
          │
          │ 1. Validates ABAC permissions
          │ 2. Reads data from TEMP DB
          │ 3. Promotes to MAIN DB (etl_main_db)
          │ 4. Updates final status to 'SUCCESS'
          │
          v
┌─────────────────┐
│     SUCCESS     │
│                 │
│ File processing │
│ completed       │
└─────────────────┘
```

## Endpoint Summary

### HTTP Endpoints Triggered:
1. **`/api/file-upload/`** - Initial file upload
2. **`/api/webhook/start-processing/`** - Start temp DB processing
3. **`/api/store-metadata/`** - Store metadata after temp processing
4. **`/api/webhook/promote-to-main/`** - Promote to main database

### Celery Tasks Executed:
1. **`process_temp_db_task`** - TEMP database processing
2. **`promote_to_main_db_task`** - MAIN database promotion

### Security Checks at Each Step:
- ✅ ABAC permission validation (`upload` permission required)
- ✅ User ownership verification
- ✅ Status progression validation
- ✅ Error handling and rollback

### Database Operations:
- **TEMP DB**: `new_etl_db` - Initial data storage
- **MAIN DB**: `etl_main_db` - Final production storage

This flowchart shows the complete automated workflow from file upload to final data promotion with all security validations in place.
