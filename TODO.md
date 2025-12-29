# Automate Webhook Calls for File Processing

## Objective
Automate the file processing workflow by removing manual "next_steps" and triggering start_processing and promote_to_main automatically after file upload. Make these calls visible in ngrok by using HTTP requests.

## Tasks
- [x] Modify FileUploadAPIView to automatically trigger start_processing after file upload
- [x] Update process_temp_db_task to use HTTP request for promote_to_main instead of direct task call
- [x] Update response message in FileUploadAPIView to indicate automatic processing
- [x] Add BASE_URL setting for webhook calls
- [x] Test the automated workflow

## Files to Edit
- app/views.py: FileUploadAPIView.post()
- app/tasks.py: process_temp_db_task()
- data/settings.py: Added BASE_URL setting

## Followup
- Ensure ngrok captures the HTTP requests
- Verify task chaining works properly
- Test by uploading a file and checking if both tasks execute automatically

## Testing Instructions
1. Start Django server: `python manage.py runserver 8000`
2. Start Celery worker: `celery -A data worker --loglevel=info`
3. Start ngrok: `ngrok http 8000` (if using ngrok)
4. Upload a file via POST to /api/file-upload/
5. Check that processing starts automatically without manual webhook calls
6. Verify webhook logs show automatic execution
7. Check ngrok dashboard for HTTP requests to /api/webhook/promote-to-main/
