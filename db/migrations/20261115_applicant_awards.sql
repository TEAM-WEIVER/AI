-- WEI-13: persist the awards from the submitted profile snapshot.
-- Apply before starting the updated worker. Existing profiles receive [].
BEGIN;
ALTER TABLE user_essays
    ADD COLUMN IF NOT EXISTS awards JSONB NOT NULL DEFAULT '[]'::jsonb;
COMMIT;
