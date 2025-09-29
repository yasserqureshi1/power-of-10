# tools/po10_probe.py
import os
import sys
import csv
import re
import time
from datetime import datetime, date, timedelta

# Make "power_of_10" importable from project root
HERE = os.path.abspath(os.path.dirname(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.append(ROOT)

from power_of_10.athletes import search_athletes, get_athlete  # type: ignore

# -------- Query targets (loose name probe) -----------------------------------
NAMES = [
    ("Matthew", "Verran"),
    ("Andrew",  "Cleverly"),
    ("Matthew", "Harvey"),
    ("Marc",    "Hobbs"),
]

# -------- Filters for this probe ---------------------------------------------
CLUB_SUBSTRING = "swansea"            # matches "Swansea" & "Swansea Harriers"
ALLOWED_AGE_GROUPS = {"SEN", "V35", "V40", "V45", "V50"}

# Stage only between these two clubs (no "None" widening)
CLUB_SEARCH_ORDER = ["Swansea", "Swansea Harriers"]

# -------- Tracked events -----------------------------------------------------
TARGET_EVENTS = {
    "800": "800", "800m": "800",
    "1500m": "1500", "1500": "1500",
    "3000m": "3000", "3000": "3000", "3k": "3000",
    "5000m": "5000", "5k": "5000",
    "10000m": "10000", "10k": "10000",
    "half marathon": "half_marathon", "half-marathon": "half_marathon", "hm": "half_marathon",
    "marathon": "marathon", "mar": "marathon",
    "parkrun": "parkrun",
}
CANON_TO_LABEL = {
    "800": "800m",
    "1500": "1500m",
    "3000": "3000m",
    "5000": "5000m/5K",
    "10000": "10000m/10K",
    "half_marathon": "Half Marathon",
    "marathon": "Marathon",
    "parkrun": "parkrun",
}

# -------- Output paths -------------------------------------------------------
OUT_DIR = os.path.join(ROOT, "swansea_harriers_project", "data")
os.makedirs(OUT_DIR, exist_ok=True)
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
ATHLETES_CSV = os.path.join(OUT_DIR, f"po10_probe_athletes_{STAMP}.csv")
EVENT_SUMMARY_CSV = os.path.join(OUT_DIR, f"po10_probe_event_summary_{STAMP}.csv")

# -------- Helpers ------------------------------------------------------------
def safe_get(dct, key, default=None):
    try:
        val = dct.get(key, default)
        return val if val not in ("", None, "Unknown") else default
    except Exception:
        return default

def normalise_event_label(raw: str) -> str | None:
    if not raw:
        return None
    e = raw.strip().lower()
    for k, v in TARGET_EVENTS.items():
        if k in e:
            return v
    return None

def parse_po10_date(s: str):
    """Accept Po10 styles incl. two-digit years."""
    if not s:
        return None
    s = s.strip()
    formats = (
        "%d %b %Y", "%d %B %Y",
        "%d %b %y", "%d %B %y",
        "%d-%b-%Y", "%d-%b-%y",
        "%Y-%m-%d",
        "%d/%m/%Y", "%d/%m/%y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            continue
    return None

_NON_TIME_CHARS = re.compile(r"[^0-9:\.]")
def perf_to_seconds(v):
    """'1:45.23', '14:32', '2:32:51', '31:52.4', '73:19a' -> seconds."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower()
    s = _NON_TIME_CHARS.sub("", s)
    if not s:
        return None
    parts = s.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            m = int(parts[0]); sec = float(parts[1]); return m * 60 + sec
        if len(parts) == 3:
            h = int(parts[0]); m = int(parts[1]); sec = float(parts[2])
            return h * 3600 + m * 60 + sec
    except Exception:
        return None
    return None

def seconds_to_display(sec):
    if sec is None:
        return None
    if sec >= 3600:
        h = int(sec // 3600); rem = sec - h * 3600
        m = int(rem // 60); s = rem - m * 60
        return f"{h}:{m:02d}:{s:05.2f}".rstrip("0").rstrip(".")
    else:
        m = int(sec // 60); s = sec - m * 60
        return f"{m}:{s:05.2f}".rstrip("0").rstrip(".")

def join_pbs(pb_list):
    if not isinstance(pb_list, list):
        return ""
    bits = []
    for pb in pb_list:
        ev = safe_get(pb, "event", "")
        val = safe_get(pb, "value", "")
        if ev and val:
            bits.append(f"{ev}:{val}")
    return "; ".join(bits)

def get_athlete_with_retries(aid, retries=4, base_sleep=0.35, backoff=1.7):
    delay = base_sleep
    for attempt in range(1, retries + 1):
        try:
            details = get_athlete(aid)
            if isinstance(details, dict):
                return details
        except Exception as e:
            print(f"[WARN] get_athlete({aid}) attempt {attempt}: {e}")
        time.sleep(delay); delay *= backoff
    return None

def passes_filters(search_row, details) -> bool:
    club = (safe_get(details, "club") or safe_get(search_row, "club") or "").lower()
    if CLUB_SUBSTRING not in club:
        return False
    age = (safe_get(details, "age_group")
           or safe_get(search_row, "track")
           or safe_get(search_row, "road")
           or "")
    age = age.strip().upper()
    return age in ALLOWED_AGE_GROUPS

# -------- Event summary logic ------------------------------------------------
def build_event_summary(details: dict) -> list[dict]:
    # PBs by event
    pbs_by_event = {}
    for pb in safe_get(details, "pb", []) or []:
        canon = normalise_event_label(safe_get(pb, "event"))
        if canon:
            val = safe_get(pb, "value")
            if val:
                pbs_by_event[canon] = str(val)

    cutoff = date.today() - timedelta(days=365)
    pb_year_by_event = {k: None for k in pbs_by_event.keys()}
    recent_best_by_event = {}  # canon -> (sec, disp, date_iso, venue)

    for perf in safe_get(details, "performances", []) or []:
        canon = normalise_event_label(safe_get(perf, "event"))
        if not canon:
            continue
        val_str = safe_get(perf, "value")
        sec = perf_to_seconds(val_str)
        d = parse_po10_date(safe_get(perf, "date"))
        venue = safe_get(perf, "venue") or ""
        if sec is None:
            continue

        # infer PB year if performance equals PB (tiny tolerance)
        if canon in pbs_by_event and pb_year_by_event.get(canon) is None:
            pb_sec = perf_to_seconds(pbs_by_event[canon])
            if pb_sec is not None and d and abs(sec - pb_sec) < 0.02:
                pb_year_by_event[canon] = d.year

        # best in last 12 months
        if d and d >= cutoff:
            current = recent_best_by_event.get(canon)
            if (current is None) or (sec < current[0]):
                recent_best_by_event[canon] = (sec, seconds_to_display(sec), d.isoformat(), venue)

    rows = []
    for canon in ["800", "1500", "3000", "5000", "10000", "half_marathon", "marathon", "parkrun"]:
        pb_val = pbs_by_event.get(canon)
        pb_year = pb_year_by_event.get(canon)
        recent = recent_best_by_event.get(canon)
        rows.append({
            "event": CANON_TO_LABEL[canon],
            "pb_value": pb_val,
            "pb_year": pb_year,
            "recent_best_value": recent[1] if recent else None,
            "recent_best_date": recent[2] if recent else None,
            "recent_best_venue": recent[3] if recent else None,
        })
    return rows

# -------- Staged search (Swansea only) --------------------------------------
def staged_search(first, last):
    """Try Swansea first, then Swansea Harriers only."""
    for club in CLUB_SEARCH_ORDER:
        try:
            rows = search_athletes(firstname=first, surname=last, club=club) or []
        except Exception as e:
            msg = str(e).lower()
            if "too many athletes" in msg:
                rows = []
            else:
                print(f"[WARN] search_athletes({first} {last}, club={club}) failed: {e}")
                rows = []
        if rows:
            return rows
        time.sleep(0.2)  # polite pause
    return []

# -------- Main ---------------------------------------------------------------
def main():
    with open(ATHLETES_CSV, "w", newline="", encoding="utf-8") as fa, \
         open(EVENT_SUMMARY_CSV, "w", newline="", encoding="utf-8") as fe:

        a_writer = csv.DictWriter(
            fa,
            fieldnames=[
                "queried_firstname","queried_surname",
                "athlete_id","firstname","surname","name",
                "gender","age_group","club","county","region","nation",
                "lead_coach","about","pbs_flat"
            ]
        )
        e_writer = csv.DictWriter(
            fe,
            fieldnames=[
                "athlete_id","name","age_group","club",
                "event","pb_value","pb_year",
                "recent_best_value","recent_best_date","recent_best_venue"
            ]
        )
        a_writer.writeheader(); e_writer.writeheader()

        kept = 0
        for first, last in NAMES:
            print(f"\n=== Searching (Swansea-first): {first} {last} ===")
            matches = staged_search(first, last)
            print(f"Got {len(matches)} candidate(s)")

            for row in matches:
                aid = safe_get(row, "athlete_id")
                if not aid:
                    continue

                details = get_athlete_with_retries(aid)
                if not details:
                    print(f"[WARN] Could not fetch details for athlete_id={aid}")
                    continue

                if not passes_filters(row, details):
                    continue

                # Identity row
                name_combined = f"{safe_get(row,'firstname','')} {safe_get(row,'surname','')}".strip() or f"{first} {last}"
                age_group = safe_get(details, "age_group") or (safe_get(row, "track") or safe_get(row, "road"))

                a_writer.writerow({
                    "queried_firstname": first,
                    "queried_surname": last,
                    "athlete_id": aid,
                    "firstname": safe_get(row, "firstname"),
                    "surname": safe_get(row, "surname"),
                    "name": name_combined,
                    "gender": safe_get(details, "gender"),
                    "age_group": age_group,
                    "club": safe_get(details, "club") or safe_get(row, "club"),
                    "county": safe_get(details, "county"),
                    "region": safe_get(details, "region"),
                    "nation": safe_get(details, "nation"),
                    "lead_coach": safe_get(details, "lead coach") or safe_get(details, "lead_coach"),
                    "about": safe_get(details, "about"),
                    "pbs_flat": join_pbs(safe_get(details, "pb", [])),
                })

                # Per-event summary
                for ev_row in build_event_summary(details):
                    e_writer.writerow({
                        "athlete_id": aid,
                        "name": name_combined,
                        "age_group": age_group,
                        "club": safe_get(details, "club") or safe_get(row, "club"),
                        **ev_row
                    })
                kept += 1
                time.sleep(0.25)

        print(f"\nDone. Wrote:")
        print(f" - Athletes CSV:      {ATHLETES_CSV}")
        print(f" - Event summary CSV: {EVENT_SUMMARY_CSV}")
        print(f"Kept (after filters): {kept}")

if __name__ == "__main__":
    main()
