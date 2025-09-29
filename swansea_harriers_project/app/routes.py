from flask import Blueprint, request, jsonify, render_template
from app.database import get_rankings_for_event

bp = Blueprint("web", __name__)

CANON_EVENTS = [
    "800","1500","3000",
    "5000_track","5k_road",
    "10000_track","10k_road",
    "half_marathon","marathon","parkrun"
]

@bp.get("/")
def index():
    return render_template("index.html", events=CANON_EVENTS)

@bp.get("/api/rankings")
def api_rankings():
    event = request.args.get("event","5k_road")
    age_groups = request.args.get("age_groups")  # "SEN,V35,V40"
    only_active = request.args.get("only_active","true").lower() == "true"
    limit = request.args.get("limit")
    ag = [a.strip() for a in age_groups.split(",")] if age_groups else None
    rows = get_rankings_for_event(event, age_groups=ag, only_active=only_active, limit=int(limit) if limit else None)
    return jsonify(rows)
