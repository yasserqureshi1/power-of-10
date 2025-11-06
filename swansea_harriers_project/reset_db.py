#!/usr/bin/env python
"""Reset the database - delete old DB and recreate tables with correct schema."""
import os
import sys

# Ensure we're in the right directory (where this script is)
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(script_dir)

# Delete database files in multiple locations
db_files = [
    "data/swansea_harriers.db",  # Correct location
    "swansea_harriers.db",  # Root of project
    "../swansea_harriers.db",  # Parent directory (cleanup)
]

deleted_count = 0
for db_file in db_files:
    if os.path.exists(db_file):
        os.remove(db_file)
        print(f"✓ Deleted {db_file}")
        deleted_count += 1

if deleted_count == 0:
    print("ℹ No database files found")

# Recreate tables
from app.database import create_tables
create_tables()
print("✓ Database tables created with correct schema")
print("\nReady to run: python -m app.scraper")
