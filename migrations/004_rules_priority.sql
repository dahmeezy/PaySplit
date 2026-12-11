-- Align split rules with the PRD: priority, no remainder kind,
-- and at most one rule per wallet or beneficiary.
-- Runs in one transaction: if any line fails, nothing changes.

BEGIN;

-- Remainder rules no longer exist (leftover stays in the salary account).
DELETE FROM split_rules WHERE kind = 'remainder';

ALTER TABLE split_rules DROP CONSTRAINT split_rules_kind_check;
ALTER TABLE split_rules ADD CONSTRAINT split_rules_kind_check
    CHECK (kind IN ('fixed', 'percent'));

ALTER TABLE split_rules
    ADD COLUMN priority SMALLINT NOT NULL DEFAULT 10
    CHECK (priority BETWEEN 1 AND 10);

-- One rule per destination. NULLs do not clash, so this works for both columns.
-- If this fails, you have two rules on the same destination: delete one and re-run.
CREATE UNIQUE INDEX split_rules_one_per_wallet ON split_rules (wallet_id);
CREATE UNIQUE INDEX split_rules_one_per_beneficiary ON split_rules (beneficiary_id);

COMMIT;
