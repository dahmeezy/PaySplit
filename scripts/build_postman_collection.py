"""Write docs/PaySplit.postman_collection.json: the main PaySplit flow, in order.

Usage:
    uv run python scripts/build_postman_collection.py
"""
import json
import pathlib

LIVE_URL = "https://api-production-a2bd3dac.up.railway.app"
OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "PaySplit.postman_collection.json"

# Signs a webhook body exactly as Paystack does (HMAC-SHA512 of the raw body).
SIGN = [
    "const secret = pm.collectionVariables.get('paystackSecret');",
    "if (!secret) { throw new Error('Set the collection variable paystackSecret (your Paystack TEST secret key).'); }",
    "const body = pm.variables.replaceIn(pm.request.body.raw);",
    "pm.request.body.update(body);",
    "const signature = CryptoJS.HmacSHA512(body, secret).toString(CryptoJS.enc.Hex);",
    "pm.request.headers.upsert({ key: 'x-paystack-signature', value: signature });",
]


def save(var, expr):
    return [f"if (pm.response.code < 300) {{ pm.collectionVariables.set('{var}', {expr}); }}"]


def req(name, method, path, body=None, auth=True, test=None, prerequest=None, query=None, description=None):
    url = {"raw": "{{baseUrl}}" + path, "host": ["{{baseUrl}}"], "path": [p for p in path.split("?")[0].split("/") if p]}
    if query:
        url["raw"] += "?" + "&".join(f"{k}={v}" for k, v in query)
        url["query"] = [{"key": k, "value": v} for k, v in query]
    request = {"method": method, "url": url, "header": []}
    if description:
        request["description"] = description
    if body is not None:
        request["header"].append({"key": "Content-Type", "value": "application/json"})
        request["body"] = {"mode": "raw", "raw": json.dumps(body, indent=2), "options": {"raw": {"language": "json"}}}
    if not auth:
        request["auth"] = {"type": "noauth"}
    item = {"name": name, "request": request, "event": []}
    if prerequest:
        item["event"].append({"listen": "prerequest", "script": {"type": "text/javascript", "exec": prerequest}})
    if test:
        item["event"].append({"listen": "test", "script": {"type": "text/javascript", "exec": test}})
    return item


def folder(name, items, description=None):
    out = {"name": name, "item": items}
    if description:
        out["description"] = description
    return out


collection = {
    "info": {
        "name": "PaySplit API",
        "description": (
            "Run the folders top to bottom: each request saves the ids the next ones need.\n\n"
            "Before you start: set `paystackSecret` (Collection > Variables) to your Paystack TEST "
            "secret key. It is used only to sign the simulated Paystack webhooks, exactly as Paystack "
            "does. Never commit it.\n\n"
            "Money is in kobo (100 kobo = 1 naira). Percentages are basis points (1000 = 10%)."
        ),
        "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
    },
    "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}]},
    "variable": [
        {"key": "baseUrl", "value": LIVE_URL},
        {"key": "email", "value": "demo@example.com"},
        {"key": "password", "value": "Passw0rd!123"},
        {"key": "paystackSecret", "value": ""},
        {"key": "token", "value": ""},
        {"key": "accountNumber", "value": ""},
        {"key": "walletId", "value": ""},
        {"key": "beneficiaryId", "value": ""},
        {"key": "payInReference", "value": ""},
        {"key": "transferReference", "value": ""},
        {"key": "transactionReference", "value": ""},
    ],
    "item": [
        req("Health", "GET", "/health", auth=False),
        folder("1. Auth", [
            req("Sign up", "POST", "/auth/signup", {"email": "{{email}}", "password": "{{password}}"}, auth=False,
                description="Change the `email` variable to a new address for each fresh run."),
            req("Log in (saves token)", "POST", "/auth/login", {"email": "{{email}}", "password": "{{password}}"},
                auth=False, test=save("token", "pm.response.json().access_token")),
            req("Me", "GET", "/auth/me"),
            req("Forgot password (emails a token)", "POST", "/auth/forgot-password", {"email": "{{email}}"}, auth=False),
            req("Reset password", "POST", "/auth/reset-password",
                {"token": "paste-the-token-from-the-email", "new_password": "N3wPassw0rd!"}, auth=False),
        ]),
        folder("2. Verification (KYC)", [
            req("My KYC status and limits", "GET", "/kyc"),
            req("Verify NIN with selfie (Dojah sandbox)", "POST", "/kyc/verify",
                {"id_type": "nin", "id_number": "70123456789", "selfie_image": "/9j/" + "A" * 200},
                description="Sandbox test NIN 70123456789 (or BVN 22222222222) is approved. Any other number is rejected."),
        ]),
        folder("3. Salary account", [
            req("Create my salary account (saves account number)", "POST", "/salary-account",
                test=save("accountNumber", "pm.response.json().account_number")),
            req("My salary account", "GET", "/salary-account"),
        ]),
        folder("4. Wallets and beneficiaries", [
            req("Create wallet (saves id)", "POST", "/wallets", {"name": "Savings"},
                test=save("walletId", "pm.response.json().id")),
            req("List wallets", "GET", "/wallets"),
            req("Create beneficiary (saves id)", "POST", "/beneficiaries",
                {"name": "Mum", "bank_code": "057", "account_number": "0000000000"},
                test=save("beneficiaryId", "pm.response.json().id")),
            req("List beneficiaries", "GET", "/beneficiaries"),
        ]),
        folder("5. Split rules", [
            req("Rule: 20,000 naira to Mum (priority 1)", "POST", "/rules",
                {"label": "Mum", "kind": "fixed", "value": 2000000, "priority": 1, "beneficiary_id": "{{beneficiaryId}}"}),
            req("Rule: 10% to Savings (priority 2)", "POST", "/rules",
                {"label": "Savings", "kind": "percent", "value": 1000, "priority": 2, "wallet_id": "{{walletId}}"}),
            req("List rules (run order)", "GET", "/rules"),
            req("Preview a 100,000 naira salary", "GET", "/rules/preview", query=[("income", "10000000")]),
        ]),
        folder("6. Salary pay-in (simulated Paystack webhook)", [
            req("Pay-in: 100,000 naira salary arrives", "POST", "/webhooks/paystack",
                {"event": "charge.success", "data": {
                    "reference": "{{payInReference}}", "amount": 10000000, "currency": "NGN",
                    "authorization": {"receiver_bank_account_number": "{{accountNumber}}"}}},
                auth=False,
                prerequest=["pm.collectionVariables.set('payInReference', 'postman-' + Date.now());", *SIGN],
                description="Signed like Paystack's charge.success. The split runs automatically. "
                            "Send the same body twice (same reference) and it is recorded once."),
        ]),
        folder("7. Splits and transfers", [
            req("My splits", "GET", "/splits"),
            req("Run now (splits a salary still waiting)", "POST", "/splits/run-now", {},
                description="409 if no salary is waiting: the pay-in above was already split automatically."),
            req("My transfers (saves latest reference)", "GET", "/transfers",
                test=["if (pm.response.code === 200 && pm.response.json().length) {",
                      "  pm.collectionVariables.set('transferReference', pm.response.json()[0].reference);", "}"]),
            req("Paystack says: transfer succeeded", "POST", "/webhooks/paystack",
                {"event": "transfer.success", "data": {"reference": "{{transferReference}}"}},
                auth=False, prerequest=SIGN,
                description="With PAYSTACK_TRANSFERS_SIMULATED=true, transfers wait in `processing` for this event. "
                            "Use event `transfer.failed` instead to see the refund and the failure email."),
        ]),
        folder("8. Balances, history and statements", [
            req("Balances", "GET", "/balances"),
            req("Transaction history (saves a reference)", "GET", "/transactions",
                query=[("page", "1"), ("page_size", "20")],
                test=["if (pm.response.code === 200 && pm.response.json().items.length) {",
                      "  pm.collectionVariables.set('transactionReference', pm.response.json().items[0].reference);", "}"]),
            req("Receipt", "GET", "/transactions/{{transactionReference}}/receipt"),
            req("CSV statement", "GET", "/statements.csv", query=[("start", "2026-01-01"), ("end", "2026-12-31")]),
        ]),
        folder("9. Notifications", [req("My notifications", "GET", "/notifications")]),
    ],
}
OUT.write_text(json.dumps(collection, indent=2) + "\n", encoding="utf-8")
print(f"wrote {OUT}")
