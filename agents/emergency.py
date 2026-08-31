"""
agents/emergency.py
Agentic emergency detection — works for all Indian languages automatically.
Chain: Groq → Gemini → keyword fallback
Groq/Gemini read any language (Odia, Hindi, Tamil, Bengali etc.)
No hardcoded language keywords needed.
"""

import os
import sys
import re
import json
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
import settings

# ── Groq ─────────────────────────────────────────────────────
try:
    from groq import Groq
    GROQ_OK = True
except ImportError:
    GROQ_OK = False

# ── Gemini ───────────────────────────────────────────────────
try:
    import google.generativeai as genai
    GEMINI_OK = True
except ImportError:
    GEMINI_OK = False

# ── Key rotation ──────────────────────────────────────────────
_groq_index      = 0
_gemini_index    = 0
_groq_cooldown   = {}
_gemini_cooldown = {}


def _next_groq_key() -> str:
    global _groq_index
    keys = settings.GROQ_API_KEYS
    for _ in range(len(keys)):
        key = keys[_groq_index % len(keys)]
        _groq_index += 1
        if time.time() > _groq_cooldown.get(key, 0):
            return key
    return keys[0]


def _next_gemini_key() -> str:
    global _gemini_index
    keys = settings.GEMINI_API_KEYS
    for _ in range(len(keys)):
        key = keys[_gemini_index % len(keys)]
        _gemini_index += 1
        if time.time() > _gemini_cooldown.get(key, 0):
            return key
    return keys[0]


def _cooldown_groq(key: str):
    _groq_cooldown[key] = time.time() + 60


def _cooldown_gemini(key: str):
    _gemini_cooldown[key] = time.time() + 60


# ── Number pattern for fallback ───────────────────────────────
_NUM_PATTERN = re.compile(
    r'\b(\d+)\s*(killed|dead|died|missing|injured|bodies)\b',
    re.IGNORECASE,
)

# ── Basic English keywords for last resort fallback ───────────
_TIER_A_KEYWORDS = [
    "red alert", "cyclone", "tsunami", "earthquake",
    "building collapse", "explosion", "blast", "evacuation",
    "mass casualty", "many killed", "disaster declared",
    "train accident", "plane crash", "dam breach", "landslide",
]

_TIER_B_KEYWORDS = [
    "killed", "dead", "died", "injured", "missing",
    "accident", "crash", "flood", "fire breaks out",
    "kidnapped", "hostage", "riot", "curfew", "attack",
]


# ════════════════════════════════════════════════════════════
# GROQ DETECTION
# ════════════════════════════════════════════════════════════

def _detect_by_groq(title: str, content: str) -> dict:
    """
    Use Groq LLM to detect emergency.
    Works for any Indian language automatically.
    Returns dict or None on failure.
    """
    if not GROQ_OK:
        return None

    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """You are an emergency detection system for Indian news.
Read this news article (it may be in any Indian language — Hindi, Odia, Tamil, Telugu, Bengali, etc.)
and determine if it is an emergency.

Title: {title}
Content: {content}

Emergency severity rules:
- Severity A (Critical): cyclone, earthquake, tsunami, building collapse, explosion,
  train/plane crash, dam breach, mass casualty (10+ people), evacuation order,
  red alert, major disaster
- Severity B (Serious): road accident, fire, flood, kidnapping, riot, single death,
  missing persons, attack, curfew

Reply ONLY with valid JSON:
{{
  "is_emergency": true or false,
  "severity": "A" or "B" or null,
  "reason": "one short sentence explaining why",
  "casualties": estimated number or 0
}}""".format(
        title   = title[:300],
        content = content[:400],
    )

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_SMALL_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 100,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        raw  = resp.choices[0].message.content.strip()
        data = json.loads(raw)

        return {
            "is_emergency": bool(data.get("is_emergency", False)),
            "severity":     data.get("severity") or None,
            "reason":       data.get("reason", ""),
            "casualties":   int(data.get("casualties", 0)),
            "method":       "groq",
        }

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_groq(key)
        return None


# ════════════════════════════════════════════════════════════
# GEMINI FALLBACK
# ════════════════════════════════════════════════════════════

def _detect_by_gemini(title: str, content: str) -> dict:
    """
    Use Gemini LLM to detect emergency.
    Works for any Indian language automatically.
    Returns dict or None on failure.
    """
    if not GEMINI_OK:
        return None

    keys = [k for k in settings.GEMINI_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    key = _next_gemini_key()

    try:
        genai.configure(api_key=key)
        model = genai.GenerativeModel(settings.GEMINI_MODEL)

        prompt = """You are an emergency detection system for Indian news.
Read this article (any Indian language) and detect if it is an emergency.

Title: {title}
Content: {content}

Severity A: cyclone, earthquake, explosion, mass casualty, major disaster
Severity B: accident, fire, flood, kidnapping, riot, single death

Reply ONLY with JSON:
{{
  "is_emergency": true or false,
  "severity": "A" or "B" or null,
  "reason": "short reason",
  "casualties": number or 0
}}""".format(
            title   = title[:300],
            content = content[:400],
        )

        resp = model.generate_content(prompt)
        raw  = resp.text.strip()
        raw  = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)

        return {
            "is_emergency": bool(data.get("is_emergency", False)),
            "severity":     data.get("severity") or None,
            "reason":       data.get("reason", ""),
            "casualties":   int(data.get("casualties", 0)),
            "method":       "gemini",
        }

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_gemini(key)
        return None


# ════════════════════════════════════════════════════════════
# KEYWORD FALLBACK — last resort only
# ════════════════════════════════════════════════════════════

def _detect_by_keywords(title: str, content: str) -> dict:
    """
    Basic keyword detection as last resort.
    Only English keywords — used when both LLMs fail.
    """
    text     = f"{title} {content}".lower()
    severity = None
    reason   = ""

    for kw in _TIER_A_KEYWORDS:
        if kw in text:
            severity = "A"
            reason   = f"keyword match: {kw}"
            break

    if not severity:
        for kw in _TIER_B_KEYWORDS:
            if kw in text:
                severity = "B"
                reason   = f"keyword match: {kw}"
                break

    # extract casualties
    casualties = 0
    for match in _NUM_PATTERN.finditer(f"{title} {content}"):
        n = int(match.group(1))
        if n > casualties:
            casualties = n

    # upgrade B to A if high casualties
    if casualties >= 10 and severity == "B":
        severity = "A"
        reason   = f"{casualties} casualties — upgraded to A"

    return {
        "is_emergency": severity is not None,
        "severity":     severity,
        "reason":       reason,
        "casualties":   casualties,
        "method":       "keywords",
    }


# ════════════════════════════════════════════════════════════
# MAIN DETECT FUNCTION
# ════════════════════════════════════════════════════════════

def detect_emergency(title: str, content: str = "") -> dict:
    """
    Full emergency detection chain.
    Groq → Gemini → Keywords
    Works for any Indian language automatically.
    """
    # try Groq first
    result = _detect_by_groq(title, content)
    if result:
        return result

    # try Gemini
    result = _detect_by_gemini(title, content)
    if result:
        return result

    # keyword fallback
    return _detect_by_keywords(title, content)


def scan_articles(articles: list) -> list:
    """
    Scan a list of articles for emergencies.
    Uses LLM for each article — truly agentic.
    Adds is_emergency, severity, reason to each article.
    """
    emergency_count = 0
    severity_a      = 0
    severity_b      = 0
    methods         = {"groq": 0, "gemini": 0, "keywords": 0}

    print(f"[emergency] Scanning {len(articles)} articles...")

    for i, art in enumerate(articles):
        result = detect_emergency(
            title   = art.get("title", ""),
            content = art.get("content", ""),
        )

        art["is_emergency"] = result["is_emergency"]
        art["severity"]     = result["severity"] or ""
        art["emerg_reason"] = result.get("reason", "")
        art["casualties"]   = result.get("casualties", 0)

        if result["is_emergency"]:
            emergency_count += 1
            if result["severity"] == "A":
                severity_a += 1
            else:
                severity_b += 1

        methods[result.get("method", "keywords")] = \
            methods.get(result.get("method", "keywords"), 0) + 1

        # pause every 10 articles to respect rate limits
        if (i + 1) % 10 == 0:
            time.sleep(1)

    print(f"[emergency] Done — "
          f"{emergency_count} emergencies "
          f"(A:{severity_a} B:{severity_b}) | "
          f"Groq:{methods['groq']} "
          f"Gemini:{methods['gemini']} "
          f"Keywords:{methods['keywords']}")

    return articles


def get_emergencies(articles: list) -> list:
    """Return only emergency articles sorted by severity."""
    emergencies = [a for a in articles
                   if a.get("is_emergency")]
    emergencies.sort(key=lambda x: (
        0 if x.get("severity") == "A" else 1,
        x.get("pub_date", ""),
    ))
    return emergencies


def format_banner(articles: list) -> str:
    """Format emergency articles into dashboard banner text."""
    emergencies = get_emergencies(articles)
    if not emergencies:
        return ""

    lines = []
    for art in emergencies[:5]:
        sev   = art.get("severity", "B")
        icon  = "🔴" if sev == "A" else "🟠"
        title = art.get("title", "")[:100]
        src   = art.get("source", "")
        lines.append(f"{icon} {title} [{src}]")

    return " | ".join(lines)


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("EMERGENCY AGENT — SELF TEST")
    print("=" * 50)

    tests = [
        ("Cyclone Dana makes landfall Odisha coast red alert issued",  True,  "A"),
        ("Building collapse Mumbai 15 killed rescue underway",         True,  "A"),
        ("3 killed in road accident near Cuttack",                     True,  "B"),
        ("PM Modi inaugurates railway line Rajasthan",                 False, None),
        ("Heavy flood warning issued for coastal Odisha",              True,  "A"),
        ("New education policy announced by government",               False, None),
        ("Fire breaks out in market area Bhubaneswar",                 True,  "B"),
        ("ଚକ୍ରବାତ ଚେତାବନୀ ଜାରି ଓଡ଼ିଶା ଉପକୂଳ",                      True,  "A"),
        ("Student wins gold medal at national games",                  False, None),
        ("Earthquake hits Manipur 6.2 magnitude",                     True,  "A"),
        ("Mumbai rains heavy flooding Dharavi",                        True,  "B"),
        ("केरल में बाढ़ से 10 लोगों की मौत",                          True,  "A"),
    ]

    print("\nEmergency detection tests (using Groq):")
    all_pass  = True
    pass_count = 0

    for title, exp_emergency, exp_severity in tests:
        result     = detect_emergency(title)
        emerg_ok   = result["is_emergency"] == exp_emergency
        sev_ok     = result["severity"] == exp_severity
        status     = "PASS" if (emerg_ok and sev_ok) else "FAIL"

        if status == "PASS":
            pass_count += 1
        else:
            all_pass = False

        sev = result["severity"] or "None"
        print(f"  [{status}] "
              f"emergency={str(result['is_emergency']):<5} "
              f"sev={sev:<4} "
              f"method={result.get('method','?'):<8} | "
              f"{title[:50]}")

    print(f"\nResults: {pass_count}/{len(tests)} passed "
          f"{'ALL PASS' if all_pass else ''}")

    print("\nemergency OK")