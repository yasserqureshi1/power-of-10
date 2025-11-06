# app/routes.py
from flask import Blueprint, request, jsonify, render_template, abort
import threading
import re

from app.database import (
    get_rankings_for_event,
    get_all_athletes,
    get_athlete_with_performances,
    get_event_summaries_for_athlete,
    get_connection,
)
from app.scraper import populate_database

bp = Blueprint("web", __name__)

# Canonical events (must match scraper/database)
CANON_EVENTS = [
    "800","1500","3000",
    "5000_track","5k_road",
    "10000_track","10k_road",
    "half_marathon","marathon","parkrun"
]
LABELS = {
    "800": "800m",
    "1500": "1500m",
    "3000": "3000m",
    "5000_track": "5000m (track)",
    "5k_road": "5K (road)",
    "10000_track": "10000m (track)",
    "10k_road": "10K (road)",
    "half_marathon": "Half Marathon",
    "marathon": "Marathon",
    "parkrun": "parkrun",
}
DEFAULT_AGE_GROUPS = ["SEN","V35","V40","V45","V50"]

_NON_TIME_CHARS = re.compile(r"[^0-9:\.]")

def time_to_seconds(v):
    """Convert 'M:SS.xx' / 'H:MM:SS' / 'SS.xx' → float seconds (for sorting)."""
    if v is None:
        return None
    s = str(v).strip().lower()
    s = _NON_TIME_CHARS.sub("", s)
    if not s:
        return None
    parts = s.split(":")
    try:
        if len(parts) == 1:  # '59.3'
            return float(parts[0])
        if len(parts) == 2:  # m:ss(.xx)
            m = int(parts[0]); sec = float(parts[1]); return m * 60 + sec
        if len(parts) == 3:  # h:mm:ss(.xx)
            h = int(parts[0]); m = int(parts[1]); sec = float(parts[2])
            return h * 3600 + m * 60 + sec
    except Exception:
        return None
    return None


@bp.get("/healthz")
def healthz():
    return {"ok": True}


@bp.get("/")
def index():
    # Render from ../templates/index.html (set in app/__init__.py)
    return render_template("index.html", events=CANON_EVENTS, labels=LABELS)


# ---------- API: Current-form rankings (last 24 months) ----------
@bp.get("/api/rankings/recent")
def api_rankings_recent():
    event = request.args.get("event", "5k_road")
    if event not in CANON_EVENTS:
        return jsonify({"error": "unknown event"}), 400

    ag_raw = request.args.get("age_groups")
    age_groups = [a.strip() for a in ag_raw.split(",")] if ag_raw else DEFAULT_AGE_GROUPS
    only_active = request.args.get("only_active", "true").lower() == "true"
    limit = request.args.get("limit")
    limit = int(limit) if limit else None

    rows = get_rankings_for_event(event, age_groups=age_groups, only_active=only_active, limit=limit)
    return jsonify(rows)


# ---------- API: PB rankings ----------
@bp.get("/api/rankings/pb")
def api_rankings_pb():
    """
    PB list per event from event_summaries.pb_value (string-times).
    Ordered ascending by pb_value, then PB year desc if available.
    """
    event = request.args.get("event", "5k_road")
    if event not in CANON_EVENTS:
        return jsonify({"error": "unknown event"}), 400

    ag_raw = request.args.get("age_groups")
    age_groups = [a.strip() for a in ag_raw.split(",")] if ag_raw else DEFAULT_AGE_GROUPS
    only_active = request.args.get("only_active", "true").lower() == "true"
    limit = request.args.get("limit")
    limit = int(limit) if limit else None

    conn = get_connection()
    cur = conn.cursor()
    clauses = ["es.event = ?", "es.pb_value IS NOT NULL"]
    params = [event]

    if only_active:
        clauses.append("a.active = 1")
    if age_groups:
        placeholders = ", ".join(["?"] * len(age_groups))
        clauses.append(f"a.age_group IN ({placeholders})")
        params.extend(age_groups)

    sql = f"""
        SELECT a.athlete_id, a.name, a.age_group, a.club,
               es.pb_value, es.pb_year
        FROM event_summaries es
        JOIN athletes a ON a.athlete_id = es.athlete_id
        WHERE {' AND '.join(clauses)}
        ORDER BY es.pb_value ASC, es.pb_year DESC
    """
    if limit:
        sql += f" LIMIT {limit}"

    cur.execute(sql, tuple(params))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify(rows)


# ---------- API: Unified table for UI (PB + Season Best with date/venue) ----------
@bp.get("/api/table/event")
def api_table_event():
    """
    Returns rows ready for the UI:
      { athlete_id, name, age_group, club,
        pb_value, pb_year, pb_seconds,
        sb_value, sb_date, sb_venue, sb_seconds }

    Also returns groups { 'SEN': [...], 'V35': [...], ... } for the by-age tab.
    """
    event = request.args.get("event", "5k_road")
    if event not in CANON_EVENTS:
        return jsonify({"error": "unknown event"}), 400

    only_active = request.args.get("only_active", "true").lower() == "true"
    ag_raw = request.args.get("age_groups")
    age_groups = [a.strip() for a in ag_raw.split(",")] if ag_raw else DEFAULT_AGE_GROUPS

    conn = get_connection()
    cur = conn.cursor()
    clauses = ["es.event = ?"]
    params = [event]

    if only_active:
        clauses.append("a.active = 1")
    if age_groups:
        placeholders = ", ".join(["?"] * len(age_groups))
        clauses.append(f"a.age_group IN ({placeholders})")
        params.extend(age_groups)

    sql = f"""
        SELECT a.athlete_id, a.name, a.age_group, a.club,
               es.pb_value, es.pb_year,
               es.sb_value, es.sb_date, es.sb_venue
        FROM event_summaries es
        JOIN athletes a ON a.athlete_id = es.athlete_id
        WHERE {' AND '.join(clauses)}
    """
    cur.execute(sql, tuple(params))
    raw = [dict(r) for r in cur.fetchall()]
    conn.close()

    rows = []
    for r in raw:
        pbv = r.get("pb_value")
        sbv = r.get("sb_value")
        rows.append({
            "athlete_id": r["athlete_id"],
            "name": r["name"],
            "age_group": r.get("age_group"),
            "club": r.get("club"),
            "pb_value": pbv,
            "pb_year": r.get("pb_year"),
            "pb_seconds": time_to_seconds(pbv),
            "sb_value": sbv,
            "sb_date": r.get("sb_date"),
            "sb_venue": r.get("sb_venue"),
            "sb_seconds": time_to_seconds(sbv),
        })

    order = ["SEN","V35","V40","V45","V50"]
    groups = {k: [] for k in order}
    for row in rows:
        ag = row.get("age_group") or ""
        if ag in groups:
            groups[ag].append(row)

    return jsonify({"event": event, "rows": rows, "groups": groups})


# ---------- API: Athlete ----------
@bp.get("/api/athletes")
def api_athletes():
    only_active = request.args.get("only_active", "true").lower() == "true"
    return jsonify(get_all_athletes(only_active=only_active))


@bp.get("/api/athlete/<athlete_id>")
def api_athlete(athlete_id):
    athlete = get_athlete_with_performances(athlete_id)
    if not athlete:
        abort(404)
    summaries = get_event_summaries_for_athlete(athlete_id)
    return jsonify({"athlete": athlete, "summaries": summaries})


# ---------- Local-only: manual refresh (runs scraper in background) ----------
@bp.post("/refresh")
def refresh_now():
    # For local development convenience. No auth; don't expose on the internet.
    threading.Thread(target=populate_database, daemon=True).start()
    return {"started": True}
