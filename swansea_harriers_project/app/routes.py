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
def landing():
    """Landing page with access token input and preview."""
    return render_template("landing.html")


@bp.get("/request-access")
def request_access_page():
    """Request access form page."""
    return render_template("request_access.html")


@bp.post("/api/request-access")
def api_request_access():
    """Submit an access request."""
    import secrets
    from datetime import datetime
    
    data = request.get_json()
    first_name = data.get("first_name", "").strip()
    last_name = data.get("last_name", "").strip()
    email = data.get("email", "").strip().lower()
    reason = data.get("reason", "").strip()
    
    if not first_name or not last_name or not email:
        return jsonify({"error": "First name, last name, and email are required"}), 400
    
    conn = get_connection()
    cur = conn.cursor()
    
    # Check if email already has an active token
    cur.execute("SELECT id FROM user_tokens WHERE email = ? AND status = 'active'", (email,))
    if cur.fetchone():
        conn.close()
        return jsonify({"error": "This email already has an active access token"}), 400
    
    # Check if there's already a pending request
    cur.execute("SELECT id FROM access_requests WHERE email = ? AND status = 'pending'", (email,))
    if cur.fetchone():
        conn.close()
        return jsonify({"error": "You already have a pending access request"}), 400
    
    # Insert the request
    try:
        cur.execute("""
            INSERT INTO access_requests (first_name, last_name, email, reason, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
        """, (first_name, last_name, email, reason, datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        return jsonify({
            "message": "Access request submitted successfully! You'll be notified when approved."
        }), 200
    except Exception as e:
        conn.close()
        return jsonify({"error": f"Failed to submit request: {str(e)}"}), 500


@bp.get("/rankings")
@require_access_token
def index():
    """Main UI page showing all events with tabs/filters."""
    # Check if user is admin
    token = (
        request.args.get("token") or
        request.args.get("key") or
        request.headers.get("Authorization", "").replace("Bearer ", "").strip() or
        request.cookies.get("access_token")
    )
    is_admin = (token == os.getenv("ADMIN_TOKEN")) if os.getenv("ADMIN_TOKEN") else False
    
    return render_template("index.html", events=CANON_EVENTS, labels=LABELS, is_admin=is_admin)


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


@bp.get("/api/admin/requests")
@require_admin_token
def api_admin_get_requests():
    """Get all pending access requests."""
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        SELECT id, first_name, last_name, email, reason, created_at, status
        FROM access_requests
        WHERE status = 'pending'
        ORDER BY created_at DESC
    """)
    
    requests = []
    for row in cur.fetchall():
        requests.append({
            "id": row[0],
            "first_name": row[1],
            "last_name": row[2],
            "email": row[3],
            "reason": row[4],
            "created_at": row[5],
            "status": row[6]
        })
    
    conn.close()
    return jsonify({"requests": requests, "count": len(requests)})


@bp.post("/api/admin/approve/<int:request_id>")
@require_admin_token
def api_admin_approve_request(request_id):
    """Approve an access request and generate a token."""
    import secrets
    from datetime import datetime
    
    conn = get_connection()
    cur = conn.cursor()
    
    # Get the request
    cur.execute("""
        SELECT first_name, last_name, email 
        FROM access_requests 
        WHERE id = ? AND status = 'pending'
    """, (request_id,))
    
    req = cur.fetchone()
    if not req:
        conn.close()
        return jsonify({"error": "Request not found or already processed"}), 404
    
    first_name, last_name, email = req
    
    # Generate 6-character token
    token = secrets.token_urlsafe(6)[:6].upper()
    
    # Ensure uniqueness
    while True:
        cur.execute("SELECT id FROM user_tokens WHERE token = ?", (token,))
        if not cur.fetchone():
            break
        token = secrets.token_urlsafe(6)[:6].upper()
    
    try:
        # Create user token
        cur.execute("""
            INSERT INTO user_tokens (email, token, first_name, last_name, status, created_at)
            VALUES (?, ?, ?, ?, 'active', ?)
        """, (email, token, first_name, last_name, datetime.now().isoformat()))
        
        # Update request status
        cur.execute("""
            UPDATE access_requests 
            SET status = 'approved', reviewed_at = ?, reviewed_by = 'admin'
            WHERE id = ?
        """, (datetime.now().isoformat(), request_id))
        
        conn.commit()
        conn.close()
        
        return jsonify({
            "message": "Request approved",
            "token": token,
            "email": email,
            "name": f"{first_name} {last_name}"
        }), 200
    except Exception as e:
        conn.close()
        return jsonify({"error": f"Failed to approve request: {str(e)}"}), 500


@bp.post("/api/admin/reject/<int:request_id>")
@require_admin_token
def api_admin_reject_request(request_id):
    """Reject an access request."""
    from datetime import datetime
    
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        UPDATE access_requests 
        SET status = 'rejected', reviewed_at = ?, reviewed_by = 'admin'
        WHERE id = ? AND status = 'pending'
    """, (datetime.now().isoformat(), request_id))
    
    if cur.rowcount == 0:
        conn.close()
        return jsonify({"error": "Request not found or already processed"}), 404
    
    conn.commit()
    conn.close()
    
    return jsonify({"message": "Request rejected"}), 200


@bp.get("/api/admin/users")
@require_admin_token
def api_admin_get_users():
    """Get all active users with their tokens and usage stats."""
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        SELECT id, email, token, first_name, last_name, status, created_at, last_accessed, access_count
        FROM user_tokens
        WHERE status = 'active'
        ORDER BY created_at DESC
    """)
    
    users = []
    for row in cur.fetchall():
        users.append({
            "id": row[0],
            "email": row[1],
            "token": row[2],
            "first_name": row[3],
            "last_name": row[4],
            "status": row[5],
            "created_at": row[6],
            "last_accessed": row[7],
            "access_count": row[8]
        })
    
    conn.close()
    return jsonify({"users": users, "count": len(users)})


@bp.post("/api/admin/revoke/<int:user_id>")
@require_admin_token
def api_admin_revoke_user(user_id):
    """Revoke a user's token."""
    from datetime import datetime
    
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        UPDATE user_tokens 
        SET status = 'revoked', revoked_at = ?
        WHERE id = ?
    """, (datetime.now().isoformat(), user_id))
    
    if cur.rowcount == 0:
        conn.close()
        return jsonify({"error": "User not found"}), 404
    
    conn.commit()
    conn.close()
    
    return jsonify({"message": "User token revoked"}), 200


@bp.get("/api/admin/revoked-users")
@require_admin_token
def api_admin_get_revoked_users():
    """Get all revoked users."""
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        SELECT id, email, token, first_name, last_name, status, created_at, last_accessed, access_count, revoked_at
        FROM user_tokens
        WHERE status = 'revoked'
        ORDER BY revoked_at DESC
    """)
    
    users = []
    for row in cur.fetchall():
        users.append({
            "id": row[0],
            "email": row[1],
            "token": row[2],
            "first_name": row[3],
            "last_name": row[4],
            "status": row[5],
            "created_at": row[6],
            "last_accessed": row[7],
            "access_count": row[8],
            "revoked_at": row[9]
        })
    
    conn.close()
    return jsonify({"users": users, "count": len(users)})


@bp.post("/api/admin/reactivate/<int:user_id>")
@require_admin_token
def api_admin_reactivate_user(user_id):
    """Reactivate a revoked user's token."""
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        UPDATE user_tokens 
        SET status = 'active', revoked_at = NULL
        WHERE id = ? AND status = 'revoked'
    """, (user_id,))
    
    if cur.rowcount == 0:
        conn.close()
        return jsonify({"error": "User not found or not revoked"}), 404
    
    conn.commit()
    conn.close()
    
    return jsonify({"message": "User reactivated"}), 200


@bp.post("/api/admin/change-token/<int:user_id>")
@require_admin_token
def api_admin_change_token(user_id):
    """Generate a new token for a user."""
    import secrets
    
    conn = get_connection()
    cur = conn.cursor()
    
    # Get user info first
    cur.execute("SELECT email, first_name, last_name FROM user_tokens WHERE id = ?", (user_id,))
    user = cur.fetchone()
    
    if not user:
        conn.close()
        return jsonify({"error": "User not found"}), 404
    
    # Generate new unique token
    max_attempts = 10
    for _ in range(max_attempts):
        new_token = secrets.token_urlsafe(6)[:6].upper()
        cur.execute("SELECT 1 FROM user_tokens WHERE token = ?", (new_token,))
        if not cur.fetchone():
            break
    else:
        conn.close()
        return jsonify({"error": "Failed to generate unique token"}), 500
    
    # Update token
    cur.execute("""
        UPDATE user_tokens 
        SET token = ?
        WHERE id = ?
    """, (new_token, user_id))
    
    conn.commit()
    conn.close()
    
    return jsonify({
        "message": "Token changed successfully",
        "token": new_token,
        "email": user[0]
    }), 200


@bp.post("/api/admin/delete/<int:user_id>")
@require_admin_token
def api_admin_delete_user(user_id):
    """Permanently delete a user and their access request."""
    conn = get_connection()
    cur = conn.cursor()
    
    # Get user email first
    cur.execute("SELECT email FROM user_tokens WHERE id = ?", (user_id,))
    user = cur.fetchone()
    
    if not user:
        conn.close()
        return jsonify({"error": "User not found"}), 404
    
    email = user[0]
    
    # Delete from user_tokens
    cur.execute("DELETE FROM user_tokens WHERE id = ?", (user_id,))
    
    # Also delete any access requests with this email
    cur.execute("DELETE FROM access_requests WHERE email = ?", (email,))
    
    conn.commit()
    conn.close()
    
    return jsonify({
        "message": "User permanently deleted",
        "email": email
    }), 200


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
