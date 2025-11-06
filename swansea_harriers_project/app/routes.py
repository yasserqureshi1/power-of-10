# app/routes_updated.py
import os
import csv
import io
import threading
import re
from flask import Blueprint, request, jsonify, render_template, abort, make_response

from app.database import (
    get_rankings_for_event,
    get_all_athletes,
    get_athlete_with_performances,
    get_event_summaries_for_athlete,
    get_connection,
)
from app.middleware import require_access_token, require_admin_token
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

DEFAULT_AGE_GROUPS = ["U20","U23","SEN","V35","V40","V45","V50","V55","V60"]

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


# ================================ PUBLIC ENDPOINTS ===========================

@bp.get("/healthz")
def healthz():
    """Health check endpoint for deployment monitoring."""
    return jsonify({"ok": True, "status": "healthy"})


@bp.get("/")
@require_access_token
def index():
    """Main UI page showing all events with tabs/filters."""
    return render_template("index.html", events=CANON_EVENTS, labels=LABELS)


# ================================ API ENDPOINTS ==============================

@bp.get("/api/rankings")
@require_access_token
def api_rankings():
    """
    Get rankings for a specific event.
    Query params:
      - event: canonical event name (default: 5k_road)
      - only_active: true/false (default: true)
      - age_groups: comma-separated list (default: U20,U23,SEN,V35,V40,V45,V50,V55,V60)
      - limit: optional int
    
    Returns rows sorted by recent_best_value ascending, then recent_best_date desc.
    """
    event = request.args.get("event", "5k_road")
    if event not in CANON_EVENTS:
        return jsonify({"error": f"Unknown event: {event}"}), 400
    
    ag_raw = request.args.get("age_groups")
    age_groups = [a.strip() for a in ag_raw.split(",")] if ag_raw else DEFAULT_AGE_GROUPS
    only_active = request.args.get("only_active", "true").lower() == "true"
    limit = request.args.get("limit")
    limit = int(limit) if limit else None
    
    rows = get_rankings_for_event(event, age_groups=age_groups, only_active=only_active, limit=limit)
    return jsonify({
        "event": event,
        "event_label": LABELS.get(event, event),
        "only_active": only_active,
        "age_groups": age_groups,
        "count": len(rows),
        "rankings": rows
    })


@bp.get("/api/athlete/<athlete_id>")
@require_access_token
def api_athlete(athlete_id):
    """
    Get detailed athlete profile with performances and event summaries.
    """
    athlete = get_athlete_with_performances(athlete_id)
    if not athlete:
        return jsonify({"error": "Athlete not found"}), 404
    
    summaries = get_event_summaries_for_athlete(athlete_id)
    return jsonify({
        "athlete": athlete,
        "event_summaries": summaries
    })


@bp.get("/api/athletes")
@require_access_token
def api_athletes():
    """
    Get list of all athletes.
    Query params:
      - only_active: true/false (default: false)
    """
    only_active = request.args.get("only_active", "false").lower() == "true"
    athletes = get_all_athletes(only_active=only_active)
    return jsonify({
        "count": len(athletes),
        "athletes": athletes
    })


@bp.get("/api/events")
@require_access_token
def api_events():
    """Get list of all supported events."""
    return jsonify({
        "events": [{"key": k, "label": LABELS[k]} for k in CANON_EVENTS]
    })


# ================================ CSV EXPORT =================================

@bp.get("/api/export/rankings")
@require_access_token
def export_rankings_csv():
    """
    Export rankings to CSV.
    Same query params as /api/rankings.
    """
    event = request.args.get("event", "5k_road")
    if event not in CANON_EVENTS:
        return jsonify({"error": f"Unknown event: {event}"}), 400
    
    ag_raw = request.args.get("age_groups")
    age_groups = [a.strip() for a in ag_raw.split(",")] if ag_raw else DEFAULT_AGE_GROUPS
    only_active = request.args.get("only_active", "true").lower() == "true"
    limit = request.args.get("limit")
    limit = int(limit) if limit else None
    
    rows = get_rankings_for_event(event, age_groups=age_groups, only_active=only_active, limit=limit)
    
    # Create CSV
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow([
        "Rank", "Name", "Age Group", "Club",
        "PB", "PB Year",
        "Season Best (12m)", "SB Date", "SB Venue",
        "Recent Best (12m)", "Recent Date", "Recent Venue"
    ])
    
    # Data rows
    for idx, row in enumerate(rows, 1):
        writer.writerow([
            idx,
            row.get("name", ""),
            row.get("age_group", ""),
            row.get("club", ""),
            row.get("pb_value", ""),
            row.get("pb_year", ""),
            row.get("sb_value", ""),
            row.get("sb_date", ""),
            row.get("sb_venue", ""),
            row.get("recent_best_value", ""),
            row.get("recent_best_date", ""),
            row.get("recent_best_venue", ""),
        ])
    
    output.seek(0)
    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = f"attachment; filename=rankings_{event}.csv"
    response.headers["Content-Type"] = "text/csv"
    return response


# ================================ ADMIN ENDPOINTS ============================

@bp.post("/admin/refresh")
@require_admin_token
def admin_refresh():
    """
    Manually trigger a full scraper refresh.
    Requires ADMIN_TOKEN in Authorization header.
    
    Example:
      curl -X POST https://your-app.onrender.com/admin/refresh \
        -H "Authorization: Bearer YOUR_ADMIN_TOKEN"
    """
    # Run scraper in background thread
    threading.Thread(target=populate_database, daemon=True).start()
    
    return jsonify({
        "status": "started",
        "message": "Scraper refresh initiated in background. Check logs for progress."
    })


# ================================ LEGACY/COMPAT ==============================

@bp.get("/api/rankings/recent")
@require_access_token
def api_rankings_recent():
    """Legacy endpoint - redirect to /api/rankings."""
    return api_rankings()


@bp.get("/api/rankings/pb")
@require_access_token
def api_rankings_pb():
    """
    PB rankings (all-time bests).
    Sorted by PB value ascending, then PB year desc.
    """
    event = request.args.get("event", "5k_road")
    if event not in CANON_EVENTS:
        return jsonify({"error": f"Unknown event: {event}"}), 400
    
    ag_raw = request.args.get("age_groups")
    age_groups = [a.strip() for a in ag_raw.split(",")] if ag_raw else DEFAULT_AGE_GROUPS
    only_active = request.args.get("only_active", "true").lower() == "true"
    limit = request.args.get("limit")
    limit = int(limit) if limit else None
    
    conn = get_connection()
    
    # Detect database type
    from app.database import IS_POSTGRES
    if IS_POSTGRES:
        import psycopg2.extras
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        placeholder = "%s"
    else:
        cur = conn.cursor()
        placeholder = "?"
    
    clauses = [f"es.event = {placeholder}", "es.pb_value IS NOT NULL"]
    params = [event]
    
    if only_active:
        clauses.append("a.active = 1")
    if age_groups:
        placeholders = ", ".join([placeholder] * len(age_groups))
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
        sql += f" LIMIT {int(limit)}"
    
    cur.execute(sql, tuple(params))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    
    return jsonify({
        "event": event,
        "event_label": LABELS.get(event, event),
        "only_active": only_active,
        "age_groups": age_groups,
        "count": len(rows),
        "rankings": rows
    })
