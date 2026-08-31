"""
agents/emergency_zone.py
When emergency detected — automatically shows:
  - Which districts are affected
  - Day by day progression
  - Relief contacts from official sources
  - All verified articles in one place
  - Severity map across districts
"""

import os
import sys
import re
from datetime import datetime, timedelta
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import settings


# ── Official relief contacts ──────────────────────────────────
RELIEF_CONTACTS = {
    "Odisha": {
        "helpline":    "1070",
        "ndrf":        "9711077372",
        "sdrf":        "0674-2534177",
        "health":      "104",
        "police":      "100",
        "fire":        "101",
        "osdma":       "0674-2534177",
        "description": "Odisha State Disaster Management Authority",
    },
    "Maharashtra": {
        "helpline":    "1077",
        "ndrf":        "9711077372",
        "health":      "104",
        "police":      "100",
        "fire":        "101",
        "description": "Maharashtra Disaster Management",
    },
    "Kerala": {
        "helpline":    "1077",
        "ndrf":        "9711077372",
        "health":      "104",
        "police":      "100",
        "fire":        "101",
        "description": "Kerala State Disaster Management",
    },
    "Tamil Nadu": {
        "helpline":    "1077",
        "ndrf":        "9711077372",
        "health":      "104",
        "police":      "100",
        "fire":        "101",
        "description": "Tamil Nadu Disaster Management",
    },
    "default": {
        "helpline":    "1077",
        "ndrf":        "9711077372",
        "health":      "104",
        "police":      "100",
        "ambulance":   "108",
        "fire":        "101",
        "description": "National Emergency Helplines",
    },
}

# ── Casualty pattern ──────────────────────────────────────────
_NUM_PATTERN = re.compile(
    r'\b(\d+)\s*(killed|dead|died|missing|injured|evacuated|affected|rescued)\b',
    re.IGNORECASE,
)


# ════════════════════════════════════════════════════════════
# STEP 1 — FIND ACTIVE EMERGENCIES
# ════════════════════════════════════════════════════════════

def get_active_emergencies(
    state: str = "",
    days:  int = 7,
) -> list:
    """
    Get all active emergency articles from DB + live search.
    Returns list sorted by severity then date.
    """
    import db
    articles = db.get_articles(
        state           = state or None,
        days            = days,
        emergency_only  = True,
        limit           = 200,
    )

    # also live search for breaking emergencies
    try:
        from agents.fetcher_agent import live_search
        location = state or "India"
        queries  = [
            f"{location} emergency alert today",
            f"{location} disaster relief today",
            f"{location} cyclone flood earthquake today",
        ]
        live = live_search(queries[:2], max_per_query=5)
        live_emerg = [
            a for a in live
            if any(kw in a.get("title","").lower()
                   for kw in [
                       "emergency","disaster","flood",
                       "cyclone","earthquake","killed",
                       "dead","rescue","alert","warning",
                   ])
        ]
        seen = {a.get("url","") for a in articles}
        for a in live_emerg:
            if a.get("url","") not in seen:
                a["is_emergency"] = True
                a["severity"]     = "B"
                articles.append(a)
                seen.add(a.get("url",""))
    except Exception as e:
        print(f"[emergency_zone] Live search error: {e}")

    # sort severity A first then B then by date
    articles.sort(key=lambda x: (
        0 if x.get("severity") == "A" else 1,
        x.get("pub_date",""),
    ))

    print(f"[emergency_zone] Found {len(articles)} "
          f"emergency articles")
    return articles


# ════════════════════════════════════════════════════════════
# STEP 2 — MAP AFFECTED DISTRICTS
# ════════════════════════════════════════════════════════════

def map_affected_districts(
    articles: list,
    state:    str = "",
) -> dict:
    """
    Find which districts are affected based on article text.
    Returns dict of district -> impact data.
    """
    district_data = defaultdict(lambda: {
        "articles":   [],
        "severity_a": 0,
        "severity_b": 0,
        "casualties": 0,
        "sources":    set(),
    })

    # get district list for state
    districts = []
    if state:
        try:
            from agents.geo_agent import get_districts_for_state
            raw = get_districts_for_state(state)
            # clean noise
            districts = [
                d for d in raw
                if len(d) > 2
                and d not in {
                    state, "India",
                    f"Government of {state}",
                }
            ]
        except Exception:
            pass

    for art in articles:
        text = f"{art.get('title','')} " \
               f"{art.get('content','')}".lower()

        # check article's district field first
        art_district = art.get("district","")
        if art_district and len(art_district) > 2:
            district_data[art_district]["articles"].append(art)
            if art.get("severity") == "A":
                district_data[art_district]["severity_a"] += 1
            else:
                district_data[art_district]["severity_b"] += 1
            district_data[art_district]["sources"].add(
                art.get("source",""))

            # extract casualties
            for match in _NUM_PATTERN.finditer(
                f"{art.get('title','')} "
                f"{art.get('content','')}"
            ):
                n = int(match.group(1))
                if n > district_data[art_district]["casualties"]:
                    district_data[art_district]["casualties"] = n
            continue

        # scan text for district names
        for district in districts:
            if district.lower() in text:
                district_data[district]["articles"].append(art)
                if art.get("severity") == "A":
                    district_data[district]["severity_a"] += 1
                else:
                    district_data[district]["severity_b"] += 1
                district_data[district]["sources"].add(
                    art.get("source",""))

                for match in _NUM_PATTERN.finditer(
                    f"{art.get('title','')} "
                    f"{art.get('content','')}"
                ):
                    n = int(match.group(1))
                    if n > district_data[district]["casualties"]:
                        district_data[district]["casualties"] = n
                break

    # convert sets to lists
    result = {}
    for dist, data in district_data.items():
        if data["articles"]:
            result[dist] = {
                **data,
                "sources":    list(data["sources"]),
                "impact":     (
                    "CRITICAL" if data["severity_a"] >= 2
                    else "HIGH" if data["severity_a"] >= 1
                    else "MODERATE"
                ),
            }

    # sort by impact severity
    sorted_result = dict(sorted(
        result.items(),
        key=lambda x: (
            0 if x[1]["impact"] == "CRITICAL" else
            1 if x[1]["impact"] == "HIGH" else 2,
            -len(x[1]["articles"]),
        )
    ))

    return sorted_result


# ════════════════════════════════════════════════════════════
# STEP 3 — EMERGENCY PROGRESSION TIMELINE
# ════════════════════════════════════════════════════════════

def build_emergency_timeline(
    articles: list,
    days:     int = 7,
) -> list:
    """
    Build day by day emergency progression.
    Shows how emergency developed over time.
    """
    today   = datetime.utcnow().date()
    by_date = defaultdict(list)

    for art in articles:
        date = art.get("pub_date","")[:10]
        if date:
            by_date[date].append(art)

    timeline = []
    for i in range(days - 1, -1, -1):
        date     = (today - timedelta(days=i)).isoformat()
        day_arts = by_date.get(date, [])
        if not day_arts:
            continue

        sev_a   = sum(
            1 for a in day_arts if a.get("severity") == "A")
        sev_b   = sum(
            1 for a in day_arts if a.get("severity") == "B")
        sources = list(set(
            a.get("source","") for a in day_arts))

        # get max casualties for day
        max_cas = 0
        for art in day_arts:
            for match in _NUM_PATTERN.finditer(
                f"{art.get('title','')} "
                f"{art.get('content','')}"
            ):
                n = int(match.group(1))
                if n > max_cas:
                    max_cas = n

        try:
            dt    = datetime.strptime(date, "%Y-%m-%d")
            today_dt = datetime.utcnow().date()
            if dt.date() == today_dt:
                label = "Today"
            elif dt.date() == today_dt - timedelta(days=1):
                label = "Yesterday"
            else:
                label = dt.strftime("%a %b %d")
        except Exception:
            label = date

        timeline.append({
            "date":       date,
            "label":      label,
            "articles":   day_arts,
            "count":      len(day_arts),
            "severity_a": sev_a,
            "severity_b": sev_b,
            "sources":    sources,
            "casualties": max_cas,
        })

    return timeline


# ════════════════════════════════════════════════════════════
# STEP 4 — GET RELIEF CONTACTS
# ════════════════════════════════════════════════════════════

def get_relief_contacts(state: str = "") -> dict:
    """Get relief contacts for a state."""
    return RELIEF_CONTACTS.get(
        state,
        RELIEF_CONTACTS["default"],
    )


# ════════════════════════════════════════════════════════════
# STEP 5 — EXTRACT KEY STATS
# ════════════════════════════════════════════════════════════

def extract_emergency_stats(articles: list) -> dict:
    """Extract key statistics from emergency articles."""
    total_casualties = 0
    evacuated        = 0
    rescued          = 0
    districts_hit    = set()
    severity_a_count = 0
    severity_b_count = 0

    for art in articles:
        text = f"{art.get('title','')} {art.get('content','')}"

        if art.get("severity") == "A":
            severity_a_count += 1
        elif art.get("severity") == "B":
            severity_b_count += 1

        if art.get("district"):
            districts_hit.add(art["district"])

        for match in _NUM_PATTERN.finditer(text):
            n    = int(match.group(1))
            word = match.group(2).lower()
            if word in ("killed","dead","died"):
                if n > total_casualties:
                    total_casualties = n
            elif word == "evacuated":
                if n > evacuated:
                    evacuated = n
            elif word == "rescued":
                if n > rescued:
                    rescued = n

    return {
        "total_articles":  len(articles),
        "severity_a":      severity_a_count,
        "severity_b":      severity_b_count,
        "casualties":      total_casualties,
        "evacuated":       evacuated,
        "rescued":         rescued,
        "districts_hit":   len(districts_hit),
        "districts":       list(districts_hit),
    }


# ════════════════════════════════════════════════════════════
# MAIN FUNCTION
# ════════════════════════════════════════════════════════════

def get_emergency_zone(
    state: str = "",
    days:  int = 7,
) -> dict:
    """
    Main entry point for Emergency Impact Zone.
    Returns complete emergency intelligence.
    """
    print(f"\n[emergency_zone] Building emergency zone "
          f"for state={state or 'All India'} days={days}")

    # step 1 — get all emergency articles
    articles = get_active_emergencies(state, days)

    if not articles:
        return {
            "active":    False,
            "message":   "No active emergencies detected.",
            "articles":  [],
            "districts": {},
            "timeline":  [],
            "contacts":  get_relief_contacts(state),
            "stats":     {},
        }

    # step 2 — map affected districts
    districts = map_affected_districts(articles, state)

    # step 3 — build timeline
    timeline = build_emergency_timeline(articles, days)

    # step 4 — get relief contacts
    contacts = get_relief_contacts(state)

    # step 5 — extract stats
    stats = extract_emergency_stats(articles)

    print(f"[emergency_zone] Active emergencies: "
          f"{len(articles)} articles, "
          f"{len(districts)} districts affected")

    return {
        "active":    True,
        "articles":  articles,
        "districts": districts,
        "timeline":  timeline,
        "contacts":  contacts,
        "stats":     stats,
        "state":     state,
    }


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("EMERGENCY ZONE — SELF TEST")
    print("=" * 50)

    result = get_emergency_zone(state="Odisha", days=7)

    print(f"\nActive       : {result['active']}")
    print(f"Articles     : {len(result['articles'])}")
    print(f"Districts    : {len(result['districts'])}")

    if result["districts"]:
        print("\nAffected districts:")
        for dist, data in result["districts"].items():
            print(f"  {dist:<20} "
                  f"impact={data['impact']:<10} "
                  f"articles={len(data['articles'])} "
                  f"casualties={data['casualties']}")

    print("\nTimeline:")
    for day in result["timeline"]:
        print(f"  {day['label']:<12} "
              f"{day['count']} articles "
              f"A:{day['severity_a']} "
              f"B:{day['severity_b']} "
              f"casualties:{day['casualties']}")

    print("\nRelief contacts:")
    contacts = result["contacts"]
    for k, v in contacts.items():
        if k != "description":
            print(f"  {k:<12} : {v}")

    stats = result["stats"]
    print(f"\nStats:")
    print(f"  Severity A : {stats.get('severity_a',0)}")
    print(f"  Severity B : {stats.get('severity_b',0)}")
    print(f"  Casualties : {stats.get('casualties',0)}")
    print(f"  Evacuated  : {stats.get('evacuated',0)}")
    print(f"  Districts  : {stats.get('districts_hit',0)}")

    print("\nemergency_zone OK")