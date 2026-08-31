"""
agents/geo_agent.py
Job 1 — fetch and cache all Indian state districts from Wikipedia
Job 2 — detect state and district from article text
Job 3 — build live search queries for selected state/district

FIXED: District noise filter — removes garbage like "New", 
"Government of Odisha", "List", "See also" from district list.
"""

import os
import sys
import re
import json
import time
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
import settings

logger = logging.getLogger(__name__)

# ── State keyword alternates ──────────────────────────────────
STATE_KEYWORDS = {
    "Andhra Pradesh":     ["andhra pradesh", "andhra", "amaravati", "vijayawada"],
    "Arunachal Pradesh":  ["arunachal pradesh", "arunachal", "itanagar"],
    "Assam":              ["assam", "guwahati", "dispur"],
    "Bihar":              ["bihar", "patna"],
    "Chhattisgarh":       ["chhattisgarh", "raipur"],
    "Goa":                ["goa", "panaji"],
    "Gujarat":            ["gujarat", "gandhinagar", "ahmedabad", "surat"],
    "Haryana":            ["haryana", "chandigarh", "gurugram", "faridabad"],
    "Himachal Pradesh":   ["himachal pradesh", "himachal", "shimla", "manali"],
    "Jharkhand":          ["jharkhand", "ranchi", "jamshedpur"],
    "Karnataka":          ["karnataka", "bengaluru", "bangalore", "mysuru"],
    "Kerala":             ["kerala", "thiruvananthapuram", "kochi", "kozhikode"],
    "Madhya Pradesh":     ["madhya pradesh", "bhopal", "indore"],
    "Maharashtra":        ["maharashtra", "mumbai", "pune", "nagpur"],
    "Manipur":            ["manipur", "imphal"],
    "Meghalaya":          ["meghalaya", "shillong"],
    "Mizoram":            ["mizoram", "aizawl"],
    "Nagaland":           ["nagaland", "kohima"],
    "Odisha":             ["odisha", "orissa", "odia", "bhubaneswar",
                           "cuttack", "odishatv", "orissapost",
                           "ଓଡ଼ିଶା", "ଭୁବନେଶ୍ୱର"],
    "Punjab":             ["punjab", "ludhiana", "amritsar", "chandigarh"],
    "Rajasthan":          ["rajasthan", "jaipur", "jodhpur", "udaipur"],
    "Sikkim":             ["sikkim", "gangtok"],
    "Tamil Nadu":         ["tamil nadu", "chennai", "madurai", "coimbatore"],
    "Telangana":          ["telangana", "hyderabad", "warangal"],
    "Tripura":            ["tripura", "agartala"],
    "Uttar Pradesh":      ["uttar pradesh", "lucknow", "kanpur", "varanasi",
                           "prayagraj", "agra", "noida"],
    "Uttarakhand":        ["uttarakhand", "dehradun", "haridwar", "rishikesh"],
    "West Bengal":        ["west bengal", "kolkata", "howrah", "siliguri"],
    "Delhi":              ["delhi", "new delhi", "ndmc"],
    "Jammu and Kashmir":  ["jammu", "kashmir", "srinagar", "jammu and kashmir"],
    "Ladakh":             ["ladakh", "leh", "kargil"],
    "Puducherry":         ["puducherry", "pondicherry"],
}


# ════════════════════════════════════════════════════════════
# DISTRICT NOISE FILTER — THE FIX
# ════════════════════════════════════════════════════════════

# Words that are NEVER valid district names
_NOISE_WORDS = {
    # generic words
    "new", "old", "north", "south", "east", "west", "central",
    "upper", "lower", "greater", "inner", "outer",
    # wiki/table noise
    "list", "see", "also", "note", "ref", "references",
    "external", "links", "further", "reading", "portal",
    "category", "template", "file", "image", "thumb",
    # government/admin noise
    "government", "ministry", "department", "office",
    "district", "state", "area", "population", "headquarters",
    "region", "zone", "division", "taluk", "tehsil", "block",
    "municipal", "corporation", "council", "panchayat",
    "collector", "commissioner", "administration",
    # common english noise
    "india", "indian", "national", "total", "census",
    "according", "however", "therefore", "although",
    "district", "town", "city", "village", "rural", "urban",
    "km", "sq", "km2", "population", "literacy",
    # single common words that slip through
    "the", "and", "for", "with", "from", "that", "this",
    "which", "where", "when", "all", "its", "has", "not",
}

# Phrases that are NEVER valid district names (substring match)
_NOISE_PHRASES = [
    "government of",
    "ministry of",
    "district of",
    "state of",
    "union territory",
    "see also",
    "external link",
    "list of",
    "category:",
    "wikipedia",
    "retrieved",
    "archived",
    "official website",
    "isbn",
    "doi:",
    "pp.",
]

# Valid Indian district name pattern:
# - Starts with capital letter
# - 3 to 30 characters
# - Only letters and spaces (no numbers, no special chars)
# - Maximum 4 words (no district has 5+ words)
_VALID_DISTRICT_PATTERN = re.compile(
    r'^[A-Z][a-zA-Z]+([\s][A-Z][a-zA-Z]+){0,3}$'
)


def _is_valid_district(name: str, state: str) -> bool:
    """
    Check if a name is a valid Indian district name.
    Returns True only if passes ALL filters.
    """
    name = name.strip()

    # must be 3-30 chars
    if len(name) < 3 or len(name) > 30:
        return False

    # must match valid pattern (starts capital, letters+spaces only)
    if not _VALID_DISTRICT_PATTERN.match(name):
        return False

    # must not be a noise word (single word check)
    if name.lower() in _NOISE_WORDS:
        return False

    # must not contain any noise phrase
    name_lower = name.lower()
    for phrase in _NOISE_PHRASES:
        if phrase in name_lower:
            return False

    # must not be same as state name
    if name.lower() == state.lower():
        return False

    # must not be all uppercase (abbreviation like "IMD", "BJP")
    if name == name.upper() and len(name) <= 5:
        return False

    # must not end with noise suffixes
    noise_suffixes = [
        "abad", "ganj",  # these are valid for some districts, keep them
    ]
    # actually these are valid Indian place suffixes — keep them

    # must not start with numbers or special chars
    if not name[0].isalpha():
        return False

    # minimum 2 meaningful letters after first char
    letters = re.sub(r'\s', '', name)
    if len(letters) < 3:
        return False

    return True


def _clean_district_list(districts: list, state: str) -> list:
    """
    Remove all noise from extracted district list.
    Returns clean list of valid district names only.
    """
    clean   = []
    seen    = set()

    for name in districts:
        name = name.strip()
        name = re.sub(r'\s+', ' ', name)  # collapse spaces

        if name in seen:
            continue

        if _is_valid_district(name, state):
            clean.append(name)
            seen.add(name)

    return clean


# ════════════════════════════════════════════════════════════
# JOB 1 — DISTRICT CACHE
# ════════════════════════════════════════════════════════════

def _fetch_districts_wikipedia(state: str) -> list:
    """
    Fetch all districts for one Indian state from Wikipedia API.
    Returns clean list of district names or empty list if failed.
    """
    try:
        import urllib.request
        import urllib.parse

        title = f"List of districts of {state}"
        url   = (
            "https://en.wikipedia.org/w/api.php?"
            f"action=query&titles={urllib.parse.quote(title)}"
            "&prop=revisions&rvprop=content&format=json&rvslots=main"
        )
        req = urllib.request.Request(
            url, headers={"User-Agent": "NewsAIAgent/1.0"})

        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())

        pages   = data.get("query", {}).get("pages", {})
        content = ""
        for page in pages.values():
            slots   = page.get("revisions", [{}])[0].get("slots", {})
            content = slots.get("main", {}).get("*", "")
            break

        # extract district names from wiki table
        raw_districts = []
        seen          = set()

        # Pattern 1: wiki links like [[Puri district]] or [[Puri]]
        pattern1 = re.compile(
            r'\[\[([A-Z][a-zA-Z\s]+?)(?:\s+district)?\]\]'
        )
        # Pattern 2: table cells like | Puri |
        pattern2 = re.compile(
            r'^\|\s*([A-Z][a-zA-Z\s]{3,25})\s*\|',
            re.MULTILINE,
        )

        for match in pattern1.findall(content):
            name = match.strip()
            name = re.sub(r'\s+', ' ', name)
            if name not in seen:
                raw_districts.append(name)
                seen.add(name)

        for match in pattern2.findall(content):
            name = match.strip()
            name = re.sub(r'\s+', ' ', name)
            if name not in seen:
                raw_districts.append(name)
                seen.add(name)

        # ── APPLY NOISE FILTER ────────────────────────────────
        clean = _clean_district_list(raw_districts, state)

        return clean if len(clean) >= 3 else []

    except Exception as e:
        logger.debug(f"[geo] Wikipedia fetch failed for {state}: {e}")
        return []


def load_districts() -> dict:
    """
    Load districts from cache file.
    If cache does not exist, fetch from Wikipedia and save.
    Returns: {state_name: [district1, district2, ...]}
    """
    os.makedirs(os.path.dirname(settings.DISTRICTS_CACHE), exist_ok=True)

    # load from cache if exists
    if os.path.exists(settings.DISTRICTS_CACHE):
        try:
            with open(settings.DISTRICTS_CACHE, "r", encoding="utf-8") as f:
                cache = json.load(f)

            # ── CLEAN EXISTING CACHE ON LOAD ──────────────────
            # This fixes any noise already in old cache files
            changed = False
            for state, districts in cache.items():
                clean = _clean_district_list(districts, state)
                if len(clean) != len(districts):
                    logger.info(
                        f"[geo] Cleaned {state}: "
                        f"{len(districts)} → {len(clean)} districts"
                    )
                    cache[state] = clean
                    changed = True

            # save cleaned cache back
            if changed:
                with open(settings.DISTRICTS_CACHE, "w",
                          encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False, indent=2)
                logger.info("[geo] Cache cleaned and saved")

            total = sum(len(v) for v in cache.values())
            logger.info(
                f"[geo] Loaded {len(cache)} states, "
                f"{total} districts from cache"
            )
            return cache

        except Exception:
            pass

    # build cache from Wikipedia
    print("[geo] Building district cache from Wikipedia — runs once only...")
    cache = {}

    for state in settings.INDIAN_STATES:
        print(f"  Fetching districts for {state}...", end=" ")
        districts = _fetch_districts_wikipedia(state)
        if districts:
            cache[state] = districts
            print(f"{len(districts)} found")
        else:
            cache[state] = []
            print("none found — will use state-level only")
        time.sleep(0.5)

    # save to cache
    try:
        with open(settings.DISTRICTS_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        total = sum(len(v) for v in cache.values())
        print(f"[geo] Cache saved — {len(cache)} states, {total} districts")
    except Exception as e:
        print(f"[geo] Could not save cache: {e}")

    return cache


def get_districts_for_state(state: str) -> list:
    """Return district list for a given state."""
    cache = load_districts()
    return cache.get(state, [])


def refresh_cache():
    """Force refresh district cache by deleting and rebuilding."""
    if os.path.exists(settings.DISTRICTS_CACHE):
        os.remove(settings.DISTRICTS_CACHE)
        print("[geo] Cache deleted — rebuilding...")
    return load_districts()


# ════════════════════════════════════════════════════════════
# JOB 2 — DETECT STATE AND DISTRICT FROM TEXT
# ════════════════════════════════════════════════════════════

def detect_state(text: str) -> str:
    """
    Detect Indian state from article text.
    Returns state name or empty string.
    """
    text_lower = text.lower()

    for state, keywords in STATE_KEYWORDS.items():
        for kw in keywords:
            if kw in text_lower:
                return state

    return ""


def detect_district(text: str, state: str) -> str:
    """
    Detect district from article text given a known state.
    Returns district name or empty string.
    """
    if not state:
        return ""

    districts  = get_districts_for_state(state)
    text_lower = text.lower()

    # longer district names first to avoid partial matches
    districts_sorted = sorted(districts, key=len, reverse=True)

    for district in districts_sorted:
        pattern = r'\b' + re.escape(district.lower()) + r'\b'
        if re.search(pattern, text_lower):
            return district

    return ""


def enrich_article(article: dict) -> dict:
    """
    Add state and district fields to one article.
    Uses title + content for detection.
    """
    text = f"{article.get('title', '')} {article.get('content', '')}"

    # use geo hint from source if available
    geo_hint = article.get("geo_hint", "")
    state    = ""

    if geo_hint and geo_hint in settings.INDIAN_STATES:
        state = geo_hint
    else:
        state = detect_state(text)

    district = detect_district(text, state)

    article["state"]    = state
    article["district"] = district
    return article


def enrich_articles(articles: list) -> list:
    """Add state and district to a list of articles."""
    enriched = []
    for art in articles:
        enriched.append(enrich_article(art))
    return enriched


# ════════════════════════════════════════════════════════════
# JOB 3 — BUILD LIVE SEARCH QUERIES
# ════════════════════════════════════════════════════════════

def build_search_queries(state: str, district: str = "",
                         domain: str = "") -> list:
    """
    Build live search queries for a given state/district/domain.
    These are used by fetcher_agent for live search.

    Examples:
      state=Odisha, district=Puri, domain=Crime
      → ["Odisha Puri crime news today",
         "Odisha Puri news today",
         "Puri Odisha latest news"]
    """
    queries  = []
    location = f"{state} {district}".strip() if district else state

    if domain and domain != "All":
        domain_clean = domain.lower().replace(" / ", " ")
        queries.append(f"{location} {domain_clean} news today")

    queries.append(f"{location} news today")
    queries.append(f"{location} latest news")

    if district:
        queries.append(f"{district} {state} news")

    return queries


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 50)
    print("GEO AGENT — SELF TEST (with noise filter)")
    print("=" * 50)

    # ── TEST 1: Noise filter directly ────────────────────────
    print("\nTest 1 — Noise filter (should ALL be INVALID):")
    noise_samples = [
        "New",
        "Government of Odisha",
        "List",
        "See Also",
        "External Links",
        "North",
        "South",
        "Administration",
        "Municipal Corporation",
        "District",
        "State",
        "India",
        "National",
        "IMD",
        "BJP",
        "The",
        "And",
        "Population",
        "Census",
        "Headquarters",
    ]
    all_blocked = True
    for name in noise_samples:
        valid = _is_valid_district(name, "Odisha")
        status = "BLOCKED ✓" if not valid else "PASSED ✗ (BUG!)"
        if valid:
            all_blocked = False
        print(f"  [{status}] '{name}'")

    print(f"\n  Result: {'ALL BLOCKED ✓' if all_blocked else 'SOME LEAKED ✗'}")

    # ── TEST 2: Valid districts should PASS ───────────────────
    print("\nTest 2 — Valid districts (should ALL be VALID):")
    valid_samples = [
        ("Puri",            "Odisha"),
        ("Cuttack",         "Odisha"),
        ("Ganjam",          "Odisha"),
        ("Kendrapara",      "Odisha"),
        ("Mayurbhanj",      "Odisha"),
        ("Mumbai",          "Maharashtra"),
        ("Pune",            "Maharashtra"),
        ("East Godavari",   "Andhra Pradesh"),
        ("West Champaran",  "Bihar"),
        ("South Garo Hills","Meghalaya"),
    ]
    all_valid = True
    for name, state in valid_samples:
        valid = _is_valid_district(name, state)
        status = "VALID ✓" if valid else "BLOCKED ✗ (BUG!)"
        if not valid:
            all_valid = False
        print(f"  [{status}] '{name}' ({state})")

    print(f"\n  Result: {'ALL VALID ✓' if all_valid else 'SOME BLOCKED ✗'}")

    # ── TEST 3: State detection ───────────────────────────────
    print("\nTest 3 — State detection:")
    state_tests = [
        ("Flood hits Puri district in Odisha",        "Odisha"),
        ("Mumbai rains cause flooding in Maharashtra", "Maharashtra"),
        ("Delhi air quality worsens this week",        "Delhi"),
        ("CM of Kerala inaugurates new highway",       "Kerala"),
        ("Earthquake hits Manipur",                    "Manipur"),
    ]
    for text, expected in state_tests:
        detected = detect_state(text)
        status   = "PASS" if detected == expected else "FAIL"
        print(f"  [{status}] '{text[:50]}' → {detected}")

    # ── TEST 4: Load districts with noise filter ──────────────
    print("\nTest 4 — District cache (noise filtered):")
    districts = get_districts_for_state("Odisha")
    print(f"  Odisha districts: {len(districts)}")

    # check for known noise in result
    known_noise = ["New", "Government", "List", "See", "North",
                   "South", "Administration", "Municipal"]
    found_noise = [d for d in districts
                   if any(n.lower() in d.lower() for n in known_noise)]
    if found_noise:
        print(f"  ⚠ Noise still present: {found_noise}")
    else:
        print(f"  ✓ No noise detected in district list")

    if districts:
        print(f"  Sample (first 10): {districts[:10]}")

    # ── TEST 5: Search query builder ─────────────────────────
    print("\nTest 5 — Search query builder:")
    queries = build_search_queries("Odisha", "Puri", "Crime")
    for q in queries:
        print(f"  → {q}")

    print("\ngeo_agent OK")













































