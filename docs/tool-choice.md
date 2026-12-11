# Tool choice

What PaySplit is built with, and why. Every tool and sandbox here is free.

## Language and framework

| Tool | Why |
| ---- | --- |
| **Python 3.14** | The language I know best, so I could spend the three days on correctness rather than syntax. |
| **FastAPI** | Validates every request body from type hints (Pydantic), and generates the OpenAPI specification and the `/docs` page from the code, so the documentation cannot drift from the API. |
| **uv** | Installs dependencies quickly and pins exact versions in `uv.lock`, so the deployed build matches the laptop. |
| **pytest** | Simple tests for the split engine, ledger, pay-ins, transfers, KYC and emails. Database tests roll back everything they write. |

## Data

| Tool | Why |
| ---- | --- |
| **PostgreSQL** | Real transactions, row locks and constraints. Money rules are enforced in the database as well as in code: unique references stop double posting, `UNIQUE(pay_in_id)` stops a salary being split twice, a trigger makes ledger rows append-only. |
| **psycopg 3, raw SQL (no ORM)** | Every money query is visible and reviewable. All values are passed as `%s` parameters, never formatted into SQL. |
| **Plain SQL migrations** | Numbered files in `migrations/`, readable by anyone. `scripts/migrate.py` applies the missing ones on deploy and records them in `schema_migrations`. |
| **Double-entry ledger** | Every movement is a set of entries that add up to zero, and balances are always computed from entries, never stored. Amounts are integer kobo, so there is no floating-point rounding. |

## Providers (sandboxes)

| Need | Tool | Why |
| ---- | ---- | --- |
| Payments | **Paystack (test mode)** | Nigerian, free test mode, webhooks signed with HMAC-SHA512, a transfer API with references that act as idempotency keys. |
| KYC | **Dojah (sandbox)** | Nigerian NIN/BVN lookup plus a selfie-to-ID face match in one request, with published test numbers. |
| Email | **Mailtrap (email sandbox)** | Catches every email in a test inbox, so no real person is emailed. SMTP locally; its HTTPS API on Railway, which blocks outgoing SMTP on free plans. |
| Hosting | **Railway** | Deploys straight from GitHub, includes PostgreSQL, runs the migration script before each deploy and checks `/health` before switching traffic. |
| Scheduler | **GitHub Actions (cron)** | Free, and calls the protected `POST /splits/scheduler/run` endpoint every hour. No extra server or queue to run. |
| API testing | **Postman** | `docs/PaySplit.postman_collection.json` runs the whole flow in order and signs the simulated Paystack webhooks itself. |

## What the sandboxes could not do

Being honest about these mattered more than hiding them:

- **Paystack dedicated virtual accounts** are not enabled for our test business ("Dedicated NUBAN is not available for your business"). Each user's salary account is therefore an internal ledger account with a generated account number. Pay-ins arrive through the same signed `charge.success` webhook a real virtual account would send; `scripts/send_test_payin.py` and the Postman collection sign them exactly as Paystack does.
- **Paystack test transfers** cannot succeed for our test business: its balance is zero and recipient creation is refused. With real calls, transfers fail and are refunded, which demonstrates the failure path. `PAYSTACK_TRANSFERS_SIMULATED=true` (used on the live demo) keeps transfers in `processing` until a signed `transfer.success` or `transfer.failed` webhook arrives.
- **Dojah's sandbox** reports a selfie match for any image, so only a wrong ID number can be shown being rejected. The code rejects a failed match, which unit tests cover.

## What I chose not to use

- **No ORM**: raw SQL keeps the money logic explicit.
- **No Docker, queues or background workers**: Railway builds the app directly, and the hourly cron plus idempotent jobs cover retries. Fewer moving parts to get wrong in three days.
- **No paid tools or plans** of any kind.
