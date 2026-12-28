"""Local smoke test. Reuse connect_db() inside Flask, using one connection per request."""
import os
from getpass import getpass
from pathlib import Path
import mysql.connector
from werkzeug.security import check_password_hash

def connect_db():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.getenv("DB_NAME", "FITTAU_PartB"),
    )

if __name__ == "__main__":
    if "DB_USER" not in os.environ:
        os.environ["DB_USER"] = input("Local MySQL username: ")
    if "DB_PASSWORD" not in os.environ:
        os.environ["DB_PASSWORD"] = getpass("Local MySQL password: ")
    db = connect_db()
    try:
        cur = db.cursor(dictionary=True)
        cur.execute("SELECT DATABASE() AS db_name, NOW() AS server_time, COUNT(*) AS sessions FROM TrainingSession")
        print(cur.fetchone())
        cur.execute("SELECT Password FROM `User` WHERE Email=%s", ("manager1@example.test",))
        row = cur.fetchone()
        if row:
            password = getpass("Manager demo password from PRIVATE_demo_logins.txt: ")
            print("Manager password OK" if check_password_hash(row["Password"], password) else "Password mismatch")
        else:
            print("Demo manager missing")
        for file in sorted((Path(__file__).parent / "reports").glob("*.sql")):
            cur.execute(file.read_text(encoding="utf-8"))
            print(file.stem, len(cur.fetchall()), "rows")
        cur.close()
    finally:
        db.close()
