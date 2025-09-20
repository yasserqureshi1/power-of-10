import sqlite3
from datetime import datetime

# Database file path
DB_PATH = "swansea_harriers_project/data/athletes.db"

def create_tables():
    """Create the database tables if they don't already exist."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Create athletes table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS athletes (
        athlete_id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        age_group TEXT,
        gender TEXT,
        club TEXT,
        county TEXT,
        region TEXT,
        nation TEXT,
        lead_coach TEXT,
        about TEXT,
        pb_1500 REAL,
        pb_5000 REAL,
        pb_10000 REAL,
        pb_half_marathon REAL,
        pb_marathon REAL,
        sb_1500 REAL,
        sb_5000 REAL,
        sb_10000 REAL,
        sb_half_marathon REAL,
        sb_marathon REAL,
        best_performance REAL,
        last_updated TEXT
    )
    """)

    # Create performances table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS performances (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        athlete_id INTEGER,
        event TEXT NOT NULL,
        performance REAL,
        date TEXT,
        venue TEXT,
        meeting TEXT,
        FOREIGN KEY (athlete_id) REFERENCES athletes (athlete_id)
    )
    """)

    conn.commit()
    conn.close()

def add_athlete(athlete):
    """Add a new athlete to the database."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
    INSERT OR IGNORE INTO athletes (
        athlete_id, name, age_group, gender, club, county, region, nation,
        lead_coach, about, pb_1500, pb_5000, pb_10000, pb_half_marathon,
        pb_marathon, sb_1500, sb_5000, sb_10000, sb_half_marathon, sb_marathon,
        best_performance, last_updated
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        athlete['athlete_id'],
        athlete['name'],
        athlete['age_group'],
        athlete['gender'],
        athlete['club'],
        athlete['county'],
        athlete['region'],
        athlete['nation'],
        athlete['lead_coach'],
        athlete['about'],
        athlete['pb_1500'],
        athlete['pb_5000'],
        athlete['pb_10000'],
        athlete['pb_half_marathon'],
        athlete['pb_marathon'],
        athlete['sb_1500'],
        athlete['sb_5000'],
        athlete['sb_10000'],
        athlete['sb_half_marathon'],
        athlete['sb_marathon'],
        athlete['best_performance'],
        athlete['last_updated']
    ))

    conn.commit()
    conn.close()

def add_performance(performance):
    """Add a new performance to the database."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
    INSERT INTO performances (
        athlete_id, event, performance, date, venue, meeting
    ) VALUES (?, ?, ?, ?, ?, ?)
    """, (
        performance['athlete_id'],
        performance['event'],
        performance['performance'],
        performance['date'],
        performance['venue'],
        performance['meeting']
    ))

    conn.commit()
    conn.close()

if __name__ == "__main__":
    # Run this script to create the tables
    create_tables()
    print("Database tables created!")