# PaySplit API

Backend for PaySplit, a fintech app that automatically splits a user's
incoming salary into savings and transfers to other people, based on rules
the user defines. Built as the Talent Nation backend assessment.

## Live API

- **Base URL:** https://api-production-a2bd3dac.up.railway.app
- **Interactive docs:** https://api-production-a2bd3dac.up.railway.app/docs
- **OpenAPI specification:** [`docs/openapi.json`](docs/openapi.json)
- **Postman collection:** [`docs/PaySplit.postman_collection.json`](docs/PaySplit.postman_collection.json).
  Import it, set the `paystackSecret` collection variable to your Paystack
  **test** secret key (used only to sign the simulated webhooks), then run the
  folders top to bottom.
- **Tool choice:** [`docs/tool-choice.md`](docs/tool-choice.md)

## Approach

- **Ledger first.** Every money movement is a double-entry ledger
  transaction whose entries add up to zero, posted only by
  `app/ledger/service.py`. Ledger rows are append-only (a database trigger
  refuses updates and deletes), every transaction has a unique reference so
  a retry cannot post twice, and balances are always computed from entries.
  Amounts are integer kobo, so nothing is lost to rounding.
- **A pure split engine.** `app/engine/split.py` takes the income and the
  rules and returns what each rule gets, with no database or HTTP. Rules run
  by priority; percentages use the original salary, rounded down; a rule
  that cannot be afforded is skipped with a reason and the next one runs.
- **Idempotent at every edge.** A pay-in is recorded once per Paystack
  reference, a salary can be split once (`UNIQUE(pay_in_id)`), a split line
  creates one transfer with one Paystack reference, and webhooks finish a
  transfer exactly once.
- **Providers behind adapters.** Paystack, Dojah and Mailtrap are each
  called from one module that turns their answers into PaySplit's own terms.
- **Security.** Every query on user data filters by the logged-in user,
  webhooks are signature-checked, the scheduler needs a secret token, inputs
  are validated, account numbers are masked, and BVN/NIN, tokens and
  passwords are never stored in plain text or logged.

## Tech stack

- Python 3.14+, FastAPI, PostgreSQL via psycopg (raw SQL), uv, pytest
- Sandboxes: Paystack (payments), Dojah (KYC), Mailtrap (email)
- Hosting: Railway; scheduler: GitHub Actions cron

## Setup

### 1. Prerequisites

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- A running PostgreSQL database (local or hosted)

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure environment variables

Copy the example file and fill in your own values:

```bash
# Windows (PowerShell)
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

| Variable       | Description                                   |
| -------------- | --------------------------------------------- |
| `DATABASE_URL` | PostgreSQL connection string for your database |
| `SECRET_KEY`   | Secret used to sign login tokens (required) |
| `ALGORITHM`    | JWT signing algorithm (default `HS256`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Login token lifetime in minutes (default 60) |
| `PAYSTACK_SECRET_KEY` | Paystack **test** secret key (`sk_test_...`). Also checks webhook signatures |
| `DOJAH_APP_ID`, `DOJAH_SECRET_KEY` | Dojah **sandbox** keys (Dojah dashboard > Developers > Configuration) |
| `DOJAH_BASE_URL` | Default `https://sandbox.dojah.io` |
| `UNVERIFIED_SPLIT_LIMIT` | Most a split can allocate (kobo) before KYC is approved. Default 5000000 (50,000 naira) |
| `SCHEDULER_TOKEN` | Long random secret for `POST /splits/scheduler/run`. Empty = scheduler off |
| `PAYSTACK_TRANSFERS_SIMULATED` | `true` = do not call Paystack for transfers; finish them with `scripts/send_test_transfer_event.py`. Default `false` |
| `MAILTRAP_SMTP_USER`, `MAILTRAP_SMTP_PASSWORD` | Mailtrap **email sandbox** SMTP credentials (Sandboxes > your sandbox > Integration > SMTP). Empty = emails skipped |
| `MAILTRAP_SMTP_HOST`, `MAILTRAP_SMTP_PORT` | Default `sandbox.smtp.mailtrap.io` and `2525` |
| `EMAIL_FROM` | Default `PaySplit <no-reply@paysplit.test>` |
| `MAILTRAP_API_TOKEN`, `MAILTRAP_INBOX_ID` | Mailtrap sandbox **HTTPS API** (Settings > API Tokens; the inbox ID is the number in the sandbox URL). When set, used instead of SMTP. Needed on Railway |
| `DEBUG`        | Set to `true` only locally: also logs password reset tokens. Never on a deployed app |

`.env` is ignored by Git. Never commit real credentials.

### 4. Create the database tables

On a new, empty database, run:

```bash
uv run python scripts/migrate.py
```

It applies the files in `migrations/` in number order and records each one,
so running it again only applies new files (Railway runs it before every
deploy). You can also run the files by hand in pgAdmin, in number order; in
that case do not use the script on that database afterwards.

### 5. Run the server

```bash
uv run python -m fastapi dev app/main.py
```

The API runs at `http://127.0.0.1:8000`. Interactive docs are at
`http://127.0.0.1:8000/docs`.

## Endpoints

All endpoints except `/health` and the auth signup, login and password
endpoints need a `Bearer` token from `/auth/login`. Money is always in kobo
(integers). Percentages are in basis points (100 = 1%).

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/health` | 200 if the server and database are up, 503 if the database is unreachable |
| POST | `/auth/signup` | Create an account |
| POST | `/auth/login` | Get an access token |
| GET | `/auth/me` | The logged-in user |
| POST | `/auth/forgot-password` | Emails a reset token (valid 30 minutes, single use). Same answer whether or not the email is registered |
| POST | `/auth/reset-password` | Set a new password with a reset token |
| POST, GET | `/wallets` | Create or list wallets (with balances) |
| GET, PUT, DELETE | `/wallets/{id}` | One wallet |
| POST, GET | `/beneficiaries` | Create or list beneficiaries (account numbers masked) |
| GET, PUT, DELETE | `/beneficiaries/{id}` | One beneficiary |
| POST, GET | `/rules` | Create or list split rules (listed in run order) |
| GET, PUT, DELETE | `/rules/{id}` | One split rule |
| GET | `/rules/preview?income=` | Show how a salary would be split, without moving money |
| POST | `/salary-account` | Create my salary account (returns the existing one if already created) |
| GET | `/salary-account` | My salary account number and balance |
| POST | `/webhooks/paystack` | Paystack events. No login, but the `x-paystack-signature` must be valid |
| POST | `/splits/run-now` | Split the oldest salary not yet split (or a given `pay_in_id`) |
| GET | `/splits` | My split runs, newest first |
| GET | `/splits/{id}` | One split run with each rule's result |
| POST | `/splits/scheduler/run` | Scheduled job (cron only). Needs the `X-Scheduler-Token` header |
| GET | `/kyc` | My verification status, next step and limits |
| GET | `/balances` | Salary account, wallets, and payouts still in progress |
| GET | `/transactions` | History, newest first. `page`, `page_size` (max 100), `type` (`salary_received`, `split_allocation` or `transfer_refund`) |
| GET | `/transactions/{reference}/receipt` | Receipt for one transaction |
| GET | `/statements.csv?start=&end=` | CSV statement for a date range, with a net-change total |
| POST | `/kyc/verify` | Verify my BVN or NIN with a selfie (Dojah) |
| GET | `/transfers` | My payouts to beneficiaries and their status |
| GET | `/notifications` | My notifications (also sent by email), newest first |

## Salary pay-in

Each user gets one salary account, kept in the ledger. Salary arrives as a
Paystack `charge.success` webhook. The webhook:

1. Rejects the request (401) unless the `x-paystack-signature` header is a
   valid HMAC-SHA512 of the body made with `PAYSTACK_SECRET_KEY`.
2. Finds the user by the receiving account number.
3. Records the pay-in in the ledger, using the Paystack reference as the
   ledger reference. The same event sent twice is recorded once.

To send a test pay-in (the server must be running):

```bash
uv run python scripts/send_test_payin.py ACCOUNT_NUMBER AMOUNT_IN_KOBO [REFERENCE]
```

## Split execution

- When a pay-in arrives and the user has rules, it is split automatically.
  If the user has no rules yet, the salary waits and `POST /splits/run-now`
  splits it later. Runs record whether they were `automatic` or `manual`.
- Each pay-in can be split only once. The database enforces this with a
  unique `pay_in_id` on `split_runs`, and the salary account row is locked
  while a run is in progress.
- Money moves only through the ledger, in one database transaction per run:
  - wallet rules move money from the salary account to the wallet
    (line status `successful`);
  - beneficiary rules move money to a "payouts in transit" account (line
    status `pending`) until the transfer to the beneficiary finishes.
- Each line keeps a copy of its rule, so history stays correct if the rule
  is later edited or deleted.

## Transfers to beneficiaries (Paystack)

After a split commits, each beneficiary line becomes one transfer, sent with
Paystack's transfer API (`app/payments/paystack.py` is the only code that
calls it). A transfer is `queued`, then `processing`, then `successful` or
`failed`. A beneficiary is never paid twice:

1. One split line can create only one transfer (unique in the database), with
   one fixed reference. Paystack refuses a second transfer with the same
   reference, so it works as the idempotency key.
2. A transfer is marked `processing` (and committed) before Paystack is
   called, and only `queued` transfers are ever sent.
3. If Paystack times out or errors, the result is unknown, so the transfer is
   not sent again. The scheduler later asks Paystack (verify by reference) and
   only re-queues it if Paystack has never seen that reference.
4. Paystack's `transfer.success`, `transfer.failed` and `transfer.reversed`
   webhooks (signature checked) finish a transfer exactly once.

Money: the split moved the amount into "payouts in transit". On success it
leaves to the beneficiary; on failure it is refunded to the salary account
and the user gets a "transfer failed" email. Transfers wait in `queued` while
the user's KYC is not approved.

**Sandbox limits.** Our Paystack test business has a balance of 0 and Paystack
refuses to create transfer recipients ("Sorry, we can't make the transfer to
this recipient at the moment"), even for accounts that resolve. With real
calls, transfers therefore fail and are refunded, which shows the failure
path. To show the success path, set `PAYSTACK_TRANSFERS_SIMULATED=true`:
transfers then wait in `processing` and you play Paystack's webhook:

```bash
uv run python scripts/send_test_transfer_event.py REFERENCE success   # or failed
```

## Notifications and emails

A completed split, a failed transfer and a verification result each create a
notification (`GET /notifications`) and an email, sent over SMTP to the
Mailtrap email sandbox (`app/notifications/email.py`), through Mailtrap's
HTTPS API when `MAILTRAP_API_TOKEN` and `MAILTRAP_INBOX_ID` are set, otherwise
over SMTP. The deployed app uses the API because Railway blocks outgoing SMTP
on its free plans. Notifications are sent
after the money transaction commits, and a failed email is logged and never
undoes or blocks a payment.

## Verification (KYC) and limits

`POST /kyc/verify` takes `id_type` (`bvn` or `nin`), the 11-digit number and a
selfie (base64 JPEG). One Dojah request checks the identity and matches the
selfie to the ID photo. The user becomes `approved` only if both pass. Only
the last 4 digits of the BVN/NIN are stored; the number and selfie are never
logged. All Dojah code lives in `app/kyc/dojah.py`, which returns PaySplit's
own result (`approved`, `rejected` or `error`).

Until a user is approved (enforced in the backend, for splits and previews):

- beneficiary rules are skipped with reason `kyc_required` (no payouts);
- a split can put at most `UNVERIFIED_SPLIT_LIMIT` into wallets; rules that
  would go over it are skipped with reason `limit_exceeded`.

Sandbox test numbers: NIN `70123456789`, BVN `22222222222`. Any other number
is rejected.

## History, balances and statements

All of these read the ledger directly, so balances, history, receipts and
statements always agree. Balances are never stored; they are the sum of
ledger entries.

## Scheduler

`.github/workflows/scheduler.yml` calls `POST /splits/scheduler/run` every
hour. It splits any salary pay-in still waiting, for example one that arrived
before the user had rules, so a missed run is picked up on the next one. It is
safe to run any number of times, because a pay-in can only be split once.
It also sends transfers still queued and checks transfers stuck in
`processing` with Paystack.
Set the repository secrets `PAYSPLIT_URL` and `SCHEDULER_TOKEN` on GitHub.

## How the split works

- Each rule sends a **fixed amount** or a **percentage** to one wallet or
  beneficiary. A wallet or beneficiary can have only one rule.
- Rules run by **priority** (1 first, 10 last). Equal priorities run in the
  order the rules were created.
- Percentages are always worked out on the **original salary**, rounded down
  to the nearest kobo.
- If the money left cannot cover a rule in full, that rule is **skipped**
  (`insufficient_funds`) and the next rule still runs. Nothing is part-paid.
- Whatever is left stays in the salary account.
- The split status is `successful` (all rules paid), `partially_completed`
  (some paid, some skipped or failed), `failed` (nothing paid) or `pending`
  (waiting on a transfer).

## Project structure

```
app/
  main.py              # app entry point and router registration
  core/                # config, database connection, password hashing and JWT
  engine/split.py      # the split engine: pure function, no database or HTTP
  ledger/service.py    # the only code that writes money rows (double-entry)
  kyc/dojah.py         # the only code that talks to Dojah
  payments/paystack.py # the only code that calls the Paystack API
  notifications/email.py  # the only code that sends email
  modules/             # one folder per feature: auth, wallets, beneficiaries, rules, salary,
                       # splits, kyc, transactions, transfers, notifications
migrations/            # plain SQL files, run in order
scripts/               # migrate.py, signed test events (send_test_payin.py,
                       # send_test_transfer_event.py), export_openapi.py,
                       # build_postman_collection.py
docs/                  # openapi.json, Postman collection, tool-choice.md
tests/                 # pytest for the engine, ledger, pay-ins, splits, KYC, transfers and emails
```

## Running tests

```bash
uv run pytest
```

The ledger tests need `DATABASE_URL` to point at a database with the
migrations applied. They roll back everything they write.

## Known gaps

- Split rules cannot be paused or resumed yet. Every saved rule is active.
- Salary accounts are not real Paystack virtual accounts. Paystack replied
  "Dedicated NUBAN is not available for your business" for our test account,
  so the account number is generated by PaySplit and pay-ins are simulated
  with `scripts/send_test_payin.py`, which signs events exactly as Paystack
  does. Real Paystack events would use the same webhook unchanged.
- Dojah's sandbox reports a selfie match for any image, so a failed selfie
  cannot be shown in the demo (a wrong ID number is rejected). The code
  rejects `match: false`, which is covered by unit tests.
- Liveness uses Dojah's selfie-to-ID face match in the same request, not a
  separate video liveness check.
- Real Paystack test transfers cannot succeed on our test business (no
  balance, recipients refused), so a successful payout is shown in simulated
  mode with a signed webhook. Moving money into savings wallets happens in the
  PaySplit ledger, not through Paystack.
