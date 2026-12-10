from fastapi import FastAPI, HTTPException, status
from app.core.database import check_db_connection

app = FastAPI()

@app.get("/health", summary="Checks the server")
def health():
    if not check_db_connection:
        raise HTTPException(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status":"error", "database": "unreachable"},
        )
    
    return {"status" : "ok", 
            "database":"connected"}
