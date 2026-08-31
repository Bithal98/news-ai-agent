"""
agents/verifier.py  -- UPGRADED v2
Trust scoring with full reasoning trail.

NEW in v2:
  - trust_reason: plain-English why this label was assigned
  - trust_breakdown: dict of signals (tier, sources, conflict)
  - conflict_severity: none / minor / major per story
"""

import os, sys, re, hashlib
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
import settings

VERIFIED     = "VERIFIED"
CORROBORATED = "CORROBORATED"
UNVERIFIED   = "UNVERIFIED"
HIGH_TRUST   = "HIGH TRUST"


def score_trust(article: dict) -> dict:
    tier  = article.get("trust_tier", 2)
    score = article.get("trust_score", 0.85)
    src   = article.get("source", "Unknown")

    if tier == 1:
        article["trust_label"]     = VERIFIED
        article["trust_score"]     = 1.0
        article["is_verified"]     = True
        article["trust_reason"]    = (
            f"'{src}' is a Tier 1 official government source "
            f"(PIB / IMD / NDMA). Highest reliability — directly from the government.")
        article["trust_breakdown"] = {
            "source_tier": "Tier 1 — Official Government",
            "tier_score": 1.0, "corroboration": "Not required — official source",
            "conflict_penalty": 0, "final_score": 1.0}

    elif tier == 2:
        article["trust_label"]     = HIGH_TRUST
        article["trust_score"]     = score
        article["is_verified"]     = False
        article["trust_reason"]    = (
            f"'{src}' is a Tier 2 established national media outlet. "
            f"Single source — not yet confirmed by official body.")
        article["trust_breakdown"] = {
            "source_tier": "Tier 2 — National Media",
            "tier_score": score, "corroboration": "Single source — needs corroboration",
            "conflict_penalty": 0, "final_score": score}

    else:
        article["trust_label"]     = UNVERIFIED
        article["trust_score"]     = score
        article["is_verified"]     = False
        article["trust_reason"]    = (
            f"'{src}' is a Tier 3 regional or web source. "
            f"Lower established reliability — cross-check with national sources.")
        article["trust_breakdown"] = {
            "source_tier": "Tier 3 — Regional / Web Source",
            "tier_score": score, "corroboration": "Single unverified source",
            "conflict_penalty": 0, "final_score": score}

    return article


def _clean_title(title: str) -> set:
    stop = {"a","an","the","in","on","at","to","for","of","and","or","but",
            "is","was","are","were","has","have","had","by","with","from",
            "that","this","it","be","as","its","after","before","news",
            "latest","today","report","says","said"}
    clean = re.sub(r'[^\w\s]', '', title.lower())
    return set(clean.split()) - stop


def _title_similarity(t1: str, t2: str) -> float:
    w1, w2 = _clean_title(t1), _clean_title(t2)
    if not w1 or not w2: return 0.0
    return len(w1 & w2) / len(w1 | w2)


def _make_story_id(title: str) -> str:
    words = sorted(list(_clean_title(title))[:5])
    return hashlib.md5(" ".join(words).encode()).hexdigest()[:10]


def group_stories(articles: list, threshold: float = 0.35) -> dict:
    groups = {}
    for art in articles:
        title_i = art.get("title", "")
        matched = False
        for sid, group in groups.items():
            if _title_similarity(title_i, group[0].get("title","")) >= threshold:
                group.append(art); matched = True; break
        if not matched:
            sid = _make_story_id(title_i)
            while sid in groups: sid = sid[:-1] + str(len(groups))
            groups[sid] = [art]
    return groups


def _detect_conflict_severity(group: list) -> tuple:
    num_pat = re.compile(r'\b(\d+)\b')
    src_nums = {}
    for art in group:
        src  = art.get("source", "Unknown")
        text = f"{art.get('title','')} {art.get('content','')}".lower()
        nums = [int(n) for n in num_pat.findall(text) if 1 < int(n) < 10000]
        if nums: src_nums[src] = max(nums)

    pairs = list(src_nums.items())
    for i in range(len(pairs)):
        for j in range(i+1, len(pairs)):
            s1, n1 = pairs[i]; s2, n2 = pairs[j]
            if n1 != n2:
                diff = abs(n1-n2) / max(n1,n2)
                if diff > 0.40:
                    return "major", f"{s1} says {n1} vs {s2} says {n2} ({diff:.0%} apart)"
                elif diff > 0.15:
                    return "minor", f"{s1} says {n1} vs {s2} says {n2} ({diff:.0%} apart)"
    return "none", ""


def verify_story(group: list) -> list:
    sources        = list(set(a.get("source","") for a in group))
    tier1_in_group = any(a.get("trust_tier",2) == 1 for a in group)
    source_count   = len(sources)
    conflict_sev, conflict_desc = _detect_conflict_severity(group)

    for art in group:
        art["source_count"]      = source_count
        art["story_sources"]     = sources
        art["conflict_severity"] = conflict_sev
        art["conflict_desc"]     = conflict_desc

        if tier1_in_group:
            art["trust_label"] = VERIFIED
            art["is_verified"] = True
            art["trust_score"] = min(art.get("trust_score",0.85)+0.10, 1.0)
            tier1_src = next((a.get("source","") for a in group
                              if a.get("trust_tier",2)==1), "official source")
            art["trust_reason"] = (
                f"VERIFIED — official source '{tier1_src}' covers this story. "
                f"{source_count} total source(s)."
                + (f" Conflict: {conflict_desc}" if conflict_desc else ""))
            art["trust_breakdown"] = {
                **art.get("trust_breakdown",{}),
                "corroboration": f"Official + {source_count-1} others",
                "conflict_severity": conflict_sev, "final_score": art["trust_score"]}

        elif source_count >= 2:
            art["trust_label"] = CORROBORATED
            art["is_verified"] = False
            art["trust_score"] = min(art.get("trust_score",0.85)+0.05, 1.0)
            art["trust_reason"] = (
                f"CORROBORATED — {source_count} independent sources: "
                f"{', '.join(sources[:3])}."
                + (f" Conflict: {conflict_desc}" if conflict_desc else ""))
            art["trust_breakdown"] = {
                **art.get("trust_breakdown",{}),
                "corroboration": f"{source_count} sources agree",
                "conflict_severity": conflict_sev, "final_score": art["trust_score"]}
        else:
            if conflict_desc:
                art["trust_reason"] = art.get("trust_reason","") + f" Conflict: {conflict_desc}"
            if not art.get("trust_breakdown"): art["trust_breakdown"] = {}
            art["trust_breakdown"]["conflict_severity"] = conflict_sev
    return group


def assign_story_ids(articles: list) -> list:
    groups = group_stories(articles)
    result = []; stories = 0; multi = 0
    for sid, group in groups.items():
        for art in group: art["story_id"] = sid
        group = verify_story(group)
        if len(group) > 1: multi += 1
        stories += 1; result.extend(group)
    print(f"[verifier] {len(articles)} articles → {stories} stories ({multi} multi-source)")
    return result


def geo_filter(articles: list, state: str = "", district: str = "") -> list:
    if not state: return articles
    filtered = []; removed = 0
    for art in articles:
        art_state = art.get("state","")
        state_match = (art_state.lower() == state.lower() if art_state else False)
        if not state_match:
            text = f"{art.get('title','')} {art.get('content','')}".lower()
            state_match = state.lower() in text
        if not state_match: removed += 1; continue
        if district:
            art_dist = art.get("district","")
            dist_match = (art_dist.lower() == district.lower() if art_dist else False)
            if not dist_match:
                text = f"{art.get('title','')} {art.get('content','')}".lower()
                dist_match = district.lower() in text
            if not dist_match: removed += 1; continue
        filtered.append(art)
    print(f"[verifier] Geo: {len(filtered)} kept, {removed} removed")
    return filtered


def verify_all(articles: list, state: str = "", district: str = "") -> dict:
    print(f"[verifier] Verifying {len(articles)} articles...")
    articles = [score_trust(a) for a in articles]
    articles = assign_story_ids(articles)
    articles = geo_filter(articles, state, district)
    verified     = sum(1 for a in articles if a.get("trust_label") == VERIFIED)
    corroborated = sum(1 for a in articles if a.get("trust_label") == CORROBORATED)
    unverified   = sum(1 for a in articles if a.get("trust_label") == UNVERIFIED)
    high_trust   = sum(1 for a in articles if a.get("trust_label") == HIGH_TRUST)
    print(f"[verifier] VERIFIED:{verified} CORROBORATED:{corroborated} "
          f"HIGH TRUST:{high_trust} UNVERIFIED:{unverified}")
    return {"articles": articles, "total": len(articles),
            "verified": verified, "corroborated": corroborated,
            "high_trust": high_trust, "unverified": unverified}


if __name__ == "__main__":
    test = [
        {"title": "Cyclone warning issued for Odisha coast",
         "source": "PIB India", "trust_tier": 1, "trust_score": 1.0,
         "url": "http://test.com/1", "state": "Odisha", "content": "15 killed"},
        {"title": "Cyclone alert Odisha coast red alert",
         "source": "The Hindu", "trust_tier": 2, "trust_score": 0.90,
         "url": "http://test.com/2", "state": "Odisha", "content": "8 dead"},
    ]
    result = verify_all(test, state="Odisha")
    for art in result["articles"]:
        print(f"\n[{art['trust_label']}] {art['title'][:50]}")
        print(f"  Reason  : {art.get('trust_reason','')[:100]}")
        print(f"  Conflict: {art.get('conflict_severity','none')}")
    print("\nverifier v2 OK")
