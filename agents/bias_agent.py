"""
agents/bias_agent.py
NEW FILE — Detect bias, propaganda, emotional manipulation.
Works for English. Falls back to keyword check for other languages.
No LLM needed — rule based, always works.
"""

import re
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))

LOADED_WORDS = {
    "fear": [
        "crisis", "catastrophe", "collapse", "chaos",
        "panic", "urgent", "danger", "threat", "destroy",
        "invasion", "attack", "terror",
    ],
    "propaganda": [
        "share before deleted", "they don't want you to know",
        "wake up", "hidden truth", "mainstream media hiding",
        "forward this", "government hiding", "banned video",
    ],
    "exaggeration": [
        "massive", "huge", "incredible", "shocking",
        "unbelievable", "explosive", "devastating",
        "historic", "revolutionary", "unprecedented",
    ],
    "hate_speech": [
        "they are all", "these people", "those people",
        "criminals by nature", "invaders",
    ],
}

URGENCY_MARKERS = [
    "BREAKING", "URGENT", "ALERT", "EXCLUSIVE",
    "SHOCKING", "MUST READ", "SHARE NOW", "VIRAL",
]

def detect_bias(title: str, content: str = "") -> dict:
    """
    Detect bias level in article.
    Returns bias_score (0-100), bias_level, bias_flags.
    """
    text  = f"{title} {content}".lower()
    score = 0
    flags = []

    for category, words in LOADED_WORDS.items():
        matches = [w for w in words if w in text]
        if matches:
            weight = 15 if category == "propaganda" else 8
            score += len(matches) * weight
            flags.append({
                "category": category,
                "words":    matches[:3],
            })

    # caps check on title
    if len(title) > 5:
        caps_ratio = sum(1 for c in title if c.isupper()) / len(title)
        if caps_ratio > 0.6:
            score += 25
            flags.append({
                "category": "excessive_caps",
                "words":    ["title is mostly uppercase"],
            })
        elif caps_ratio > 0.4:
            score += 10
            flags.append({
                "category": "high_caps",
                "words":    ["title has many caps"],
            })

    # urgency markers
    for marker in URGENCY_MARKERS:
        if marker in title.upper():
            score += 15
            flags.append({
                "category": "urgency_marker",
                "words":    [marker],
            })

    # clickbait patterns
    clickbait = [
        r"you won't believe",
        r"what happens next",
        r"this will shock you",
        r"doctors hate",
        r"one weird trick",
    ]
    for pattern in clickbait:
        if re.search(pattern, text):
            score += 20
            flags.append({
                "category": "clickbait",
                "words":    [pattern],
            })

    # question headline (often misleading)
    if title.strip().endswith("?") and len(title) > 20:
        score += 5
        flags.append({
            "category": "question_headline",
            "words":    ["headline poses a question"],
        })

    score = min(score, 100)

    if score >= 50:
        level = "HIGH"
    elif score >= 25:
        level = "MODERATE"
    elif score >= 10:
        level = "LOW"
    else:
        level = "MINIMAL"

    return {
        "bias_score": score,
        "bias_level": level,
        "bias_flags": flags,
        "is_biased":  score >= 25,
    }

def scan_bias(articles: list) -> list:
    """Scan all articles for bias. Adds bias fields to each."""
    counts = {"HIGH": 0, "MODERATE": 0, "LOW": 0, "MINIMAL": 0}
    for art in articles:
        result = detect_bias(
            art.get("title", ""),
            art.get("content", ""),
        )
        art["bias_score"] = result["bias_score"]
        art["bias_level"] = result["bias_level"]
        art["bias_flags"] = result["bias_flags"]
        art["is_biased"]  = result["is_biased"]
        counts[result["bias_level"]] = counts.get(
            result["bias_level"], 0) + 1

    print(f"[bias] Scanned {len(articles)} articles — "
          f"HIGH:{counts['HIGH']} "
          f"MODERATE:{counts['MODERATE']} "
          f"LOW:{counts['LOW']} "
          f"MINIMAL:{counts['MINIMAL']}")
    return articles

if __name__ == "__main__":
    tests = [
        ("BREAKING: Government HIDING vaccine deaths — share before deleted!", True),
        ("3 killed in road accident near Cuttack", False),
        ("SHOCKING: You won't believe what PM said", True),
        ("IMD issues cyclone warning for Odisha coast", False),
        ("URGENT ALERT: 5G towers spreading disease — doctors hate this", True),
        ("Flood relief camps set up in Puri district", False),
    ]
    print("Bias detection tests:")
    for title, expected_bias in tests:
        result = detect_bias(title)
        ok = "PASS" if result["is_biased"] == expected_bias else "FAIL"
        print(f"  [{ok}] {result['bias_level']:<10} "
              f"score={result['bias_score']:<4} | {title[:50]}")
    print("\nbias_agent OK")