import logging
from fastapi import FastAPI, status
from fastapi.responses import JSONResponse

from app.core.database import check_db_connection
from app.modules.auth.router import router as auth_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = FastAPI()
from app.modules.auth.router import router as auth_router

app.include_router(auth_router)

@app.get("/health", summary="Checks the server")
def health():
    if not check_db_connection():
        return JSONResponse(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status":"error", "database": "unreachable"},
        )
    
    return {"status" : "ok", 
            "database":"connected"}
