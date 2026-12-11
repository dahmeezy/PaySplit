import logging
from fastapi import FastAPI, status
from fastapi.responses import JSONResponse

from app.core.database import check_db_connection

from app.modules.auth.router import router as auth_router
from app.modules.wallets.router import router as wallets_router
from app.modules.beneficiaries.router import router as beneficiaries_router
from app.modules.rules.router import router as rules_router
from app.modules.salary.router import router as salary_router
from app.modules.splits.router import router as splits_router
from app.modules.kyc.router import router as kyc_router
from app.modules.transactions.router import router as transactions_router
from app.modules.notifications.router import router as notifications_router
from app.modules.transfers.router import router as transfers_router


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = FastAPI(
    title="PaySplit API",
    version="1.0.0",
    description=(
        "Splits a user's salary into savings wallets and payouts to beneficiaries, "
        "using rules the user defines.\n\n"
        "- **Auth:** get a token from `POST /auth/login` and send it as `Authorization: Bearer <token>`.\n"
        "- **Money** is always an integer in **kobo** (100 kobo = 1 naira).\n"
        "- **Percentages** are in **basis points** (100 = 1%, 10000 = 100%).\n"
        "- `POST /webhooks/paystack` needs no login, but its `x-paystack-signature` must be valid."
    ),
)

app.include_router(auth_router)
app.include_router(wallets_router)
app.include_router(beneficiaries_router)
app.include_router(rules_router)
app.include_router(salary_router)
app.include_router(splits_router)
app.include_router(kyc_router)
app.include_router(transactions_router)
app.include_router(notifications_router)
app.include_router(transfers_router)

@app.get("/health", summary="Checks the server")
def health():
    if not check_db_connection():
        return JSONResponse(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status":"error", "database": "unreachable"},
        )
    
    return {"status" : "ok", 
            "database":"connected"}
