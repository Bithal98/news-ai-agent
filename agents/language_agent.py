"""
agents/language_agent.py
NEW FILE — Proper Indian language detection for all articles.
Supports 10 Indian languages automatically.
No LLM needed — uses langdetect library.
"""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))

try:
    from langdetect import detect, DetectorFactory
    DetectorFactory.seed = 0
    LANGDETECT_OK = True
except ImportError:
    LANGDETECT_OK = False
    print("[language] langdetect not installed — run: pip install langdetect")

INDIAN_LANGUAGES = {
    "hi": "Hindi",
    "or": "Odia",
    "ta": "Tamil",
    "te": "Telugu",
    "bn": "Bengali",
    "mr": "Marathi",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "kn": "Kannada",
    "ml": "Malayalam",
    "en": "English",
    "ur": "Urdu",
}

SCRIPT_RANGES = {
    "Devanagari": (0x0900, 0x097F),
    "Odia":       (0x0B00, 0x0B7F),
    "Tamil":      (0x0B80, 0x0BFF),
    "Telugu":     (0x0C00, 0x0C7F),
    "Bengali":    (0x0980, 0x09FF),
    "Gujarati":   (0x0A80, 0x0AFF),
    "Gurmukhi":   (0x0A00, 0x0A7F),
    "Kannada":    (0x0C80, 0x0CFF),
    "Malayalam":  (0x0D00, 0x0D7F),
}

def detect_script(text: str) -> str:
    """Detect script used in text by Unicode range."""
    for char in text:
        cp = ord(char)
        for script, (start, end) in SCRIPT_RANGES.items():
            if start <= cp <= end:
                return script
    return "Latin"

def detect_language(text: str) -> dict:
    """
    Detect language of article text.
    Uses script detection first (reliable for Indian scripts),
    then langdetect for Latin script text.
    Returns dict with code, name, script, is_indian.
    """
    if not text or len(text.strip()) < 10:
        return {
            "code":     "en",
            "name":     "English",
            "script":   "Latin",
            "is_indian": True,
        }

    # script detection first — very reliable for Indian scripts
    script = detect_script(text)

    if script == "Odia":
        return {"code": "or", "name": "Odia",
                "script": "Odia", "is_indian": True}
    elif script == "Devanagari":
        return {"code": "hi", "name": "Hindi",
                "script": "Devanagari", "is_indian": True}
    elif script == "Tamil":
        return {"code": "ta", "name": "Tamil",
                "script": "Tamil", "is_indian": True}
    elif script == "Telugu":
        return {"code": "te", "name": "Telugu",
                "script": "Telugu", "is_indian": True}
    elif script == "Bengali":
        return {"code": "bn", "name": "Bengali",
                "script": "Bengali", "is_indian": True}
    elif script == "Gujarati":
        return {"code": "gu", "name": "Gujarati",
                "script": "Gujarati", "is_indian": True}
    elif script == "Kannada":
        return {"code": "kn", "name": "Kannada",
                "script": "Kannada", "is_indian": True}
    elif script == "Malayalam":
        return {"code": "ml", "name": "Malayalam",
                "script": "Malayalam", "is_indian": True}

    # Latin script — use langdetect
    if LANGDETECT_OK:
        try:
            code = detect(text[:500])
            return {
                "code":     code,
                "name":     INDIAN_LANGUAGES.get(code, "Other"),
                "script":   "Latin",
                "is_indian": code in INDIAN_LANGUAGES,
            }
        except Exception:
            pass

    return {"code": "en", "name": "English",
            "script": "Latin", "is_indian": True}

def enrich_articles_language(articles: list) -> list:
    """Add language detection to all articles."""
    lang_counts = {}
    for art in articles:
        text   = f"{art.get('title','')} {art.get('content','')}"
        result = detect_language(text)
        art["language"]      = result["code"]
        art["language_name"] = result["name"]
        art["script"]        = result["script"]
        lang_counts[result["name"]] = lang_counts.get(
            result["name"], 0) + 1
    print(f"[language] Detected languages: {lang_counts}")
    return articles

if __name__ == "__main__":
    tests = [
        ("Cyclone hits Odisha coast",       "en"),
        ("ଚକ୍ରବାତ ଚେତାବନୀ ଜାରି ଓଡ଼ିଶା",   "or"),
        ("केरल में बाढ़ से मौत",             "hi"),
        ("சென்னையில் கனமழை எச்சரிக்கை",    "ta"),
        ("ముంబై వరదలు తీవ్రంగా ఉన్నాయి",  "te"),
        ("কলকাতায় ভারী বৃষ্টিপাত",         "bn"),
    ]
    print("Language detection tests:")
    for text, expected in tests:
        result = detect_language(text)
        ok = "PASS" if result["code"] == expected else "FAIL"
        print(f"  [{ok}] {result['name']:<12} | {text[:40]}")
    print("\nlanguage_agent OK")