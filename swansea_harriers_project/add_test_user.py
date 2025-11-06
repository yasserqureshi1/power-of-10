"""
Quick script to add your first user token for testing.
"""

import os
import sqlite3
from datetime import datetime

def add_test_user():
    """Add a test user with a known token."""
    
    # Get database URL
    db_url = os.getenv("DATABASE_URL", "sqlite:///data/swansea_harriers.db")
    
    # Extract SQLite path
    if db_url.startswith("sqlite:///"):
        db_path = db_url.replace("sqlite:///", "")
    else:
        print("❌ This script only supports SQLite")
        return
    
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    # Add a test user
    email = "admin@swanseaharriers.org.uk"
    token = "TEST01"
    first_name = "Admin"
    last_name = "User"
    
    try:
        cur.execute("""
            INSERT INTO user_tokens (email, token, first_name, last_name, status, created_at, access_count)
            VALUES (?, ?, ?, ?, 'active', ?, 0)
        """, (email, token, first_name, last_name, datetime.now().isoformat()))
        
        conn.commit()
        print(f"✅ Test user added!")
        print(f"   Email: {email}")
        print(f"   Token: {token}")
        print(f"   Name: {first_name} {last_name}")
        print(f"\n   You can now login with token: {token}")
    except sqlite3.IntegrityError:
        print(f"⚠️  User with email {email} or token {token} already exists")
    finally:
        conn.close()

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    add_test_user()
