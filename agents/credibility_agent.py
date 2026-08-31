"""
agents/credibility_agent.py
NEW FILE — ML-style credibility scoring.
Upgrades simple Tier 1/2/3 to a proper credibility score.
No external ML library needed yet — rule based with ML-style features.
"""

import os
import sys
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))

DOMAIN_RISK = {
    "Crime":              0.70,
    "Digital Fraud":      0.80,
    "Accident / Disaster":0.50,
    "Politics":           0.65,
    "Environment":        0.30,
    "General":            0.40,
}

SOURCE_BONUS = {
    "PIB India":       0.10,
    "IMD":             0.10,
    "NDMA":            0.10,
    "PTI":             0.08,
    "ANI":             0.07,
    "BBC India":       0.06,
    "The Hindu":       0.05,
    "Indian Express":  0.04,
    "NDTV":            0.03,
    "Reuters":         0.06,
}

def _days_old(pub_date: str) -> int:
    try:
        dt  = datetime.strptime(pub_date[:10], "%Y-%m-%d")
        return (datetime.utcnow() - dt).days
    except Exception:
        return 7

def score_credibility(article: dict) -> dict:
    """
    Score article credibility on 0.0 to 1.0 scale.
    Uses 7 features like an ML model would.
    """
    tier     = int(article.get("trust_tier", 2))
    source   = article.get("source", "")
    domain   = article.get("domain", "General")
    count    = int(article.get("source_count", 1))
    conflict = article.get("conflict_severity", "none")
    pub_date = article.get("pub_date", "")
    bias     = float(article.get("bias_score", 0))
    verified = bool(article.get("is_verified", False))

    # feature 1: base score from tier
    base = {1: 0.92, 2: 0.78, 3: 0.58}.get(tier, 0.58)

    # feature 2: source-specific bonus
    bonus = SOURCE_BONUS.get(source, 0.0)

    # feature 3: corroboration boost
    if count >= 4:
        corroboration = 0.10
    elif count == 3:
        corroboration = 0.07
    elif count == 2:
        corroboration = 0.04
    else:
        corroboration = 0.00

    # feature 4: conflict penalty
    conflict_penalty = {
        "major": -0.20,
        "minor": -0.08,
        "none":   0.00,
    }.get(conflict, 0.00)

    # feature 5: recency (older articles less reliable)
    days  = _days_old(pub_date)
    if days <= 1:
        recency = 0.05
    elif days <= 3:
        recency = 0.02
    elif days <= 7:
        recency = 0.00
    else:
        recency = -0.05

    # feature 6: domain risk penalty
    domain_penalty = -(DOMAIN_RISK.get(domain, 0.40) * 0.10)

    # feature 7: bias penalty
    bias_penalty = -(bias / 100) * 0.15

    # feature 8: verified bonus
    verified_bonus = 0.05 if verified else 0.00

    raw = (base + bonus + corroboration +
           conflict_penalty + recency +
           domain_penalty + bias_penalty +
           verified_bonus)

    score = max(0.0, min(1.0, round(raw, 3)))

    # label
    if score >= 0.90:
        label = "HIGHLY CREDIBLE"
    elif score >= 0.75:
        label = "CREDIBLE"
    elif score >= 0.55:
        label = "QUESTIONABLE"
    else:
        label = "LOW CREDIBILITY"

    return {
        "credibility_score":    score,
        "credibility_label":    label,
        "credibility_features": {
            "base_tier":          round(base, 3),
            "source_bonus":       round(bonus, 3),
            "corroboration":      round(corroboration, 3),
            "conflict_penalty":   round(conflict_penalty, 3),
            "recency":            round(recency, 3),
            "domain_risk":        round(domain_penalty, 3),
            "bias_penalty":       round(bias_penalty, 3),
        },
    }

def score_batch(articles: list) -> list:
    """Score all articles. Adds credibility fields."""
    labels = {}
    for art in articles:
        result = score_credibility(art)
        art["credibility_score"]    = result["credibility_score"]
        art["credibility_label"]    = result["credibility_label"]
        art["credibility_features"] = result["credibility_features"]
        l = result["credibility_label"]
        labels[l] = labels.get(l, 0) + 1

    print(f"[credibility] Scored {len(articles)} — {labels}")
    return articles

if __name__ == "__main__":
    tests = [
        {"title": "Cyclone warning", "source": "PIB India",
         "trust_tier": 1, "source_count": 3,
         "conflict_severity": "none", "pub_date": "2026-04-26",
         "bias_score": 5, "domain": "Accident / Disaster"},
        {"title": "Viral claim", "source": "Unknown Blog",
         "trust_tier": 3, "source_count": 1,
         "conflict_severity": "major", "pub_date": "2026-04-20",
         "bias_score": 60, "domain": "Politics"},
    ]
    for art in tests:
        r = score_credibility(art)
        print(f"[{r['credibility_label']}] score={r['credibility_score']} | {art['title']}")
    print("\ncredibility_agent OK")