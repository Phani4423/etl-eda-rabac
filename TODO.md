# Implementation Plan for Intermediate Webhook for Staging Data

## Completed Tasks
- [x] Update WebhookLog Model: Added 'database', 'row_count', and 'metadata' fields
- [x] Update STATUS_CHOICES and STAGE_CHOICES: Added new statuses and stages
- [x] Modify process_upload_task: Create staging webhook after storing data in new_etl_db
- [x] Modify fetch_random_users_task: Create staging webhook after storing data
- [x] Update validate_and_promote_task: Accept staging_webhook_id, use webhook metadata for validation
- [x] Update promote_to_main_db_task: Accept staging_webhook_id, use webhook metadata for promotion

## Remaining Tasks
- [x] Create and run migration for new fields in WebhookLog model
- [x] Test the updated pipeline to ensure it works correctly
- [x] Ensure backward compatibility with existing code
- [x] Update any documentation if needed

## Status Flow
- pending → staging_completed (after data stored in new_etl_db) → validated (after validation passes) → stored_in_main_db (after promotion to main DB)
- Failure paths: failed_parsing, failed_validation, promotion_failed, permission_denied

## Key Changes Made
- WebhookLog now includes database name, row count, and metadata
- Tasks now create and use staging webhooks instead of validation webhooks
- Validation and promotion tasks read from webhook metadata instead of hardcoded values
- ABAC permissions enforced in all tasks
