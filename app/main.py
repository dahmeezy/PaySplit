from fastapi import FastAPI, status
from app.core.database import check_db_connection
from fastapi.responses import JSONResponse

app = FastAPI()

@app.get("/health", summary="Checks the server")
def health():
    if not check_db_connection():
        return JSONResponse(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status":"error", "database": "unreachable"},
        )
    
    return {"status" : "ok", 
            "database":"connected"}
