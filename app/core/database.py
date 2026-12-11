import psycopg
from app.core.config import DATABASE_URL
import logging

logger = logging.getLogger(__name__)

def check_db_connection() -> bool:
    if not DATABASE_URL:
        return False
    try:
       with psycopg.connect(DATABASE_URL,connect_timeout=3) as conn:  
            with conn.cursor() as cur:
               cur.execute("SELECT 1;") 
               return cur.fetchone()==(1,)
    except Exception as e:  
        # logger.error("DB connection failed: %s", e)
        logger.error({type(e).__name__})
        return False

def get_connection():
    return psycopg.connect(DATABASE_URL, connect_timeout=3)