import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.dirname(__file__))  # go up from /app
DB_PATH = os.path.join(BASE_DIR, "data", "athletes.db")

print("Using DB:", DB_PATH)

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# 1. Rename old athletes table
cur.execute("ALTER TABLE athletes RENAME TO athletes_old;")

# 2. Recreate athletes table without unwanted columns
cur.execute("""
CREATE TABLE athletes (
    athlete_id TEXT PRIMARY KEY,
    name TEXT,
    age_group TEXT,
    gender TEXT,
    club TEXT,
    nation TEXT,
    pb_1500 TEXT,
    pb_5000 TEXT,
    pb_10000 TEXT,
    pb_half_marathon TEXT,
    pb_marathon TEXT,
    sb_800 TEXT,
    sb_1500 TEXT,
    sb_3000 TEXT,
    sb_5000_track TEXT,
    sb_5k_road TEXT,
    sb_10000_track TEXT,
    sb_10k_road TEXT,
    sb_half_marathon TEXT,
    sb_marathon TEXT,
    sb_parkrun TEXT,
    best_performance TEXT,
    last_updated TEXT,
    last_seen TEXT,
    last_result_date TEXT,
    active INTEGER
);
""")

# 3. Copy data across (dropping columns we don't need)
cur.execute("""
INSERT INTO athletes (
    athlete_id, name, age_group, gender, club, nation,
    pb_1500, pb_5000, pb_10000, pb_half_marathon, pb_marathon,
    sb_800, sb_1500, sb_3000, sb_5000_track, sb_5k_road,
    sb_10000_track, sb_10k_road, sb_half_marathon, sb_marathon, sb_parkrun,
    best_performance, last_updated, last_seen, last_result_date, active
)
SELECT
    athlete_id, name, age_group, gender, club, nation,
    pb_1500, pb_5000, pb_10000, pb_half_marathon, pb_marathon,
    sb_800, sb_1500, sb_3000, sb_5000_track, sb_5k_road,
    sb_10000_track, sb_10k_road, sb_half_marathon, sb_marathon, sb_parkrun,
    best_performance, last_updated, last_seen, last_result_date, active
FROM athletes_old;
""")

# 4. Drop old table
cur.execute("DROP TABLE athletes_old;")

conn.commit()
conn.close()

print("Migration complete. Columns removed: county, region, lead_coach, about")
