"""
Add revoked_at column to user_tokens table.
"""

import os
import sqlite3

def add_revoked_at_column():
    """Add revoked_at column to user_tokens."""
    
    db_url = os.getenv("DATABASE_URL", "sqlite:///data/swansea_harriers.db")
    
    if db_url.startswith("sqlite:///"):
        db_path = db_url.replace("sqlite:///", "")
    else:
        print("❌ This migration only supports SQLite")
        return
    
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    # Check if column already exists
    cur.execute("PRAGMA table_info(user_tokens)")
    columns = [row[1] for row in cur.fetchall()]
    
    if 'revoked_at' in columns:
        print("✅ Column 'revoked_at' already exists")
        conn.close()
        return
    
    print("Adding revoked_at column...")
    cur.execute("""
        ALTER TABLE user_tokens 
        ADD COLUMN revoked_at TIMESTAMP
    """)
    
    conn.commit()
    conn.close()
    
    print("✅ Migration complete!")

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    add_revoked_at_column()
