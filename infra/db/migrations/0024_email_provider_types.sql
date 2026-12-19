-- 0024_email_provider_types
-- Add transactional email providers without changing existing provider rows.

BEGIN;

ALTER TYPE email_provider_type ADD VALUE IF NOT EXISTS 'brevo';
ALTER TYPE email_provider_type ADD VALUE IF NOT EXISTS 'resend';

INSERT INTO schema_migrations (version) VALUES ('0024_email_provider_types');

COMMIT;
