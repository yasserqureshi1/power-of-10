# app/scraper.py

"""
This script is responsible for fetching athlete data from the Power of 10 website
and populating the SQLite database with relevant information for Swansea Harriers
Senior/Masters Men. It performs the following tasks:

1. **Search and Filter Athletes**:
   - Searches for athletes using club aliases (e.g., "Swansea Harriers").
   - Filters athletes to include only Senior/Masters Men based on gender and age group.

2. **Fetch Athlete Details**:
   - Retrieves detailed information for each athlete, including performances, personal bests (PBs),
     seasonal bests (SBs), and event summaries.

3. **Database Population**:
   - Inserts or updates athlete details, performances, and event summaries into the database.
   - Marks athletes as active/inactive based on recent results.

4. **Error Handling and Logging**:
   - Handles retries for failed requests.
   - Logs progress and writes a summary report at the end of the run.

**Known Issue**:
- Some athletes (e.g., shot-putters or field event throwers) are being incorrectly categorized
  into distance events like 5k or 5000m. This is likely due to insufficient filtering when
  classifying events or performances. Improvements are suggested in the relevant sections.
"""

import sys
import os
import time
import json
import random
import logging
import re
from datetime import datetime, date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

# Make "app.database" importable
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from power_of_10.athletes import search_athletes, get_athlete
from app.database import add_athlete, add_performance, create_tables

# Optional helpers; ignore if absent
try:
    from app.database import mark_all_inactive
except Exception:
    mark_all_inactive = None
try:
    from app.database import add_event_summary
except Exception:
    def add_event_summary(row: dict):
        raise RuntimeError("add_event_summary() missing. Update app/database.py as per instructions.")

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

# Recency windows
ACTIVE_YEARS   = 5         # Active flag if any result in last 5 years
RECENT_MONTHS  = 24        # Event summaries "recent best" window (24 months)

# Club aliases for searching
CLUB_ALIASES = [
    "Swansea Harriers",
    "Swansea",
    "Swansea Harriers AC",
]

# Names to ensure inclusion even if club search misses them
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
    """
    Safely retrieve a value from a dictionary, returning a default if the key is missing.
    """
    try:
        val = dct.get(key, default)
        return val if val not in ("", None) else default
    except Exception:
        return default

YOUTH_TOKENS = ("u13", "u15", "u17", "u20", "under 13", "under 15", "under 17", "under 20", "junior")
MASTERS_TOKENS = ("v35", "v40", "v45", "v50", "v55")

def is_senior_or_masters_male(athlete_row: dict, details: dict) -> bool:
    """
    Determine if an athlete is a Senior or Masters Male based on gender and age group.
    """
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
    return False

# ============================== Event Classification =========================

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
    """
    Classify an event name into a canonical event category.
    """
    if not event_name:
        return None
    e = event_name.strip()
    for pat, canon in _EVENT_PATTERNS:
        if pat.search(e):
            if canon == "5k_road" and not re.search(r"\b5k\b|\b5\s?km\b", e, re.I):
                continue
            if canon == "10k_road" and not re.search(r"\b10k\b|\b10\s?km\b", e, re.I):
                continue
            return canon
    return None

# ============================== Known Issue: Data Mismatch ===================
# The `classify_event` function may incorrectly classify events if the event name
# contains ambiguous or misleading text. For example, a shot-putter's performance
# might be misclassified as a 5k event if the event name contains "5k" in an unrelated
# context. To address this:
# - Add stricter validation rules for event classification.
# - Cross-check event names with the athlete's discipline (e.g., track vs. field).
# ============================================================================

# ============================== Main =========================================

def populate_database():
    """
    Fetch data from Power of 10 and populate the database for Swansea Harriers
    Senior/Masters Men. This includes:
    - Searching for athletes.
    - Fetching detailed athlete data.
    - Classifying events and filtering irrelevant data.
    - Writing athlete details, performances, and event summaries to the database.
    """
    create_tables()

    if callable(mark_all_inactive):
        try:
            mark_all_inactive()
        except Exception as e:
            log.warning(f"mark_all_inactive failed: {e}")

    # Search for athletes
    athletes = batched_search_multi_clubs(CLUB_ALIASES, depth_limit=3)
    log.info(f"Fetched {len(athletes)} Swansea aliases athletes (pre-filter, deduped).")

    # Ensure must-have names are included
    athletes = ensure_by_names(athletes, ENSURE_NAMES)

    # Filter athletes to include only Senior/Masters Men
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

    # Fetch athlete details and write to the database
    # (See the rest of the function for detailed implementation.)
    # ...

# ============================ CLI entrypoint =================================

if __name__ == "__main__":
    populate_database()