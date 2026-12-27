from getpass import getpass
from werkzeug.security import generate_password_hash
from main import get_mysql_connection

if __name__ == "__main__":
    name = input("Technician name: ").strip()
    password = getpass("New password: ")
    if not name or len(password) < 12 or password != getpass("Repeat password: "):
        raise SystemExit("Enter a name and matching passwords of at least 12 characters.")
    with get_mysql_connection() as db, db.cursor() as cur:
        cur.execute("INSERT INTO technicians (tech_name,password_hash) VALUES (%s,%s)",
                    (name, generate_password_hash(password)))
