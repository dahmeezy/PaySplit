import os
from dotenv import load_dotenv

# load variable from .env file
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
SECRET_KEY=os.environ["SECRET_KEY"]
ALGORITHM = os.getenv("ALGORITHM")
