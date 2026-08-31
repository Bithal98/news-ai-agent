"""
agents/translator.py
Translates article titles to Hindi and Odia.
Chain: Groq → Gemini → keep original (no bad translation)
Works agentically — LLM handles all languages automatically.
Only translates titles to keep token usage low.
"""

import os
import sys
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


def _is_already_hindi(text: str) -> bool:
    """Check if text already contains Hindi/Devanagari script."""
    for char in text:
        if '\u0900' <= char <= '\u097F':
            return True
    return False


def _is_already_odia(text: str) -> bool:
    """Check if text already contains Odia script."""
    for char in text:
        if '\u0B00' <= char <= '\u0B7F':
            return True
    return False


# ════════════════════════════════════════════════════════════
# GROQ TRANSLATION
# ════════════════════════════════════════════════════════════

def _translate_by_groq(title: str) -> dict:
    """
    Translate title to Hindi and Odia using Groq.
    Returns dict with hi and od keys or None on failure.
    """
    if not GROQ_OK:
        return None

    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """Translate this Indian news headline into Hindi and Odia.
Keep it short and natural. Use proper script for each language.

Headline: {title}

Reply ONLY with valid JSON:
{{
  "hi": "Hindi translation in Devanagari script",
  "od": "Odia translation in Odia script"
}}""".format(title=title[:200])

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_SMALL_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 150,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        raw  = resp.choices[0].message.content.strip()
        data = json.loads(raw)

        hi = data.get("hi", "").strip()
        od = data.get("od", "").strip()

        if hi and od:
            return {"hi": hi, "od": od, "method": "groq"}
        return None

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_groq(key)
        return None


# ════════════════════════════════════════════════════════════
# GEMINI FALLBACK
# ════════════════════════════════════════════════════════════

def _translate_by_gemini(title: str) -> dict:
    """
    Translate title to Hindi and Odia using Gemini.
    Returns dict with hi and od keys or None on failure.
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

        prompt = """Translate this Indian news headline to Hindi and Odia.
Keep it natural and short.

Headline: {title}

Reply ONLY with JSON:
{{
  "hi": "Hindi in Devanagari",
  "od": "Odia in Odia script"
}}""".format(title=title[:200])

        resp = model.generate_content(prompt)
        raw  = resp.text.strip()
        raw  = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)

        hi = data.get("hi", "").strip()
        od = data.get("od", "").strip()

        if hi and od:
            return {"hi": hi, "od": od, "method": "gemini"}
        return None

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_gemini(key)
        return None


# ════════════════════════════════════════════════════════════
# MAIN TRANSLATE FUNCTION
# ════════════════════════════════════════════════════════════

def translate_title(title: str) -> dict:
    """
    Translate one title to Hindi and Odia.
    Chain: Groq → Gemini → keep original
    Returns dict with hi and od translations.
    """
    if not title or not title.strip():
        return {"hi": title, "od": title, "method": "empty"}

    # try Groq first
    result = _translate_by_groq(title)
    if result:
        return result

    # try Gemini
    result = _translate_by_gemini(title)
    if result:
        return result

    # keep original if both fail
    return {"hi": title, "od": title, "method": "original"}


def translate_articles(articles: list) -> list:
    """
    Translate titles of all articles to Hindi and Odia.
    Skips articles that already have translations.
    Skips articles already in Hindi or Odia script.
    Pauses every 10 articles to respect rate limits.
    """
    translated  = 0
    skipped     = 0
    kept_orig   = 0
    methods     = {"groq": 0, "gemini": 0, "original": 0}

    print(f"[translator] Translating {len(articles)} article titles...")

    for i, art in enumerate(articles):
        title = art.get("title", "")

        # skip if already translated
        if art.get("title_hi") and art.get("title_od"):
            skipped += 1
            continue

        # skip if already in Hindi — set od only
        if _is_already_hindi(title):
            art["title_hi"] = title
            art["title_od"] = title
            skipped += 1
            continue

        # skip if already in Odia — set hi only
        if _is_already_odia(title):
            art["title_hi"] = title
            art["title_od"] = title
            skipped += 1
            continue

        # translate
        result = translate_title(title)
        art["title_hi"] = result.get("hi", title)
        art["title_od"] = result.get("od", title)
        method = result.get("method", "original")

        if method == "original":
            kept_orig += 1
        else:
            translated += 1

        methods[method] = methods.get(method, 0) + 1

        # pause every 10 to respect rate limits
        if (i + 1) % 10 == 0:
            time.sleep(1)

    print(f"[translator] Done — "
          f"translated:{translated} "
          f"skipped:{skipped} "
          f"kept original:{kept_orig} | "
          f"Groq:{methods.get('groq',0)} "
          f"Gemini:{methods.get('gemini',0)}")

    return articles


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("TRANSLATOR AGENT — SELF TEST")
    print("=" * 50)

    titles = [
        "Cyclone warning issued for Odisha coast",
        "3 killed in road accident near Cuttack",
        "UPI fraud case registered in Bhubaneswar",
        "CM inaugurates new highway in Maharashtra",
        "Flood warning issued for Kerala districts",
        "Earthquake hits Manipur 6.2 magnitude",
    ]

    print("\nTranslation tests (Groq):\n")
    for title in titles:
        result = translate_title(title)
        print(f"EN : {title}")
        print(f"HI : {result['hi']}")
        print(f"OD : {result['od']}")
        print(f"Via: {result['method']}")
        print()

    # test batch translation
    print("Batch translation test:")
    test_articles = [
        {"title": "Flood hits Puri district Odisha",
         "title_hi": "", "title_od": ""},
        {"title": "Murder case filed in Delhi",
         "title_hi": "", "title_od": ""},
        {"title": "ଚକ୍ରବାତ ଚେତାବନୀ ଜାରି",
         "title_hi": "", "title_od": ""},
    ]
    result_arts = translate_articles(test_articles)
    for art in result_arts:
        print(f"  EN: {art['title'][:50]}")
        print(f"  HI: {art['title_hi'][:50]}")
        print(f"  OD: {art['title_od'][:50]}")
        print()

    print("translator OK")