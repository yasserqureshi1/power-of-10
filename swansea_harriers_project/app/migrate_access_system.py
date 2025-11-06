"""
Database migration to add access request and user token management tables.
Run this once to add the new tables to your existing database.
"""

import os
import sqlite3
from datetime import datetime

def migrate_access_system():
    """Add access_requests and user_tokens tables."""
    
    # Get database URL
    db_url = os.getenv("DATABASE_URL", "sqlite:///data/swansea_harriers.db")
    
    # Extract SQLite path
    if db_url.startswith("sqlite:///"):
        db_path = db_url.replace("sqlite:///", "")
    else:
        print("❌ This migration only supports SQLite for now")
        return
    
    print(f"📊 Connecting to database: {db_path}")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    # Create access_requests table
    print("Creating access_requests table...")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS access_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            reason TEXT,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TIMESTAMP,
            reviewed_by TEXT
        )
    """)
    
    # Create user_tokens table
    print("Creating user_tokens table...")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            token TEXT NOT NULL UNIQUE,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_accessed TIMESTAMP,
            access_count INTEGER DEFAULT 0
        )
    """)
    
    # Create index on token for fast lookups
    print("Creating index on token...")
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_user_tokens_token 
        ON user_tokens(token)
    """)
    
    # Create index on email for fast lookups
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_user_tokens_email 
        ON user_tokens(email)
    """)
    
    conn.commit()
    conn.close()
    
    print("✅ Migration complete!")
    print("\nNew tables created:")
    print("  • access_requests - stores pending access requests")
    print("  • user_tokens - stores active user tokens with usage tracking")

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    migrate_access_system()
