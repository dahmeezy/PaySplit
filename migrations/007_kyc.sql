-- KYC: a status on each user, and a record of every verification attempt.
-- The full BVN/NIN is never stored, only its last 4 digits.
BEGIN;

ALTER TABLE users
    ADD COLUMN kyc_status TEXT NOT NULL DEFAULT 'not_started'
    CHECK (kyc_status IN ('not_started', 'approved', 'rejected'));

CREATE TABLE kyc_checks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    provider TEXT NOT NULL,
    id_type TEXT NOT NULL CHECK (id_type IN ('bvn', 'nin')),
    id_last4 TEXT NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('approved', 'rejected', 'error')),
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_kyc_checks_user ON kyc_checks (user_id);

COMMIT;
