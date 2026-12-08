import os
import oracledb

from dotenv import load_dotenv

load_dotenv(r"C:\Users\usuario\Desktop\oracle-doc\.env") 

def get_connection():

    return oracledb.connect(
        user=os.getenv("ORA_USER"),
        password=os.getenv("ORA_PASSWORD"),
        dsn=os.getenv("ORA_DSN_A")
    )