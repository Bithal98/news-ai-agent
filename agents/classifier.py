"""
agents/classifier.py
Job 1 — classify article into 5 domains using Groq LLM
Job 2 — Gemini fallback if Groq fails
Job 3 — keyword rules fallback if both LLMs fail
Chain: Groq → Gemini → Keywords (always works)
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

# ── Key rotation state ────────────────────────────────────────
_groq_index      = 0
_gemini_index    = 0
_groq_cooldown   = {}
_gemini_cooldown = {}


def _next_groq_key() -> str:
    """Round robin Groq key, skip keys in cooldown."""
    global _groq_index
    keys = settings.GROQ_API_KEYS
    for _ in range(len(keys)):
        key = keys[_groq_index % len(keys)]
        _groq_index += 1
        if time.time() > _groq_cooldown.get(key, 0):
            return key
    return keys[0]


def _next_gemini_key() -> str:
    """Round robin Gemini key, skip keys in cooldown."""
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


# ════════════════════════════════════════════════════════════
# JOB 3 — KEYWORD RULES (always works, no API)
# ════════════════════════════════════════════════════════════

def classify_by_keywords(title: str, content: str = "") -> dict:
    """
    Classify article using keyword matching.
    Always works without any API.
    Returns dict with domain and subtopic.
    """
    text       = f"{title} {content}".lower()
    best       = "General"
    best_score = 0
    best_sub   = ""

    for domain, info in settings.DOMAINS.items():
        score = 0
        matched_sub = ""

        for kw in info["keywords"]:
            if re.search(r'\b' + re.escape(kw.lower()) + r'\b', text):
                # multi-word keywords score higher than single words
                score += 2 if len(kw.split()) > 1 else 1
                
        for sub in info["subtopics"]:
            if sub.lower() in text:
                score += 2
                matched_sub = sub

        if score > best_score:
            best_score = score
            best       = domain
            best_sub   = matched_sub

    return {
        "domain":   best,
        "subtopic": best_sub,
        "method":   "keywords",
    }


# ════════════════════════════════════════════════════════════
# JOB 1 — GROQ LLM CLASSIFICATION
# ════════════════════════════════════════════════════════════

def classify_by_groq(title: str, content: str = "") -> dict:
    """
    Classify article using Groq LLM.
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

    domains_list = list(settings.DOMAINS.keys())
    prompt = """Classify this Indian news article into exactly one domain.

Domains: {domains}

Title: {title}
Content: {content}

Rules:
- Crime: murder, theft, arrest, assault, drug, kidnap
- Digital Fraud: upi fraud, cyber scam, phishing, online cheating
- Accident / Disaster: road accident, flood, cyclone, fire, earthquake, collapse
- Politics: election, government, minister, parliament, policy
- Environment: pollution, climate, forest, wildlife, drought

Reply ONLY with valid JSON, no explanation:
{{"domain": "one of the domains above", "subtopic": "2-3 word subtopic"}}""".format(
        domains = ", ".join(domains_list),
        title   = title[:200],
        content = content[:300],
    )

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_SMALL_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 60,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        raw  = resp.choices[0].message.content.strip()
        data = json.loads(raw)

        domain = data.get("domain", "General")
        if domain not in settings.DOMAINS:
            domain = "General"

        return {
            "domain":   domain,
            "subtopic": data.get("subtopic", ""),
            "method":   "groq",
        }

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_groq(key)
        print(f"  [classifier] Groq error: {e}")
        return None


# ════════════════════════════════════════════════════════════
# JOB 2 — GEMINI FALLBACK
# ════════════════════════════════════════════════════════════

def classify_by_gemini(title: str, content: str = "") -> dict:
    """
    Classify article using Gemini LLM.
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

        domains_list = list(settings.DOMAINS.keys())
        prompt = """Classify this Indian news article.
Domains: {domains}

Title: {title}
Content: {content}

Reply ONLY with JSON:
{{"domain": "...", "subtopic": "..."}}""".format(
            domains = ", ".join(domains_list),
            title   = title[:200],
            content = content[:300],
        )

        resp = model.generate_content(prompt)
        raw  = resp.text.strip()
        raw  = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)

        domain = data.get("domain", "General")
        if domain not in settings.DOMAINS:
            domain = "General"

        return {
            "domain":   domain,
            "subtopic": data.get("subtopic", ""),
            "method":   "gemini",
        }

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_gemini(key)
        print(f"  [classifier] Gemini error: {e}")
        return None


# ════════════════════════════════════════════════════════════
# MAIN CLASSIFY FUNCTION
# ════════════════════════════════════════════════════════════

def classify_article(title: str, content: str = "") -> dict:
    """
    Full classification chain.
    Groq → Gemini → Keywords
    Returns dict with domain, subtopic, method.
    """
    # try Groq first
    result = classify_by_groq(title, content)
    if result:
        return result

    # try Gemini
    result = classify_by_gemini(title, content)
    if result:
        return result

    # keyword fallback
    return classify_by_keywords(title, content)


def classify_batch(articles: list) -> list:
    """
    Classify a list of articles.
    Adds domain, subtopic, classify_method to each article.
    Pauses every 10 articles to respect rate limits.
    """
    print(f"[classifier] Classifying {len(articles)} articles...")

    groq_count    = 0
    gemini_count  = 0
    keyword_count = 0

    for i, art in enumerate(articles):
        title   = art.get("title", "")
        content = art.get("content", "")

        result = classify_article(title, content)

        art["domain"]           = result["domain"]
        art["subtopic"]         = result.get("subtopic", "")
        art["classify_method"]  = result["method"]

        if result["method"] == "groq":
            groq_count += 1
        elif result["method"] == "gemini":
            gemini_count += 1
        else:
            keyword_count += 1

        # pause every 10 articles to avoid rate limits
        if (i + 1) % 10 == 0:
            time.sleep(1)

    print(f"[classifier] Done — "
          f"Groq:{groq_count} "
          f"Gemini:{gemini_count} "
          f"Keywords:{keyword_count}")

    return articles


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("CLASSIFIER AGENT — SELF TEST")
    print("=" * 50)

    tests = [
        ("3 killed in road accident near Cuttack Odisha",
         "Accident / Disaster"),
        ("UPI fraud case registered in Bhubaneswar police arrests 2",
         "Digital Fraud"),
        ("CM inaugurates new highway in Odisha government policy",
         "Politics"),
        ("Cyclone warning issued for Odisha coast IMD alert",
         "Accident / Disaster"),
        ("Forest fire destroys 500 acres in Simlipal Odisha",
         "Environment"),
        ("Murder case filed in Puri district police arrests accused",
         "Crime"),
    ]

    print("\nKeyword classification tests:")
    all_pass = True
    for title, expected in tests:
        result = classify_by_keywords(title)
        status = "PASS" if result["domain"] == expected else "FAIL"
        if status == "FAIL":
            all_pass = False
        print(f"  [{status}] {result['domain']:<22} | {title[:50]}")

    print(f"\nKeyword tests: {'ALL PASS' if all_pass else 'SOME FAILED'}")

    print("\nGroq classification test:")
    result = classify_by_groq(
        "3 arrested for UPI fraud in Bhubaneswar Odisha",
        "Police arrested three people for online banking fraud"
    )
    if result:
        print(f"  Domain  : {result['domain']}")
        print(f"  Subtopic: {result['subtopic']}")
        print(f"  Method  : {result['method']}")
    else:
        print("  Groq not available — check API key")

    print("\nFull chain test:")
    result = classify_article(
        "Flood warning issued for Puri district Odisha",
        "Heavy rains expected IMD issues orange alert"
    )
    print(f"  Domain  : {result['domain']}")
    print(f"  Subtopic: {result['subtopic']}")
    print(f"  Method  : {result['method']}")

    print("\nclassifier OK")