-- Payouts to beneficiaries through Paystack transfers.
BEGIN;

-- Paystack's id for the beneficiary's bank account, created once and reused.
ALTER TABLE beneficiaries ADD COLUMN paystack_recipient_code TEXT;

CREATE TABLE transfers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    -- UNIQUE: one split line can only ever create one transfer, so a
    -- beneficiary is never paid twice for the same split.
    split_line_id UUID NOT NULL UNIQUE REFERENCES split_run_lines(id),
    beneficiary_id UUID NOT NULL REFERENCES beneficiaries(id),
    amount BIGINT NOT NULL CHECK (amount > 0),
    -- Sent to Paystack as the transfer reference. Paystack refuses a second
    -- transfer with the same reference, so retries are safe.
    reference TEXT NOT NULL UNIQUE,
    -- queued: not sent yet. processing: sent, waiting for Paystack's answer.
    -- successful / failed: final. A failed transfer is refunded to the salary account.
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'successful', 'failed')),
    provider_transfer_code TEXT,
    failure_reason TEXT,
    attempts INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_transfers_user ON transfers (user_id);
CREATE INDEX idx_transfers_status ON transfers (status);

-- Payouts split before this migration are waiting in transit: queue them too.
INSERT INTO transfers (user_id, split_line_id, beneficiary_id, amount, reference)
SELECT r.user_id, l.id, l.beneficiary_id, l.allocated,
       'psplit_' || replace(gen_random_uuid()::text, '-', '')
FROM split_run_lines l JOIN split_runs r ON r.id = l.run_id
WHERE l.status = 'pending' AND l.beneficiary_id IS NOT NULL AND l.allocated > 0;

COMMIT;
