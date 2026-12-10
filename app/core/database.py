import psycopg
import os
from dotenv import load_dotenv

# load variable from .env file
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
def check_db_connection() -> bool:
    if not DATABASE_URL:
        return False
    try:
       with psycopg.connect(DATABASE_URL,connect_timeout=3) as conn:
           with conn.cursor() as cur:
               cur.execute("SELECT 1;") 
               return cur.fetchone()==(1,)
    except Exception as e:
        print(f"Database error:{e}")
        return False
    