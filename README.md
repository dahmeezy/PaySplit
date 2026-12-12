# PaySplit API

### Your salary, split the moment it lands.

**PaySplit routes a user's incoming salary into savings and payments to other people, automatically, every pay cycle, using rules the user sets.** This repository is the backend: a secure, documented REST API and the engine behind it, built to be consumed by separate web and mobile apps.

**Money is handled like money.** Every movement is a double-entry ledger record, amounts are whole kobo, a salary can never be split twice and a beneficiary can never be paid twice.

[![Live API](https://img.shields.io/badge/live-paysplitapp.up.railway.app-2ea44f)](https://paysplitapp.up.railway.app/docs)
[![Demo video](https://img.shields.io/badge/demo-watch%20on%20YouTube-FF0000?logo=youtube&logoColor=white)](https://youtu.be/SoppuE4Dhik)
[![Payments: Paystack](https://img.shields.io/badge/payments-Paystack%20test%20mode-0BA4DB)](#how-paystack-is-used)
[![KYC: Dojah](https://img.shields.io/badge/KYC-Dojah%20sandbox-6C3BD1)](#how-verification-kyc-works)
[![Email: Mailtrap](https://img.shields.io/badge/email-Mailtrap%20sandbox-22D172)](#notifications-and-emails)
[![Tests](https://img.shields.io/badge/tests-81%20passing-2ea44f)](#tests)

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![uv](https://img.shields.io/badge/uv-DE5FE9?logo=uv&logoColor=white)
![Railway](https://img.shields.io/badge/Railway-0B0D0E?logo=railway&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

**[Demo video](https://youtu.be/SoppuE4Dhik)** · **[What it is](#what-it-is)** · **[Try it](#try-it)** · **[Paystack](#how-paystack-is-used)** · **[KYC](#how-verification-kyc-works)** · **[How it works](#how-it-works)** · **[Money safety](#how-the-money-stays-correct)** · **[Endpoints](#endpoints)** · **[Run it](#run-it-locally)** · **[Known gaps](#known-gaps)**

---

## Latest

- **2026-12-12** Demo video of the key flows working end to end: [youtu.be/SoppuE4Dhik](https://youtu.be/SoppuE4Dhik).
- **2026-12-11** Live on Railway at [paysplitapp.up.railway.app](https://paysplitapp.up.railway.app/docs), with migrations applied automatically on every deploy.
- **2026-12-11** Paystack transfers to beneficiaries, with idempotent references, webhook handling and automatic refunds on failure.
- **2026-12-11** Email and in-app notifications for completed splits, failed transfers, verification results and password resets.
- **2026-12-11** OpenAPI specification, a Postman collection that runs the whole flow, and a [tool-choice write-up](docs/tool-choice.md).

## What it is

1. **A salary collection account.** Each user gets their own account. A salary paid into it arrives as a signed Paystack event.
2. **Rules the user controls.** Send a fixed amount or a percentage to a savings wallet or to a person (a beneficiary). Rules run by priority.
3. **Automatic splitting.** When salary lands, it is split straight away. If it arrives before the user has rules, an hourly scheduler or the user's **Run now** picks it up later.
4. **Real payouts.** Savings move inside PaySplit's ledger; money for people goes out as a Paystack transfer.
5. **A record you can trust.** Balances, history, receipts and CSV statements all come from the same ledger, so they always agree.

Nobody can send money to other people until their identity is verified (NIN or BVN plus a selfie, through Dojah). Unverified users can still save, up to a lower limit.

## Try it

The API is live. The quickest way in is the interactive documentation or the Postman collection.

| Where | What you get |
| ----- | ------------ |
| [`/docs`](https://paysplitapp.up.railway.app/docs) | Swagger UI: every endpoint, its inputs and outputs, and a **Try it out** button |
| [`/health`](https://paysplitapp.up.railway.app/health) | `{"status": "ok", "database": "connected"}` when the API and database are up |
| [`docs/openapi.json`](docs/openapi.json) | The OpenAPI 3.1 specification, for generating clients |
| [`docs/PaySplit.postman_collection.json`](docs/PaySplit.postman_collection.json) | 28 requests in 9 folders that run the full flow in order |

**Postman in three steps.** Import the collection. In the collection's **Variables**, set `paystackSecret` to your Paystack **test** secret key (it only signs the simulated Paystack events) and `email` to a new address. Then run the folders from top to bottom: each request saves the token and ids the next one needs.

**The flow it walks through:** sign up and log in, verify identity with the Dojah sandbox test NIN `70123456789`, create a salary account, a savings wallet and a beneficiary, add two rules, preview the split, receive a 100,000 naira salary, watch it split automatically, complete the transfer, then check balances, history, a receipt, a CSV statement and the notifications.

## How Paystack is used

| Paystack feature | What it does in PaySplit | Code |
| ---------------- | ------------------------ | ---- |
| Webhook signatures (HMAC-SHA512) | Every event is checked against `x-paystack-signature` before anything happens; a bad signature gets 401 | [`app/modules/salary/service.py`](app/modules/salary/service.py) |
| `charge.success` event | A salary paid into a user's collection account. Recorded once per Paystack reference, then split | [`app/modules/salary/router.py`](app/modules/salary/router.py) |
| Transfer recipients and `POST /transfer` | Pays a beneficiary. Our reference is sent as Paystack's idempotency key | [`app/payments/paystack.py`](app/payments/paystack.py) |
| `GET /transfer/verify/{reference}` | When a transfer's outcome is unknown (timeout), we ask Paystack instead of sending again | [`app/modules/transfers/service.py`](app/modules/transfers/service.py) |
| `transfer.success` / `transfer.failed` / `transfer.reversed` | Finish a transfer exactly once; a failure is refunded to the salary account | [`app/modules/transfers/service.py`](app/modules/transfers/service.py) |

All calls to Paystack go through one adapter, [`app/payments/paystack.py`](app/payments/paystack.py), which turns Paystack's answers into PaySplit's own states.

## How verification (KYC) works

| Step | What happens | Code |
| ---- | ------------ | ---- |
| `POST /kyc/verify` | Takes `nin` or `bvn`, the 11-digit number and a selfie. One Dojah request looks up the identity and matches the selfie to the ID photo | [`app/kyc/dojah.py`](app/kyc/dojah.py) |
| Result | `approved` only if the identity exists **and** the face matches. Otherwise `rejected` with a reason, or `error` (provider down, nothing changes) | [`app/kyc/dojah.py`](app/kyc/dojah.py) |
| Storage | Only the last 4 digits of the number are kept. The number and the selfie are never stored or logged | [`app/modules/kyc/service.py`](app/modules/kyc/service.py) |
| Limits until approved | Rules that pay people are skipped (`kyc_required`) and transfers wait. Savings are capped at `UNVERIFIED_SPLIT_LIMIT` per split (default 50,000 naira); rules over it are skipped (`limit_exceeded`) | [`app/modules/splits/service.py`](app/modules/splits/service.py) |

Sandbox test numbers: NIN `70123456789`, BVN `22222222222`. Any other number is rejected.

## Notifications and emails

| Event | In-app (`GET /notifications`) | Email |
| ----- | :---: | :---: |
| A split completed | yes | yes |
| A transfer failed (and was refunded) | yes | yes |
| Verification result (approved or rejected) | yes | yes |
| Password reset requested | no (the token must never be stored) | yes |

Emails go to the **Mailtrap email sandbox**, so no real person is ever emailed. The deployed app uses Mailtrap's HTTPS API, because Railway blocks outgoing SMTP on its free plans; locally, SMTP works too. Emails are sent only after the money transaction has been saved, and a failed email is logged and never undoes a payment. Code: [`app/notifications/email.py`](app/notifications/email.py), [`app/modules/notifications/service.py`](app/modules/notifications/service.py).

## How it works

```mermaid
flowchart LR
    subgraph Clients
        W[Web / mobile app]
        PM[Postman]
    end
    subgraph Providers
        PS[Paystack<br/>test mode]
        DJ[Dojah<br/>sandbox]
        MT[Mailtrap<br/>sandbox]
    end
    GH[GitHub Actions<br/>hourly cron]

    subgraph Railway
        API[PaySplit API<br/>FastAPI]
        ENG[Split engine<br/>pure function]
        LED[Ledger service<br/>double-entry]
        DB[(PostgreSQL)]
    end

    W -- Bearer token --> API
    PM --> API
    PS -- signed webhooks --> API
    API -- transfers, verify --> PS
    API -- NIN/BVN + selfie --> DJ
    API -- emails --> MT
    GH -- X-Scheduler-Token --> API
    API --> ENG
    API --> LED --> DB
    API --> DB
```

- **Salary arrives.** Paystack's signed `charge.success` reaches `/webhooks/paystack`. The pay-in is saved in its own transaction first, so salary is never lost, then the split runs.
- **The engine decides, the ledger moves.** The split engine works out what each rule gets, with no database or network access. The ledger service then posts each movement as balanced entries: savings go straight to the wallet; money for people waits in a "payouts in transit" account.
- **Payouts go out after the split is saved.** Each payout becomes one Paystack transfer. Success moves the money out of transit; failure refunds it to the salary account and emails the user.
- **The scheduler catches up.** Every hour GitHub Actions calls a token-protected endpoint that splits salaries still waiting, sends transfers that were held (for example, until KYC), and checks transfers stuck without an answer.

### How a split is decided

- Each rule sends a **fixed amount** or a **percentage** to one wallet or one beneficiary. A wallet or beneficiary can have only one rule.
- Rules run by **priority**, 1 first and 10 last. Equal priorities run in the order the rules were created.
- Percentages are worked out on the **original salary**, rounded down to the kobo, and are given in basis points (1000 = 10%).
- If what is left cannot cover a rule in full, that rule is **skipped** (`insufficient_funds`) and the next rule still runs. Nothing is part-paid.
- Whatever is left stays in the salary account.
- The split's status is `successful` (everything paid), `partially_completed` (some paid, some skipped or failed), `failed` (nothing paid) or `pending` (waiting for a transfer).

Example: a 100,000 naira salary with "20,000 to Mum (priority 1)" and "10% to Savings (priority 2)" sends 20,000 to Mum, 10,000 to Savings, and leaves 70,000 in the salary account.

## How the money stays correct

| Guarantee | How it is enforced |
| --------- | ------------------ |
| Nothing is lost or created | Every ledger transaction's entries must add up to zero, checked before anything is written ([`app/ledger/service.py`](app/ledger/service.py)) |
| No rounding errors | All money is integer kobo; percentages are integer basis points, rounded down |
| A full audit trail | Ledger rows are append-only: a database trigger refuses any update or delete ([`migrations/002_ledger.sql`](migrations/002_ledger.sql)) |
| Balances always reconcile | Balances are never stored; they are the sum of ledger entries |
| No negative balances | Accounts are locked during posting and checked so they cannot go below zero |
| A pay-in is recorded once | The Paystack reference is a unique ledger reference |
| A salary is split once | `split_runs.pay_in_id` is `UNIQUE`, and the salary account is locked while a split runs |
| A beneficiary is paid once | One transfer per split line (`UNIQUE`), one fixed Paystack reference, marked `processing` before Paystack is called, outcomes checked rather than resent, and webhooks finish a transfer only once |
| History survives edits | Each split line keeps a copy of its rule |

## Endpoints

Every endpoint except `/health`, signup, login, the password endpoints and the Paystack webhook needs `Authorization: Bearer <token>` from `POST /auth/login`. Every query is limited to the logged-in user's own data.

| Method | Path | What it does |
| ------ | ---- | ------------ |
| GET | `/health` | 200 when the API and database are up, 503 when the database is unreachable |
| POST | `/auth/signup` | Create an account |
| POST | `/auth/login` | Get an access token |
| GET | `/auth/me` | The logged-in user |
| POST | `/auth/forgot-password` | Emails a reset token (30 minutes, single use). Same answer whether or not the email is registered |
| POST | `/auth/reset-password` | Set a new password with a reset token |
| GET | `/kyc` | My verification status, next step and limits |
| POST | `/kyc/verify` | Verify my NIN or BVN with a selfie (Dojah) |
| POST, GET | `/salary-account` | Create (or return) my salary account; its number and balance |
| POST, GET | `/wallets` | Create or list savings wallets, with balances |
| GET, PUT, DELETE | `/wallets/{id}` | One wallet |
| POST, GET | `/beneficiaries` | Create or list beneficiaries (account numbers masked) |
| GET, PUT, DELETE | `/beneficiaries/{id}` | One beneficiary |
| POST, GET | `/rules` | Create or list split rules, in run order |
| GET, PUT, DELETE | `/rules/{id}` | One rule |
| GET | `/rules/preview?income=` | How a salary would be split, without moving money |
| POST | `/webhooks/paystack` | Paystack events. No login, but the signature must be valid |
| POST | `/splits/run-now` | Split the oldest salary still waiting (or a given `pay_in_id`) |
| GET | `/splits`, `/splits/{id}` | My splits, and one split with each rule's result |
| GET | `/transfers` | My payouts to beneficiaries and their status |
| GET | `/balances` | Salary account, wallets and payouts in progress |
| GET | `/transactions` | History, newest first. `page`, `page_size` (max 100), `type` |
| GET | `/transactions/{reference}/receipt` | Receipt for one transaction |
| GET | `/statements.csv?start=&end=` | CSV statement for a date range, with a net-change total |
| GET | `/notifications` | My notifications, newest first |
| POST | `/splits/scheduler/run` | The hourly job. Needs the `X-Scheduler-Token` header |

Full request and response shapes: [`/docs`](https://paysplitapp.up.railway.app/docs) or [`docs/openapi.json`](docs/openapi.json).

### Repository layout

| Path | What is there |
| ---- | ------------- |
| [`app/main.py`](app/main.py) | The FastAPI app and its routers |
| [`app/engine/split.py`](app/engine/split.py) | The split engine: a pure function, no database or HTTP |
| [`app/ledger/service.py`](app/ledger/service.py) | The only code that writes money rows (double-entry, append-only, idempotent) |
| [`app/payments/paystack.py`](app/payments/paystack.py) | The only code that calls Paystack |
| [`app/kyc/dojah.py`](app/kyc/dojah.py) | The only code that calls Dojah |
| [`app/notifications/email.py`](app/notifications/email.py) | The only code that sends email |
| [`app/modules/`](app/modules) | One folder per feature: auth, kyc, salary, wallets, beneficiaries, rules, splits, transfers, transactions, notifications |
| [`app/core/`](app/core) | Settings, database connection, password hashing and login tokens |
| [`migrations/`](migrations) | Plain SQL, numbered, applied in order |
| [`scripts/`](scripts) | `migrate.py`, signed test events (`send_test_payin.py`, `send_test_transfer_event.py`), and the OpenAPI and Postman generators |
| [`tests/`](tests) | pytest: engine, ledger, pay-ins, splits, transfers, KYC, emails, password reset |
| [`docs/`](docs) | OpenAPI spec, Postman collection, [tool choice](docs/tool-choice.md) |
| [`.github/workflows/`](.github/workflows) | The hourly scheduler and the commit-authorship check |

## Run it locally

You need Python 3.14, [uv](https://docs.astral.sh/uv/) and PostgreSQL 16 or newer.

```bash
# 1. Install dependencies
uv sync

# 2. Settings: copy the example and fill in your own values
cp .env.example .env            # Windows PowerShell: copy .env.example .env

# 3. Create the tables on an empty database (applies migrations/ in order)
uv run python scripts/migrate.py

# 4. Start the API at http://127.0.0.1:8000 (docs at /docs)
uv run python -m fastapi dev app/main.py

# 5. Send a signed test salary to a salary account (in a second terminal)
uv run python scripts/send_test_payin.py ACCOUNT_NUMBER 10000000

# 6. Finish a waiting transfer, as Paystack would (simulated mode)
uv run python scripts/send_test_transfer_event.py TRANSFER_REFERENCE success
```

**Settings** (`.env`; never commit it)

| Key | What it is for |
| --- | -------------- |
| `DATABASE_URL` | PostgreSQL connection string. Required |
| `SECRET_KEY` | Signs login tokens. Required; use a long random value |
| `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | Token algorithm (default `HS256`) and lifetime (default 60) |
| `PAYSTACK_SECRET_KEY` | Paystack **test** secret key. Also checks webhook signatures |
| `PAYSTACK_TRANSFERS_SIMULATED` | `true`: transfers wait for a signed webhook instead of calling Paystack (see Known gaps) |
| `DOJAH_APP_ID`, `DOJAH_SECRET_KEY`, `DOJAH_BASE_URL` | Dojah sandbox keys; URL defaults to `https://sandbox.dojah.io` |
| `UNVERIFIED_SPLIT_LIMIT` | Most an unverified user's split can save, in kobo (default 5000000) |
| `MAILTRAP_API_TOKEN`, `MAILTRAP_INBOX_ID` | Mailtrap sandbox HTTPS API. When set, emails use it |
| `MAILTRAP_SMTP_USER`, `MAILTRAP_SMTP_PASSWORD` | Mailtrap sandbox SMTP, used when no API token is set |
| `EMAIL_FROM` | Sender address (default `PaySplit <no-reply@paysplit.test>`) |
| `SCHEDULER_TOKEN` | Secret the hourly job must send. Empty turns the scheduler endpoint off |
| `DEBUG` | `true` only on your own machine: also logs password reset tokens |

A missing provider key never crashes the API: verification returns a clear error, emails are skipped and logged, and the scheduler endpoint answers 503.

**Deploying.** The live API runs on Railway: PostgreSQL plus one service built from this repository, with `python scripts/migrate.py` as the pre-deploy command, `python -m fastapi run app/main.py --host 0.0.0.0 --port $PORT` as the start command and `/health` as the health check. The hourly scheduler is [`.github/workflows/scheduler.yml`](.github/workflows/scheduler.yml), which needs the repository secrets `PAYSPLIT_URL` and `SCHEDULER_TOKEN`.

## Tests

```bash
uv run pytest
```

81 tests cover the split engine's rules and statuses, the ledger's guarantees, signed pay-ins and duplicates, split execution and double-run protection, every transfer path (success, failure and refund, timeouts, duplicate references, unverified users, webhooks), KYC results and limits, history and statements, the scheduler, emails and password reset. Database tests need `DATABASE_URL` pointing at a migrated database, and roll back everything they write. Paystack, Dojah and email are replaced with fakes in tests, so the suite never calls a real provider.

## Known gaps

Honest notes on what the sandboxes could not do, and what was left out:

- [ ] **Real Paystack virtual accounts.** Paystack answered "Dedicated NUBAN is not available for your business" for our test business, so each salary account is an internal ledger account with a generated number. Pay-ins use the same signed `charge.success` webhook a real virtual account would send.
- [ ] **Successful real test transfers.** Our Paystack test business has no balance and recipient creation is refused, so real calls fail and are refunded (which shows the failure path). The live demo uses `PAYSTACK_TRANSFERS_SIMULATED=true` and a signed `transfer.success` event to show the success path.
- [ ] **A failed selfie in the demo.** Dojah's sandbox matches any selfie, so only a wrong ID number can be shown being rejected. A failed match is rejected in code and covered by tests.
- [ ] **Video liveness.** Liveness is Dojah's selfie-to-ID face match, not a separate video check.
- [ ] **Pausing rules.** Every saved rule is active; rules cannot be paused or resumed yet.
- [ ] **Savings through Paystack.** Money moved to savings wallets stays in PaySplit's ledger rather than a separate Paystack balance.

## Security

Every query on user data is filtered by the logged-in user. Webhooks are signature-checked, the scheduler needs its own secret, inputs are validated, account numbers are masked in responses, passwords are hashed with Argon2, reset tokens and BVN/NIN are never stored in plain text, and tokens, passwords, ID numbers and account numbers are never logged. Secrets live only in environment variables; `.env` is ignored by Git. To report a vulnerability, contact the author privately rather than opening a public issue.

## Copyright

© 2026 dahmeezy. All rights reserved. This code is published for review as part of the Talent Nation backend assessment. No permission is granted to copy, modify or redistribute it without the author's written consent.

---

Built by [dahmeezy](https://github.com/dahmeezy) for the Talent Nation PaySplit assessment.
