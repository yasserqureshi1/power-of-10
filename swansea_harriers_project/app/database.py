# app/database.py
import sqlite3
import os
from datetime import datetime
from typing import Iterable, Optional

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "athletes.db")


# ------------------------------ Connections ----------------------------------

def get_connection():
    """
    Open a SQLite connection with sensible defaults.
    Ensures the data directory exists and enables foreign key checks.
    """
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


# ------------------------------- Introspection --------------------------------

def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    cur = conn.execute(f"PRAGMA table_info({table});")
    rows = cur.fetchall()
    cols = set(r["name"] if isinstance(r, sqlite3.Row) else r[1] for r in rows)
    return cols

def ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str):
    """
    Add a column if it's missing. decl is the type/constraints, e.g. 'TEXT', 'INTEGER DEFAULT 0', etc.
    """
    if column not in table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl};")

def index_exists(conn: sqlite3.Connection, name: str) -> bool:
    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND name=?;", (name,))
    return cur.fetchone() is not None


# --------------------------------- Schema ------------------------------------

def create_tables():
    conn = get_connection()
    cur = conn.cursor()

    # --- Athletes (with split seasonal bests + housekeeping) ------------------
    cur.execute("""
    CREATE TABLE IF NOT EXISTS athletes (
        athlete_id TEXT PRIMARY KEY,
        name TEXT,
        age_group TEXT,
        gender TEXT,
        club TEXT,
        county TEXT,
        region TEXT,
        nation TEXT,
        lead_coach TEXT,
        about TEXT,
        -- PB (generic legacy fields)
        pb_1500 TEXT,
        pb_5000 TEXT,
        pb_10000 TEXT,
        pb_half_marathon TEXT,
        pb_marathon TEXT,
        -- Seasonal bests (expanded + split)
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

    # Ensure columns exist for older DBs
    for col, decl in [
        ("lead_coach","TEXT"), ("about","TEXT"),
        ("last_updated","TEXT"), ("last_seen","TEXT"),
        ("last_result_date","TEXT"), ("active","INTEGER"),
        # PBs
        ("pb_1500","TEXT"), ("pb_5000","TEXT"), ("pb_10000","TEXT"),
        ("pb_half_marathon","TEXT"), ("pb_marathon","TEXT"),
        # SBs (incl split)
        ("sb_800","TEXT"), ("sb_1500","TEXT"), ("sb_3000","TEXT"),
        ("sb_5000_track","TEXT"), ("sb_5k_road","TEXT"),
        ("sb_10000_track","TEXT"), ("sb_10k_road","TEXT"),
        ("sb_half_marathon","TEXT"), ("sb_marathon","TEXT"), ("sb_parkrun","TEXT"),
        ("best_performance","TEXT"),
    ]:
        ensure_column(conn, "athletes", col, decl)

    if "active" in table_columns(conn, "athletes") and not index_exists(conn, "idx_ath_active"):
        cur.execute("CREATE INDEX idx_ath_active ON athletes (active);")
    if "club" in table_columns(conn, "athletes") and not index_exists(conn, "idx_ath_club"):
        cur.execute("CREATE INDEX idx_ath_club ON athletes (club);")
    if "last_result_date" in table_columns(conn, "athletes") and not index_exists(conn, "idx_ath_last_result_date"):
        cur.execute("CREATE INDEX idx_ath_last_result_date ON athletes (last_result_date);")

    # --- Performances ---------------------------------------------------------
    cur.execute("""
    CREATE TABLE IF NOT EXISTS performances (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        athlete_id TEXT NOT NULL,
        event TEXT,
        performance TEXT,
        date TEXT,
        venue TEXT,
        meeting TEXT,
        FOREIGN KEY (athlete_id) REFERENCES athletes(athlete_id) ON DELETE CASCADE
    );
    """)
    cur.execute("""
    CREATE UNIQUE INDEX IF NOT EXISTS uniq_perf
    ON performances (athlete_id, event, performance, date, meeting);
    """)
    if not index_exists(conn, "idx_perf_athlete"):
        cur.execute("CREATE INDEX idx_perf_athlete ON performances (athlete_id);")
    if not index_exists(conn, "idx_perf_date"):
        cur.execute("CREATE INDEX idx_perf_date ON performances (date);")

    # --- Event summaries (canonical event strings, split road/track) ----------
    cur.execute("""
    CREATE TABLE IF NOT EXISTS event_summaries (
        athlete_id TEXT NOT NULL,
        event TEXT NOT NULL,        -- e.g., 5000_track, 5k_road, 10000_track, 10k_road, etc.
        pb_value TEXT,
        pb_year INTEGER,
        recent_best_value TEXT,     -- best in last N months (RECENT_MONTHS)
        recent_best_date TEXT,
        recent_best_venue TEXT,
        sb_value TEXT,              -- season-best (current year)
        sb_date TEXT,
        sb_venue TEXT,
        PRIMARY KEY (athlete_id, event),
        FOREIGN KEY (athlete_id) REFERENCES athletes(athlete_id) ON DELETE CASCADE
    );
    """)
    # migrate any missing sb_* columns for older DBs
    ensure_column(conn, "event_summaries", "sb_value", "TEXT")
    ensure_column(conn, "event_summaries", "sb_date", "TEXT")
    ensure_column(conn, "event_summaries", "sb_venue", "TEXT")

    if not index_exists(conn, "idx_event_summ_event"):
        cur.execute("CREATE INDEX idx_event_summ_event ON event_summaries (event);")

    conn.commit()
    conn.close()


# ------------------------------ Write helpers --------------------------------

def add_athlete(athlete_data: dict):
    """
    Idempotent upsert of an athlete by athlete_id.
    Also refreshes housekeeping columns last_seen/active by default.
    """
    conn = get_connection()
    cur = conn.cursor()

    athlete_data = dict(athlete_data)
    athlete_data.setdefault("last_seen", datetime.now().isoformat())
    athlete_data.setdefault("active", 1)

    cols = ", ".join(athlete_data.keys())
    ph = ", ".join(["?"] * len(athlete_data))
    updates = ", ".join([f"{c}=excluded.{c}" for c in athlete_data.keys() if c != "athlete_id"])

    cur.execute(f"""
        INSERT INTO athletes ({cols})
        VALUES ({ph})
        ON CONFLICT(athlete_id) DO UPDATE SET {updates};
    """, tuple(athlete_data.values()))
    conn.commit()
    conn.close()


def add_performance(performance_data: dict):
    """
    Upsert of a performance using the unique key
    (athlete_id, event, performance, date, meeting).
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO performances (athlete_id, event, performance, date, venue, meeting)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(athlete_id, event, performance, date, meeting)
        DO UPDATE SET
            venue=excluded.venue,
            meeting=excluded.meeting,
            date=excluded.date;
    """, (
        performance_data.get("athlete_id"),
        performance_data.get("event"),
        performance_data.get("performance"),
        performance_data.get("date"),
        performance_data.get("venue"),
        performance_data.get("meeting"),
    ))
    conn.commit()
    conn.close()


def add_event_summary(row: dict):
    """
    Upsert one per-athlete-per-event summary.
    Expected keys:
      athlete_id, event, pb_value, pb_year,
      recent_best_value, recent_best_date, recent_best_venue,
      sb_value, sb_date, sb_venue
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO event_summaries
          (athlete_id, event, pb_value, pb_year,
           recent_best_value, recent_best_date, recent_best_venue,
           sb_value, sb_date, sb_venue)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(athlete_id, event) DO UPDATE SET
          pb_value = excluded.pb_value,
          pb_year = excluded.pb_year,
          recent_best_value = excluded.recent_best_value,
          recent_best_date = excluded.recent_best_date,
          recent_best_venue = excluded.recent_best_venue,
          sb_value = excluded.sb_value,
          sb_date = excluded.sb_date,
          sb_venue = excluded.sb_venue;
    """, (
        row.get("athlete_id"),
        row.get("event"),
        row.get("pb_value"),
        row.get("pb_year"),
        row.get("recent_best_value"),
        row.get("recent_best_date"),
        row.get("recent_best_venue"),
        row.get("sb_value"),
        row.get("sb_date"),
        row.get("sb_venue"),
    ))
    conn.commit()
    conn.close()


def mark_all_inactive():
    """
    Reset all athletes to inactive=0 (the scraper re-activates those it sees).
    """
    conn = get_connection()
    conn.execute("UPDATE athletes SET active = 0;")
    conn.commit()
    conn.close()


# ------------------------------- Read helpers --------------------------------

def get_all_athletes(only_active: bool = False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM athletes WHERE active = 1 ORDER BY name ASC"
        if only_active else
        "SELECT * FROM athletes ORDER BY name ASC"
    )
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_athlete_with_performances(athlete_id: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM athletes WHERE athlete_id = ?", (athlete_id,))
    athlete = cur.fetchone()
    cur.execute("""
        SELECT * FROM performances
        WHERE athlete_id = ?
        ORDER BY date DESC, event ASC
    """, (athlete_id,))
    performances = cur.fetchall()
    conn.close()
    if not athlete:
        return None
    return {**dict(athlete), "performances": [dict(p) for p in performances]}


def get_event_summaries_for_athlete(athlete_id: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT es.event, es.pb_value, es.pb_year,
               es.recent_best_value, es.recent_best_date, es.recent_best_venue,
               es.sb_value, es.sb_date, es.sb_venue
        FROM event_summaries es
        WHERE es.athlete_id = ?
        ORDER BY es.event ASC
    """, (athlete_id,))
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_rankings_for_event(
    event_canon: str,
    age_groups: Optional[Iterable[str]] = None,
    only_active: bool = True,
    limit: Optional[int] = None
):
    """
    Rankings by latest form (recent_best_value ascending).
    event_canon: '5000_track', '5k_road', '10000_track', '10k_road', etc.
    """
    conn = get_connection()
    cur = conn.cursor()

    clauses = ["es.event = ?"]
    params = [event_canon]
    if only_active:
        clauses.append("a.active = 1")
    if age_groups:
        ag = list(age_groups)
        placeholders = ", ".join(["?"] * len(ag))
        clauses.append(f"a.age_group IN ({placeholders})")
        params.extend(ag)
    clauses.append("es.recent_best_value IS NOT NULL")

    sql = f"""
        SELECT a.athlete_id, a.name, a.age_group, a.club,
               es.pb_value, es.pb_year,
               es.recent_best_value, es.recent_best_date, es.recent_best_venue,
               es.sb_value, es.sb_date, es.sb_venue
        FROM event_summaries es
        JOIN athletes a ON a.athlete_id = es.athlete_id
        WHERE {' AND '.join(clauses)}
        ORDER BY es.recent_best_value ASC, es.recent_best_date DESC
    """
    if limit:
        sql += f" LIMIT {int(limit)}"

    cur.execute(sql, tuple(params))
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]
