import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / '.env')
def get_db():
    return psycopg.connect(host=os.getenv('DB_HOST','127.0.0.1'),port=os.getenv('DB_PORT','5432'),dbname=os.getenv('DB_NAME','ieee_class_management'),user=os.getenv('DB_USER','postgres'),password=os.getenv('DB_PASSWORD'),row_factory=dict_row,connect_timeout=5)
