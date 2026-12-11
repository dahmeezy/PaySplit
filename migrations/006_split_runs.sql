-- Split execution: one run per pay-in, one line per rule.
BEGIN;

CREATE TABLE split_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    -- UNIQUE: the same salary pay-in can never be split twice.
    pay_in_id UUID NOT NULL UNIQUE REFERENCES pay_ins(id),
    trigger TEXT NOT NULL CHECK (trigger IN ('automatic', 'manual')),
    income BIGINT NOT NULL,
    total_allocated BIGINT NOT NULL,
    remaining BIGINT NOT NULL,
    status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_split_runs_user ON split_runs (user_id);

-- A copy of each rule is kept, so history survives if the rule is edited or deleted.
CREATE TABLE split_run_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES split_runs(id),
    rule_id UUID NOT NULL,
    label TEXT NOT NULL,
    kind TEXT NOT NULL,
    value BIGINT NOT NULL,
    priority SMALLINT NOT NULL,
    wallet_id UUID REFERENCES wallets(id),
    beneficiary_id UUID REFERENCES beneficiaries(id),
    requested BIGINT NOT NULL,
    available BIGINT NOT NULL,
    allocated BIGINT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('successful', 'pending', 'failed', 'skipped')),
    reason TEXT,
    ledger_transaction_id UUID REFERENCES ledger_transactions(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_split_run_lines_run ON split_run_lines (run_id);

-- Money for beneficiaries waits here until the Paystack transfer finishes.
INSERT INTO ledger_accounts (id, name, kind, allow_negative)
VALUES ('00000000-0000-0000-0000-000000000002', 'Payouts in transit', 'clearing', false);

COMMIT;
