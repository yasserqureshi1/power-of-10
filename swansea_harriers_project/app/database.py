# app/database.py
import os
import sqlite3
from datetime import datetime
from typing import Iterable, Optional
from urllib.parse import urlparse

# Detect database type from DATABASE_URL
DATABASE_URL = os.getenv("DATABASE_URL", "")

# Render provides postgres:// but psycopg2 needs postgresql://
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

IS_POSTGRES = DATABASE_URL.startswith("postgresql://")

if IS_POSTGRES:
    import psycopg2
    import psycopg2.extras
else:
    # SQLite fallback for local dev - extract path from DATABASE_URL
    if DATABASE_URL.startswith("sqlite:///"):
        # Remove 'sqlite:///' prefix to get the file path
        DB_PATH = DATABASE_URL.replace("sqlite:///", "")
    else:
        # Default fallback
        DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "athletes.db")


# ------------------------------ Connections ----------------------------------

def get_connection():
    """
    Open a database connection (Postgres or SQLite based on DATABASE_URL).
    """
    if IS_POSTGRES:
        conn = psycopg2.connect(DATABASE_URL)
        return conn
    else:
        # Create directory for database file if it doesn't exist
        db_dir = os.path.dirname(DB_PATH)
        if db_dir:  # Only create directory if path contains a directory
            os.makedirs(db_dir, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn


def dict_row(row):
    """Convert row to dict regardless of DB type."""
    if IS_POSTGRES:
        return dict(row)
    else:
        return dict(row) if isinstance(row, sqlite3.Row) else row


# ------------------------------- Introspection --------------------------------

def table_columns(conn, table: str) -> set[str]:
    """Get column names for a table."""
    if IS_POSTGRES:
        cur = conn.cursor()
        cur.execute("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = %s
        """, (table,))
        return {row[0] for row in cur.fetchall()}
    else:
        cur = conn.execute(f"PRAGMA table_info({table});")
        rows = cur.fetchall()
        return {r["name"] if isinstance(r, sqlite3.Row) else r[1] for r in rows}


def ensure_column(conn, table: str, column: str, decl: str):
    """Add a column if it's missing."""
    if column not in table_columns(conn, table):
        if IS_POSTGRES:
            conn.cursor().execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl};")
        else:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl};")


def index_exists(conn, name: str) -> bool:
    """Check if an index exists."""
    if IS_POSTGRES:
        cur = conn.cursor()
        cur.execute("""
            SELECT indexname FROM pg_indexes WHERE indexname = %s
        """, (name,))
        return cur.fetchone() is not None
    else:
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND name=?;", (name,))
        return cur.fetchone() is not None


# --------------------------------- Schema ------------------------------------

def create_tables():
    """Create all tables with proper schema (no lead_coach/about)."""
    conn = get_connection()
    
    if IS_POSTGRES:
        cur = conn.cursor()
        
        # Athletes table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS athletes (
            athlete_id TEXT PRIMARY KEY,
            name TEXT,
            age_group TEXT,
            gender TEXT,
            club TEXT,
            nation TEXT,
            best_performance TEXT,
            last_updated TEXT,
            last_seen TEXT,
            last_result_date TEXT,
            active INTEGER DEFAULT 0
        );
        """)
        
        # Performances table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS performances (
            id SERIAL PRIMARY KEY,
            athlete_id TEXT NOT NULL,
            event TEXT,
            performance TEXT,
            date TEXT,
            venue TEXT,
            meeting TEXT,
            FOREIGN KEY (athlete_id) REFERENCES athletes(athlete_id) ON DELETE CASCADE
        );
        """)
        
        # Event summaries table (canonical structure with PB/SB/Recent)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS event_summaries (
            athlete_id TEXT NOT NULL,
            event TEXT NOT NULL,
            pb_value TEXT,
            pb_year INTEGER,
            recent_best_value TEXT,
            recent_best_date TEXT,
            recent_best_venue TEXT,
            sb_value TEXT,
            sb_date TEXT,
            sb_venue TEXT,
            PRIMARY KEY (athlete_id, event),
            FOREIGN KEY (athlete_id) REFERENCES athletes(athlete_id) ON DELETE CASCADE
        );
        """)
        
        # Create indices for Postgres
        if not index_exists(conn, "idx_ath_active"):
            cur.execute("CREATE INDEX idx_ath_active ON athletes (active);")
        if not index_exists(conn, "idx_ath_club"):
            cur.execute("CREATE INDEX idx_ath_club ON athletes (club);")
        if not index_exists(conn, "idx_ath_last_result_date"):
            cur.execute("CREATE INDEX idx_ath_last_result_date ON athletes (last_result_date);")
        if not index_exists(conn, "idx_perf_athlete"):
            cur.execute("CREATE INDEX idx_perf_athlete ON performances (athlete_id);")
        if not index_exists(conn, "idx_perf_date"):
            cur.execute("CREATE INDEX idx_perf_date ON performances (date);")
        if not index_exists(conn, "uniq_perf"):
            cur.execute("""
                CREATE UNIQUE INDEX uniq_perf 
                ON performances (athlete_id, event, performance, date, meeting);
            """)
        if not index_exists(conn, "idx_event_summ_event"):
            cur.execute("CREATE INDEX idx_event_summ_event ON event_summaries (event);")
            
    else:
        # SQLite
        cur = conn.cursor()
        
        cur.execute("""
        CREATE TABLE IF NOT EXISTS athletes (
            athlete_id TEXT PRIMARY KEY,
            name TEXT,
            age_group TEXT,
            gender TEXT,
            club TEXT,
            nation TEXT,
            best_performance TEXT,
            last_updated TEXT,
            last_seen TEXT,
            last_result_date TEXT,
            active INTEGER DEFAULT 0
        );
        """)
        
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
        CREATE TABLE IF NOT EXISTS event_summaries (
            athlete_id TEXT NOT NULL,
            event TEXT NOT NULL,
            pb_value TEXT,
            pb_year INTEGER,
            recent_best_value TEXT,
            recent_best_date TEXT,
            recent_best_venue TEXT,
            sb_value TEXT,
            sb_date TEXT,
            sb_venue TEXT,
            PRIMARY KEY (athlete_id, event),
            FOREIGN KEY (athlete_id) REFERENCES athletes(athlete_id) ON DELETE CASCADE
        );
        """)
        
        # SQLite indices
        cur.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uniq_perf
        ON performances (athlete_id, event, performance, date, meeting);
        """)
        
        cur.execute("CREATE INDEX IF NOT EXISTS idx_ath_active ON athletes (active);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_ath_club ON athletes (club);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_ath_last_result_date ON athletes (last_result_date);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_perf_athlete ON performances (athlete_id);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_perf_date ON performances (date);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_event_summ_event ON event_summaries (event);")
    
    conn.commit()
    conn.close()


# ------------------------------ Write helpers --------------------------------

def add_athlete(athlete_data: dict):
    """Idempotent upsert of an athlete by athlete_id."""
    conn = get_connection()
    athlete_data = dict(athlete_data)
    athlete_data.setdefault("last_seen", datetime.now().isoformat())
    athlete_data.setdefault("active", 1)
    
    cols = list(athlete_data.keys())
    values = [athlete_data[c] for c in cols]
    
    if IS_POSTGRES:
        cur = conn.cursor()
        placeholders = ", ".join(["%s"] * len(cols))
        col_str = ", ".join(cols)
        updates = ", ".join([f"{c}=EXCLUDED.{c}" for c in cols if c != "athlete_id"])
        
        cur.execute(f"""
            INSERT INTO athletes ({col_str})
            VALUES ({placeholders})
            ON CONFLICT(athlete_id) DO UPDATE SET {updates};
        """, values)
    else:
        cur = conn.cursor()
        placeholders = ", ".join(["?"] * len(cols))
        col_str = ", ".join(cols)
        updates = ", ".join([f"{c}=excluded.{c}" for c in cols if c != "athlete_id"])
        
        cur.execute(f"""
            INSERT INTO athletes ({col_str})
            VALUES ({placeholders})
            ON CONFLICT(athlete_id) DO UPDATE SET {updates};
        """, values)
    
    conn.commit()
    conn.close()


def add_performance(performance_data: dict):
    """Upsert of a performance using unique key."""
    conn = get_connection()
    
    values = (
        performance_data.get("athlete_id"),
        performance_data.get("event"),
        performance_data.get("performance"),
        performance_data.get("date"),
        performance_data.get("venue"),
        performance_data.get("meeting"),
    )
    
    if IS_POSTGRES:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO performances (athlete_id, event, performance, date, venue, meeting)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT(athlete_id, event, performance, date, meeting)
            DO UPDATE SET
                venue=EXCLUDED.venue,
                meeting=EXCLUDED.meeting,
                date=EXCLUDED.date;
        """, values)
    else:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO performances (athlete_id, event, performance, date, venue, meeting)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(athlete_id, event, performance, date, meeting)
            DO UPDATE SET
                venue=excluded.venue,
                meeting=excluded.meeting,
                date=excluded.date;
        """, values)
    
    conn.commit()
    conn.close()


def add_event_summary(row: dict):
    """Upsert one per-athlete-per-event summary."""
    conn = get_connection()
    
    values = (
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
    )
    
    if IS_POSTGRES:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO event_summaries
              (athlete_id, event, pb_value, pb_year,
               recent_best_value, recent_best_date, recent_best_venue,
               sb_value, sb_date, sb_venue)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT(athlete_id, event) DO UPDATE SET
              pb_value = EXCLUDED.pb_value,
              pb_year = EXCLUDED.pb_year,
              recent_best_value = EXCLUDED.recent_best_value,
              recent_best_date = EXCLUDED.recent_best_date,
              recent_best_venue = EXCLUDED.recent_best_venue,
              sb_value = EXCLUDED.sb_value,
              sb_date = EXCLUDED.sb_date,
              sb_venue = EXCLUDED.sb_venue;
        """, values)
    else:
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
        """, values)
    
    conn.commit()
    conn.close()


def mark_all_inactive():
    """Reset all athletes to inactive=0."""
    conn = get_connection()
    if IS_POSTGRES:
        conn.cursor().execute("UPDATE athletes SET active = 0;")
    else:
        conn.execute("UPDATE athletes SET active = 0;")
    conn.commit()
    conn.close()


# ------------------------------- Read helpers --------------------------------

def get_all_athletes(only_active: bool = False):
    """Get all athletes, optionally filtered by active status."""
    conn = get_connection()
    if IS_POSTGRES:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    else:
        cur = conn.cursor()
    
    sql = "SELECT * FROM athletes WHERE active = 1 ORDER BY name ASC" if only_active else "SELECT * FROM athletes ORDER BY name ASC"
    cur.execute(sql)
    rows = cur.fetchall()
    conn.close()
    return [dict_row(r) for r in rows]


def get_athlete_with_performances(athlete_id: str):
    """Get athlete details with all performances."""
    conn = get_connection()
    if IS_POSTGRES:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("SELECT * FROM athletes WHERE athlete_id = %s", (athlete_id,))
    else:
        cur = conn.cursor()
        cur.execute("SELECT * FROM athletes WHERE athlete_id = ?", (athlete_id,))
    
    athlete = cur.fetchone()
    
    if IS_POSTGRES:
        cur.execute("""
            SELECT * FROM performances
            WHERE athlete_id = %s
            ORDER BY date DESC, event ASC
        """, (athlete_id,))
    else:
        cur.execute("""
            SELECT * FROM performances
            WHERE athlete_id = ?
            ORDER BY date DESC, event ASC
        """, (athlete_id,))
    
    performances = cur.fetchall()
    conn.close()
    
    if not athlete:
        return None
    return {**dict_row(athlete), "performances": [dict_row(p) for p in performances]}


def get_event_summaries_for_athlete(athlete_id: str):
    """Get event summaries for a specific athlete."""
    conn = get_connection()
    if IS_POSTGRES:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("""
            SELECT es.event, es.pb_value, es.pb_year,
                   es.recent_best_value, es.recent_best_date, es.recent_best_venue,
                   es.sb_value, es.sb_date, es.sb_venue
            FROM event_summaries es
            WHERE es.athlete_id = %s
            ORDER BY es.event ASC
        """, (athlete_id,))
    else:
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
    return [dict_row(r) for r in rows]


def get_rankings_for_event(
    event_canon: str,
    age_groups: Optional[Iterable[str]] = None,
    only_active: bool = True,
    limit: Optional[int] = None
):
    """Rankings by recent_best_value (latest form)."""
    conn = get_connection()
    if IS_POSTGRES:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        placeholder = "%s"
    else:
        cur = conn.cursor()
        placeholder = "?"
    
    clauses = [f"es.event = {placeholder}"]
    params = [event_canon]
    
    if only_active:
        clauses.append("a.active = 1")
    if age_groups:
        ag = list(age_groups)
        placeholders = ", ".join([placeholder] * len(ag))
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
    return [dict_row(r) for r in rows]
