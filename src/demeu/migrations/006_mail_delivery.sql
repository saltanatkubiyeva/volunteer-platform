-- Real email delivery: outbox keeps the status of every email, demo accounts never get real emails.

-- up
ALTER TABLE outbox ADD COLUMN status TEXT NOT NULL DEFAULT 'skipped' CHECK (status IN ('queued', 'sent', 'failed', 'skipped'));
ALTER TABLE outbox ADD COLUMN error TEXT;
ALTER TABLE outbox ADD COLUMN sent_at TEXT;
ALTER TABLE users ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1));
ALTER TABLE deed_requests ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1));
UPDATE users SET is_demo = 1;
UPDATE deed_requests SET is_demo = 1;

-- down
ALTER TABLE deed_requests DROP COLUMN is_demo;
ALTER TABLE users DROP COLUMN is_demo;
ALTER TABLE outbox DROP COLUMN sent_at;
ALTER TABLE outbox DROP COLUMN error;
ALTER TABLE outbox DROP COLUMN status;
