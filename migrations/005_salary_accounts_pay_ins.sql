-- Salary collection account per user, and recorded salary pay-ins.
BEGIN;

CREATE TABLE salary_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL UNIQUE REFERENCES users(id),
    ledger_account_id UUID NOT NULL REFERENCES ledger_accounts(id),
    provider TEXT NOT NULL,
    account_number TEXT NOT NULL UNIQUE,
    account_name TEXT NOT NULL,
    bank_name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE pay_ins (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    salary_account_id UUID NOT NULL REFERENCES salary_accounts(id),
    provider TEXT NOT NULL,
    provider_reference TEXT NOT NULL UNIQUE,
    amount BIGINT NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    ledger_transaction_id UUID NOT NULL REFERENCES ledger_transactions(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_pay_ins_user ON pay_ins (user_id);

COMMIT;
