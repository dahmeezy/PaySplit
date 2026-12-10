import psycopg
from app.core.config import DATABASE_URL
import logging

logger = logging.getLogger(__name__)
logger.setLevel(logging.ERROR)

def check_db_connection() -> bool:
    if not DATABASE_URL:
        return False
    try:
       with psycopg.connect(DATABASE_URL,connect_timeout=3) as conn:  
        with conn.cursor() as cur:
               cur.execute("SELECT 1;") 
               return cur.fetchone()==(1,)
    except Exception as e:  
        logging.error(f"{type(e).__name__}: {e}")
        return False
    