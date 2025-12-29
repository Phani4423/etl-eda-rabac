# File Upload API - Endpoint Triggering Flowchart

## Updated Two-Endpoint Architecture Flow

```
┌─────────────────┐
│   USER UPLOADS  │
│       FILE      │
│                 │
│ POST /api/upload/ │
│ (FileUpload-    │
│  APIView)       │
└─────────┬───────┘
          │
          │ User submits file via FileUploadAPIView
          │
          v
┌─────────────────┐    ┌─────────────────┐
│  VALIDATION     │    │  FILE STORAGE   │
│                 │    │                 │
│ • ABAC perms    │    │ • Save to temp  │
│ • File type     │    │ • Generate ID   │
│ • Auth token    │    │ • WebhookLog    │
└─────────┬───────┘    └─────────┬───────┘
          │                      │
          └──────────────────────┘
                   │
                   v
┌─────────────────┐
│ STEP 1: STORE   │
│ FILE DETAILS    │
│                 │
│ POST /api/store-│
│ file-details/   │
│ (StoreFile-     │
│ DetailsAPIView) │
└─────────┬───────┘
          │
          │ HTTP Request with:
          │ • file_id
          │ • filename
          │ • table_name
          │ • file_size
          │ • file_type
          │ • temp_path
          │ • Auth token
          │
          v
┌─────────────────┐
│ FILE DETAILS    │
│ STORED IN DB    │
│                 │
│ FileDetails     │
│ Model           │
└─────────┬───────┘
          │
          │ Success Response
          │
          v
┌─────────────────┐
│ STEP 2: TRIGGER │
│   PROCESSING    │
│                 │
│ POST /api/web-  │
│ hook/trigger-   │
│ processing/     │
│ (Trigger-       │
│ Processing-     │
│ WebhookAPIView) │
└─────────┬───────┘
          │
          │ HTTP Request with:
          │ • file_id
          │ • Auth token
          │
          v
┌─────────────────┐
│ PROCESSING      │
│ STARTED         │
│                 │
│ Celery Task     │
│ process_temp_db │
│ _task begins    │
└─────────┬───────┘
          │
          │ Background processing:
          │ • Read file from temp
          │ • Parse and validate
          │ • Store in TEMP DB
          │ • Continue to metadata
          │   and promotion steps
          │
          v
┌─────────────────┐
│   SUCCESS       │
│                 │
│ File processed  │
│ and promoted to │
│ MAIN database   │
└─────────────────┘
```

## Key Components

### 1. FileUploadAPIView (`/api/upload/`)
- **Input**: File + optional table_name
- **Validation**:
  - User authentication (Token)
  - ABAC permissions (`upload`)
  - File type validation (CSV, JSON, XML, Excel)
- **Actions**:
  - Save file to temporary location
  - Generate unique `file_id`
  - Create WebhookLog entry
  - **Trigger Step 1**: HTTP POST to `/api/store-file-details/`

### 2. StoreFileDetailsAPIView (`/api/store-file-details/`)
- **Input**: file_id, filename, table_name, file_size, file_type, temp_path
- **Validation**:
  - User authentication (Token)
  - ABAC permissions (`upload`)
- **Actions**:
  - Create/update FileDetails record
  - Set status to 'stored'
  - **Trigger Step 2**: HTTP POST to `/api/webhook/trigger-processing/`

### 3. TriggerProcessingWebhookAPIView (`/api/webhook/trigger-processing/`)
- **Input**: file_id
- **Validation**:
  - User authentication (Token)
  - ABAC permissions (`upload`)
  - FileDetails existence and ownership
- **Actions**:
  - Update FileDetails status to 'processing'
  - Start Celery task: `process_temp_db_task.delay(file_id)`

### 4. Background Processing Flow
- **TEMP DB Processing**: Parse file, validate data, store in `new_etl_db`
- **Metadata Storage**: Update status, prepare for promotion
- **MAIN DB Promotion**: Move data to `etl_main_db`
- **Final Status**: Update to 'SUCCESS'

## HTTP Request Details

### Store File Details Request
```http
POST /api/store-file-details/
Authorization: Token <user_token>
Content-Type: application/json

{
  "file_id": "uuid-string",
  "filename": "uploaded_file.csv",
  "table_name": "target_table",
  "file_size": 1024,
  "file_type": "csv",
  "temp_path": "/tmp/uuid_uploaded_file.csv"
}
```

### Trigger Processing Request
```http
POST /api/webhook/trigger-processing/
Authorization: Token <user_token>
Content-Type: application/json

{
  "file_id": "uuid-string"
}
```

## Error Handling
- Each endpoint validates permissions and ownership
- Failed HTTP requests are logged and cause upload failure
- Temporary files are cleaned up on errors
- Status tracking allows for retry/resume capabilities

This flowchart illustrates the new two-endpoint architecture that separates file storage from processing initiation, providing better modularity and error handling.
