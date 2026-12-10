CREATE TABLE wallets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    ledger_account_id UUID NOT NULL REFERENCES ledger_accounts(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ
);

CREATE TABLE beneficiaries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    bank_code TEXT NOT NULL,
    account_number TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ
);

CREATE TABLE split_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    label TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('fixed', 'percent', 'remainder')),
    value BIGINT NOT NULL DEFAULT 0 CHECK (value >= 0),
    wallet_id UUID REFERENCES wallets(id),
    beneficiary_id UUID REFERENCES beneficiaries(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        (wallet_id IS NOT NULL AND beneficiary_id IS NULL)
        OR (wallet_id IS NULL AND beneficiary_id IS NOT NULL)
    )
);