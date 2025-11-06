import sqlite3
import os

db_url = os.getenv("DATABASE_URL", "sqlite:///data/swansea_harriers.db")
db_path = db_url.replace("sqlite:///", "")

conn = sqlite3.connect(db_path)
cur = conn.cursor()

print("📊 Database Tables:")
cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
for table in cur.fetchall():
    print(f"  ✓ {table[0]}")

print("\n📝 Access Requests:")
cur.execute("SELECT * FROM access_requests")
requests = cur.fetchall()
if requests:
    for req in requests:
        print(f"  {req}")
else:
    print("  (none)")

print("\n👥 User Tokens:")
cur.execute("SELECT email, token, first_name, last_name, access_count, last_accessed FROM user_tokens")
users = cur.fetchall()
if users:
    for user in users:
        print(f"  {user[2]} {user[3]} - {user[0]} - Token: {user[1]} - Used: {user[4]} times")
else:
    print("  (none)")

conn.close()
