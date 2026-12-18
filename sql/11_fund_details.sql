BEGIN;
ALTER TABLE fundexpense ADD COLUMN IF NOT EXISTS description text;
ALTER TABLE fundexpense ADD COLUMN IF NOT EXISTS approval_comment text;
ALTER TABLE fundexpense ADD COLUMN IF NOT EXISTS approved_by integer REFERENCES useraccount(user_id);
ALTER TABLE fundexpense ADD COLUMN IF NOT EXISTS approval_time timestamp;
COMMIT;
