# app/scraper.py
import sys
import os
import time
import json
import random
import logging
import re
from datetime import datetime, date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Make "app.database" importable
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from power_of_10.athletes import search_athletes, get_athlete
from app.database import (
    add_athlete, 
    add_performance, 
    add_event_summary,
    mark_all_inactive,
    create_tables
)

# ============================== Config =======================================

MAX_WORKERS   = 6
MAX_RETRIES   = 4
BACKOFF       = 1.7
BASE_PAUSE    = 0.25
JITTER        = 0.20

LOG_EVERY     = 50
LOG_VERBOSE   = False
REPORT_NAME   = "scrape_report.json"

MAX_TO_PROCESS = None

# recency windows (configurable via env vars)
ACTIVE_YEARS   = int(os.getenv("ACTIVE_YEARS", "5"))      # active flag if any result in last N years
RECENT_MONTHS  = int(os.getenv("RECENT_MONTHS", "12"))    # event_summaries "recent best" window
SB_MONTHS      = 12        # Season Best: rolling 12-month window (not calendar year)

# --- NEW: search breadth & force-includes ------------------------------------
# Po10 search is fuzzy per page; we query a few club aliases to avoid misses.
CLUB_ALIASES = [
    "Swansea Harriers",
    "Swansea",             # catches some profiles that show "Swansea" in search list
    "Swansea Harriers AC", # seen occasionally
]

# Names we absolutely want to include even if club search misses them.
# (firstname, surname) case-insensitive
ENSURE_NAMES = [
    ("kristian", "jones"),
    ("dafydd", "jones"),
    ("michael", "kallenberg"),
]

# ============================== Logging ======================================

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
os.makedirs(DATA_DIR, exist_ok=True)
LOG_PATH = os.path.join(DATA_DIR, "scraper.log")

logging.basicConfig(
    level=logging.DEBUG if LOG_VERBOSE else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_PATH, mode="w", encoding="utf-8"), logging.StreamHandler()]
)
log = logging.getLogger(__name__)

# ============================== Helpers ======================================

def safe_get(dct, key, default=None):
    try:
        val = dct.get(key, default)
        return val if val not in ("", None) else default
    except Exception:
        return default

YOUTH_TOKENS = ("u13", "u15", "u17", "u20", "under 13", "under 15", "under 17", "under 20", "junior")
MASTERS_TOKENS = ("v35", "v40", "v45", "v50", "v55", "v60", "v65", "v70")

def is_senior_or_masters_male(athlete_row: dict, details: dict) -> bool:
    gender_raw = (safe_get(details, "gender") or safe_get(athlete_row or {}, "sex") or "")
    gender = gender_raw.strip().lower()
    if not gender.startswith("m"):
        return False
    age_raw = (safe_get(details, "age_group")
               or safe_get(athlete_row or {}, "track")
               or safe_get(athlete_row or {}, "road")
               or "")
    age = age_raw.strip().lower()
    if any(tok in age for tok in YOUTH_TOKENS):
        return False
    if any(tok in age for tok in ("sen", "sm", "senior")):
        return True
    if any(tok in age for tok in MASTERS_TOKENS):
        return True
    return True

# ----------- Date/time & performance utils -----------------------------------

_NON_TIME_CHARS = re.compile(r"[^0-9:\.]")

def parse_po10_date(s: str):
    """Accept Po10 styles incl. two-digit and spaced dates."""
    if not s: return None
    s = s.strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%d %b %y", "%d %B %y",
                "%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            continue
    return None

def perf_to_seconds(v):
    if v is None: return None
    if isinstance(v, (int, float)): return float(v)
    s = str(v).strip().lower()
    s = _NON_TIME_CHARS.sub("", s)
    if not s: return None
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

def seconds_to_display(sec):
    if sec is None: return None
    if sec >= 3600:
        h = int(sec // 3600); rem = sec - h * 3600
        m = int(rem // 60); s = rem - m * 60
        return f"{h}:{m:02d}:{s:05.2f}".rstrip("0").rstrip(".")
    m = int(sec // 60); s = sec - m * 60
    return f"{m}:{s:05.2f}".rstrip("0").rstrip(".")

def date_cutoff_months(months: int) -> date:
    return date.today() - timedelta(days=int(months * 30.44))

def date_cutoff_years(years: int) -> date:
    return date.today() - timedelta(days=int(years * 365.25))

def last_result_date(details: dict) -> date | None:
    latest = None
    for p in details.get("performances") or []:
        d = parse_po10_date(safe_get(p, "date"))
        if d and (latest is None or d > latest):
            latest = d
    return latest

def has_recent_result(details: dict, years: int) -> bool:
    cutoff = date_cutoff_years(years)
    for p in details.get("performances") or []:
        d = parse_po10_date(safe_get(p, "date"))
        if d and d >= cutoff:
            return True
    return False

# --- Canonical events (STRICT, split road vs track) --------------------------

CANON_EVENTS_ORDER = [
    "800", "1500", "3000",
    "5000_track", "5k_road",
    "10000_track", "10k_road",
    "half_marathon", "marathon", "parkrun"
]

CANON_TO_LABEL = {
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

_EVENT_PATTERNS = [
    (re.compile(r"\b800m\b|\b800\b", re.I),             "800"),
    (re.compile(r"\b1500m\b|\b1500\b", re.I),           "1500"),
    (re.compile(r"\b3000m\b|\b3[, ]?000m?\b|\b3000\b", re.I), "3000"),
    (re.compile(r"\b5000m\b|\b5[, ]?000m?\b", re.I),    "5000_track"),
    (re.compile(r"\b10000m\b|\b10[, ]?000m?\b", re.I),  "10000_track"),
    (re.compile(r"\b5k\b|\b5\s?km\b|\b5\s?kilomet(re|er)s?\b", re.I),   "5k_road"),
    (re.compile(r"\b10k\b|\b10\s?km\b|\b10\s?kilomet(re|er)s?\b", re.I),"10k_road"),
    (re.compile(r"\bparkrun\b", re.I),                  "parkrun"),
    (re.compile(r"\bhalf(?:\s|-)?marathon\b|\bhm\b", re.I), "half_marathon"),
    (re.compile(r"\bmarathon\b|\bmar\b(?!\w)", re.I),   "marathon"),
]

def classify_event(event_name: str) -> str | None:
    if not event_name:
        return None
    e = event_name.strip().lower()
    
    # Exclude field events (throws, jumps, walks, relays, hurdles, etc.)
    excluded_keywords = [
        'shot', 'discus', 'javelin', 'hammer', 'throw',
        'jump', 'high jump', 'long jump', 'triple jump', 'pole vault',
        'walk', 'race walk', 'racewalking',
        'relay', '4x', '4 x',
        'hurdles', 'steeplechase', 'steeple',
        'heptathlon', 'decathlon', 'pentathlon',
        'weight', 'indoor',
        # Field event abbreviations
        'sp', 'dt', 'jt', 'ht',  # shot put, discus, javelin, hammer
        'hj', 'lj', 'tj', 'pv',  # high jump, long jump, triple jump, pole vault
        'dec', 'hep', 'pent'     # decathlon, heptathlon, pentathlon
    ]
    
    if any(keyword in e for keyword in excluded_keywords):
        return None
    
    # Match running events only
    for pat, canon in _EVENT_PATTERNS:
        if pat.search(e):
            if canon == "5k_road" and not re.search(r"\b5k\b|\b5\s?km\b", e, re.I):
                continue
            if canon == "10k_road" and not re.search(r"\b10k\b|\b10\s?km\b", e, re.I):
                continue
            return canon
    return None

# --- PB & SB builders ---------------------------------------------------------

def build_true_pbs(details: dict) -> dict:
    best_sec = {}
    source_perf = []
    for pb in (details.get("pb") or []):
        canon = classify_event(safe_get(pb, "event"))
        val = perf_to_seconds(safe_get(pb, "value"))
        if not canon or val is None:
            continue
        if canon not in best_sec or val < best_sec[canon]:
            best_sec[canon] = val
    for perf in (details.get("performances") or []):
        canon = classify_event(safe_get(perf, "event"))
        if not canon:
            continue
        sec = perf_to_seconds(safe_get(perf, "value"))
        d = parse_po10_date(safe_get(perf, "date"))
        if sec is None:
            continue
        source_perf.append((canon, sec, d))
        if canon not in best_sec or sec < best_sec[canon]:
            best_sec[canon] = sec
    pb_map = {}
    for canon, sec in best_sec.items():
        year = None
        for c2, s2, d2 in source_perf:
            if c2 == canon and d2 and abs(s2 - sec) < 0.02:
                year = d2.year
                break
        pb_map[canon] = (seconds_to_display(sec), year)
    return pb_map

def sb_for_rolling_window(details: dict, months: int = SB_MONTHS) -> dict:
    """
    Season Best (SB) = best performance in the last N months (rolling window, not calendar year).
    Default is 12 months.
    """
    best = {}
    best_sec = {}
    cutoff = date_cutoff_months(months)
    
    for p in details.get("performances") or []:
        canon = classify_event(safe_get(p, "event"))
        if not canon:
            continue
        d = parse_po10_date(safe_get(p, "date"))
        if not d or d < cutoff:
            continue
        sec = perf_to_seconds(safe_get(p, "value"))
        if sec is None:
            continue
        if canon not in best_sec or sec < best_sec[canon]:
            best_sec[canon] = sec
            best[canon] = (seconds_to_display(sec), d.isoformat(), safe_get(p, "venue"))
    return best

def build_event_summary(details: dict, recent_months: int = RECENT_MONTHS) -> list[dict]:
    true_pbs = build_true_pbs(details)
    cutoff = date_cutoff_months(recent_months)
    recent_best_by_event = {}
    for perf in safe_get(details, "performances", []) or []:
        canon = classify_event(safe_get(perf, "event"))
        if not canon:
            continue
        sec = perf_to_seconds(safe_get(perf, "value"))
        d = parse_po10_date(safe_get(perf, "date"))
        venue = safe_get(perf, "venue") or ""
        if sec is None or not d:
            continue
        if d >= cutoff:
            current = recent_best_by_event.get(canon)
            if (current is None) or (sec < current[0]):
                recent_best_by_event[canon] = (sec, seconds_to_display(sec), d.isoformat(), venue)
    # SB = rolling 12-month window (not calendar year)
    sb_map = sb_for_rolling_window(details, SB_MONTHS)

    rows = []
    for canon in CANON_EVENTS_ORDER:
        pb_disp, pb_year = true_pbs.get(canon, (None, None))
        recent = recent_best_by_event.get(canon)
        sb = sb_map.get(canon)
        rows.append({
            "event": canon,
            "pb_value": pb_disp,
            "pb_year": pb_year,
            "recent_best_value": recent[1] if recent else None,
            "recent_best_date": recent[2] if recent else None,
            "recent_best_venue": recent[3] if recent else None,
            "sb_value": sb[0] if sb else None,
            "sb_date": sb[1] if sb else None,
            "sb_venue": sb[2] if sb else None,
        })
    return rows

# ------------------------- Adaptive batched search ----------------------------

LETTERS = [chr(c) for c in range(ord('a'), ord('z') + 1)]

def _search_try(firstname=None, surname=None, club=None):
    try:
        res = search_athletes(firstname=firstname, surname=surname, club=club)
        time.sleep(0.15 + random.random() * 0.2)
        return res or []
    except Exception as e:
        msg = str(e).lower()
        if "too many athletes" in msg:
            raise RuntimeError("Too many athletes")
        if "no athletes match" in msg:
            return []
        logging.getLogger(__name__).warning(
            f"search_athletes failed for firstname={firstname}, surname={surname}, club={club}: {e}"
        )
        return []

def _split_prefixes(prefix: str, depth_limit: int):
    if len(prefix) >= depth_limit:
        return []
    return [prefix + ch for ch in LETTERS]

def batched_search_multi_clubs(clubs, depth_limit=3):
    """
    Run the adaptive prefix search across several club aliases; dedupe by athlete_id.
    """
    seen_ids = set()
    results = []
    for club in clubs:
        queue = [("surname", p) for p in LETTERS]
        while queue:
            mode, payload = queue.pop(0)
            if mode == "surname":
                surname_prefix = payload
                try:
                    rows = _search_try(firstname=None, surname=surname_prefix, club=club)
                except RuntimeError:
                    next_level = _split_prefixes(surname_prefix, depth_limit)
                    if next_level:
                        queue.extend([("surname", p) for p in next_level])
                    else:
                        queue.extend([("firstname_under_surname", (surname_prefix, p)) for p in LETTERS])
                    continue
            elif mode == "firstname_under_surname":
                surname_prefix, firstname_prefix = payload
                try:
                    rows = _search_try(firstname=firstname_prefix, surname=surname_prefix, club=club)
                except RuntimeError:
                    next_level = _split_prefixes(firstname_prefix, depth_limit)
                    if next_level:
                        queue.extend([("firstname_under_surname", (surname_prefix, p)) for p in next_level])
                    else:
                        log.warning(f"Skipping oversized bucket: club='{club}', surname='{surname_prefix}', firstname='{firstname_prefix}'")
                    continue
            else:
                rows = []
            for r in rows:
                aid = safe_get(r, "athlete_id")
                if not aid or aid in seen_ids:
                    continue
                seen_ids.add(aid)
                results.append(r)
    return results

def ensure_by_names(existing_rows: list[dict], names: list[tuple[str, str]]) -> list[dict]:
    """
    Ensure specific (firstname, surname) appear by doing an extra *name-only* search (no club),
    then filtering by profile club text containing 'swansea'.
    """
    present_ids = {safe_get(r, "athlete_id") for r in existing_rows}
    added = []
    for fn, sn in names:
        rows = _search_try(firstname=fn, surname=sn, club=None)  # broad
        for r in rows:
            aid = safe_get(r, "athlete_id")
            if not aid or aid in present_ids:
                continue
            # Profile check for Swansea in club text (done later when fetching details),
            # but we’ll tentatively add here so we fetch the profile.
            added.append(r)
            present_ids.add(aid)
    if added:
        log.info(f"Force-include by name added {len(added)} candidate(s): {[f'{safe_get(a,'firstname','?')} {safe_get(a,'surname','?')}' for a in added]}")
    return existing_rows + added

# --------------------- Robust get_athlete with retries -----------------------

def get_athlete_safe(athlete_id: str, name: str):
    delay = BASE_PAUSE + random.random() * JITTER
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            details = get_athlete(athlete_id)
            if isinstance(details, dict) and any(k in details for k in ("gender", "age_group", "pb", "performances")):
                return athlete_id, name, details
            else:
                log.warning(f"get_athlete({athlete_id}) unexpected payload (attempt {attempt}).")
        except Exception as e:
            log.warning(f"get_athlete({athlete_id}) attempt {attempt} failed: {e}")
        time.sleep(delay)
        delay *= BACKOFF
    return athlete_id, name, None

# ============================== Main =========================================

def populate_database():
    """Fetch data from Po10 and upsert into DB for Swansea Harriers Senior/Masters Men."""
    print("\n📊 PHASE 1: Database Setup")
    print("-" * 60)
    create_tables()
    print("✓ Tables created/verified")

    if callable(mark_all_inactive):
        try:
            mark_all_inactive()
            print("✓ Marked all athletes as inactive (will update active ones)")
        except Exception as e:
            log.warning(f"mark_all_inactive failed: {e}")

    # 1) Search across club aliases + prefilter
    print("\n🔍 PHASE 2: Searching Power of 10")
    print("-" * 60)
    print("Searching for Swansea Harriers athletes...")
    athletes = batched_search_multi_clubs(CLUB_ALIASES, depth_limit=3)
    log.info(f"Fetched {len(athletes)} Swansea aliases athletes (pre-filter, deduped).")
    print(f"✓ Found {len(athletes)} potential athletes")

    # ensure must-have names even if club search missed them
    athletes = ensure_by_names(athletes, ENSURE_NAMES)

    prefiltered = []
    for r in athletes:
        sex = (safe_get(r, "sex") or "").strip().lower()
        age_hint = (safe_get(r, "track") or safe_get(r, "road") or "").strip().lower()
        if sex.startswith("m"):
            if any(tok in age_hint for tok in ("sen", "sm", "senior", "u23")) or any(tok in age_hint for tok in MASTERS_TOKENS):
                prefiltered.append(r)

    candidates = prefiltered if prefiltered else athletes
    if MAX_TO_PROCESS:
        candidates = candidates[:MAX_TO_PROCESS]

    total = len(candidates)
    log.info(f"Candidates to fetch (Senior/Masters Men hint): {total}")
    print(f"✓ Filtered to {total} Senior/Masters Men candidates")

    # 2) Concurrent fetch
    print("\n👤 PHASE 3: Fetching Athlete Profiles")
    print("-" * 60)
    print(f"Downloading {total} athlete profiles from Power of 10...")
    print("(This will take 5-10 minutes)\n")
    
    futures, results, failed_ids = [], [], []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        for a in candidates:
            athlete_id = safe_get(a, "athlete_id")
            name = f"{safe_get(a, 'firstname', '')} {safe_get(a, 'surname', '')}".strip()
            if not athlete_id:
                continue
            futures.append(pool.submit(get_athlete_safe, athlete_id, name))

        done = 0
        for fut in as_completed(futures):
            done += 1
            athlete_id, name, details = fut.result()
            if details is None:
                failed_ids.append(athlete_id)
            else:
                results.append((athlete_id, name, details))
            if done % LOG_EVERY == 0 or done == total:
                pct = (done / max(1, total)) * 100
                log.info(f"[fetch] {done}/{total} ({pct:0.1f}%) fetched; failures so far: {len(failed_ids)}")

    # 3) Write to DB (upserts, active flag, summaries)
    print("\n💾 PHASE 4: Saving to Database")
    print("-" * 60)
    print(f"Processing {len(results)} athlete profiles...")
    
    counts = {
        "candidates": total,
        "fetched_ok": len(results),
        "failed_fetch_details": len(failed_ids),
        "inserted_athletes": 0,
        "inserted_performances": 0,
        "inserted_event_summaries": 0,
    }

    # Build set of force-included names for club filter bypass
    force_names_lower = {(fn.lower(), sn.lower()) for fn, sn in ENSURE_NAMES}
    
    current_year = date.today().year
    for idx, (athlete_id, name, details) in enumerate(results, start=1):
        if idx % 50 == 0:
            print(f"  Processed {idx}/{len(results)} athletes...")
        # Final club/gender/age filter
        if not is_senior_or_masters_male({"sex": safe_get(details, "gender")}, details):
            continue
        
        club_now = (safe_get(details, "club") or "").lower()
        # Check if this athlete is force-included by name
        name_parts = name.lower().split()
        is_force_included = False
        if len(name_parts) >= 2:
            for fn, sn in force_names_lower:
                if fn in name_parts[0] and sn in name_parts[-1]:
                    is_force_included = True
                    break
        
        # profile must contain 'swansea' somewhere to count (unless force-included)
        if not is_force_included and "swansea" not in club_now:
            continue

        # Active if any result in last ACTIVE_YEARS
        is_active = 1 if has_recent_result(details, years=ACTIVE_YEARS) else 0
        last_dt = last_result_date(details)

        # Simplified athlete data (no pb_*/sb_* columns - those go in event_summaries table)
        athlete_data = {
            "athlete_id": athlete_id,
            "name": name,
            "age_group": safe_get(details, "age_group"),
            "gender": safe_get(details, "gender"),
            "club": safe_get(details, "club"),
            "nation": safe_get(details, "nation"),
            "best_performance": None,  # Legacy field, can be populated if needed
            "last_updated": datetime.now().isoformat(),
            "last_seen": datetime.now().isoformat(),
            "active": is_active,
            "last_result_date": last_dt.isoformat() if last_dt else None,
        }

        try:
            add_athlete(athlete_data)
            counts["inserted_athletes"] += 1
        except Exception as e:
            log.warning(f"add_athlete({athlete_id}) failed: {e}")

        # Raw performances (keep for history/audit)
        for perf in safe_get(details, "performances", []) or []:
            value = safe_get(perf, "value")
            if not value:
                continue
            perf_row = {
                "athlete_id": athlete_id,
                "event": safe_get(perf, "event"),
                "performance": value,
                "date": safe_get(perf, "date"),
                "venue": safe_get(perf, "venue"),
                "meeting": safe_get(perf, "meeting"),
            }
            try:
                add_performance(perf_row)
                counts["inserted_performances"] += 1
            except Exception as e:
                log.warning(f"add_performance({athlete_id}, {perf_row['event']}) failed: {e}")

        # Per-event summaries
        for ev in build_event_summary(details, RECENT_MONTHS):
            try:
                add_event_summary({
                    "athlete_id": athlete_id,
                    "event": ev["event"],
                    "pb_value": ev["pb_value"],
                    "pb_year": ev["pb_year"],
                    "recent_best_value": ev["recent_best_value"],
                    "recent_best_date": ev["recent_best_date"],
                    "recent_best_venue": ev["recent_best_venue"],
                    "sb_value": ev["sb_value"],
                    "sb_date": ev["sb_date"],
                    "sb_venue": ev["sb_venue"],
                })
                counts["inserted_event_summaries"] += 1
            except Exception as e:
                log.warning(f"add_event_summary({athlete_id}, {ev['event']}) failed: {e}")

        if idx % LOG_EVERY == 0 or idx == len(results):
            pct = (idx / max(1, len(results))) * 100
            log.info(f"[write] {idx}/{len(results)} ({pct:0.1f}%) | "
                     f"athletes={counts['inserted_athletes']}, perfs={counts['inserted_performances']}, "
                     f"summaries={counts['inserted_event_summaries']}")

    # 4) Summary report
    print("\n📋 PHASE 5: Generating Report")
    print("-" * 60)
    
    report = {
        "timestamp": datetime.now().isoformat(),
        **counts,
        "max_workers": MAX_WORKERS,
        "base_pause": BASE_PAUSE,
        "jitter": JITTER,
        "log_path": LOG_PATH,
        "active_years": ACTIVE_YEARS,
        "recent_months": RECENT_MONTHS,
    }
    report_path = os.path.join(DATA_DIR, REPORT_NAME)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    log.info("Run complete.")
    
    print("\n" + "=" * 60)
    print("✅ SCRAPER COMPLETED SUCCESSFULLY!")
    print("=" * 60)
    print(f"\n📊 Summary:")
    print(f"   • Athletes inserted: {counts['inserted_athletes']}")
    print(f"   • Performances recorded: {counts['inserted_performances']}")
    print(f"   • Event summaries created: {counts['inserted_event_summaries']}")
    print(f"   • Failed fetches: {counts['failed_fetch_details']}")
    print(f"\n📁 Files created:")
    print(f"   • Database: data/swansea_harriers.db")
    print(f"   • Log: {LOG_PATH}")
    print(f"   • Report: {report_path}")
    print("\n🚀 Ready to run: python run.py")
    for k, v in counts.items():
        log.info(f"{k}: {v}")
    log.info(f"Wrote report to {os.path.abspath(report_path)}")


# ============================ CLI entrypoint =================================

if __name__ == "__main__":
    print("=" * 60)
    print("SCRAPER STARTING...")
    print("=" * 60)
    try:
        populate_database()
    except Exception as e:
        print(f"\n❌ FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
        raise
