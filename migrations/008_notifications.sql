-- In-app notifications. Each one is also sent to the user by email.
BEGIN;

CREATE TABLE notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('split_completed', 'transfer_failed', 'verification_result')),
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    email_sent BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_notifications_user ON notifications (user_id, created_at);

COMMIT;
