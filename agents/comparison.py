"""
agents/comparison.py
Job 1 — group same events from multiple sources into stories
Job 2 — detect conflicts between sources (different numbers/facts)
Job 3 — build 7 day timeline for any topic or state
Job 4 — find story origin (when did this start?)
"""

import os
import sys
import re
import hashlib
from datetime import datetime, timedelta
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import settings


# ════════════════════════════════════════════════════════════
# JOB 1 — GROUP SAME STORIES
# ════════════════════════════════════════════════════════════

def _clean_words(title: str) -> set:
    """Extract meaningful words from title for comparison."""
    stop = {
        "a", "an", "the", "in", "on", "at", "to", "for",
        "of", "and", "or", "but", "is", "was", "are", "were",
        "has", "have", "had", "by", "with", "from", "that",
        "this", "it", "be", "as", "its", "after", "before",
        "news", "latest", "today", "report", "says", "said",
        "new", "over", "after", "against", "during",
    }
    clean = re.sub(r'[^\w\s]', '', title.lower())
    return set(clean.split()) - stop


def _similarity(t1: str, t2: str) -> float:
    """
    Word overlap similarity between two titles.
    Returns 0.0 to 1.0.
    """
    w1 = _clean_words(t1)
    w2 = _clean_words(t2)
    if not w1 or not w2:
        return 0.0
    return len(w1 & w2) / len(w1 | w2)


def _make_story_id(title: str) -> str:
    """Create short stable story ID from title."""
    words = sorted(list(_clean_words(title))[:5])
    return hashlib.md5(" ".join(words).encode()).hexdigest()[:10]


def group_stories(articles: list,
                  threshold: float = 0.25) -> dict:
    """
    Group articles covering same event into stories.
    Returns dict of story_id -> list of articles.
    """
    groups = {}

    for art in articles:
        title   = art.get("title", "")
        matched = False

        for sid, group in groups.items():
            rep = group[0].get("title", "")
            if _similarity(title, rep) >= threshold:
                group.append(art)
                matched = True
                break

        if not matched:
            sid = _make_story_id(title)
            while sid in groups:
                sid = sid[:-1] + str(len(groups))
            groups[sid] = [art]

    return groups


def assign_story_ids(articles: list) -> list:
    """
    Assign story_id and source_count to each article.
    Returns flat list with story fields added.
    """
    groups  = group_stories(articles)
    result  = []
    multi   = 0

    for sid, group in groups.items():
        if len(group) > 1:
            multi += 1
        for art in group:
            art["story_id"]     = sid
            art["source_count"] = len(group)
        result.extend(group)

    print(f"[comparison] {len(articles)} articles → "
          f"{len(groups)} stories "
          f"({multi} multi-source)")
    return result


# ════════════════════════════════════════════════════════════
# JOB 2 — DETECT CONFLICTS
# ════════════════════════════════════════════════════════════

_NUM_PATTERN = re.compile(
    r'\b(\d+)\s*(killed|dead|died|injured|missing|arrested|crore|lakh)\b',
    re.IGNORECASE,
)


def detect_conflicts(group: list) -> list:
    """
    Detect conflicting numbers across sources covering same story.
    Example: BBC says 15 killed, NDTV says 8 killed.
    Returns list of conflict description strings.
    """
    conflicts     = []
    source_numbers = {}

    for art in group:
        text    = f"{art.get('title','')} {art.get('content','')}"
        source  = art.get("source", "Unknown")
        matches = _NUM_PATTERN.findall(text)
        if matches:
            source_numbers[source] = {
                m[1].lower(): int(m[0]) for m in matches
            }

    sources = list(source_numbers.keys())
    for i in range(len(sources)):
        for j in range(i + 1, len(sources)):
            s1   = sources[i]
            s2   = sources[j]
            nums1 = source_numbers[s1]
            nums2 = source_numbers[s2]

            for word in set(nums1) & set(nums2):
                n1 = nums1[word]
                n2 = nums2[word]
                if n1 != n2:
                    conflicts.append(
                        f"{s1} reports {n1} {word} — "
                        f"{s2} reports {n2} {word}"
                    )

    return conflicts


def build_story_cards(articles: list) -> list:
    """
    Build comparison cards for multi-source stories.
    Each card has title, sources, trust, conflicts.
    Returns list of story card dicts.
    """
    groups = group_stories(articles)
    cards  = []

    for sid, group in groups.items():
        if len(group) < 2:
            continue

        sources      = list(set(a.get("source", "") for a in group))
        tier1        = any(a.get("trust_tier", 2) == 1 for a in group)
        conflicts    = detect_conflicts(group)

        # best article = highest trust score
        best = max(group, key=lambda x: x.get("trust_score", 0))

        # trust label for story
        if tier1:
            trust_label = "VERIFIED"
        elif len(sources) >= 2:
            trust_label = "CORROBORATED"
        else:
            trust_label = "UNVERIFIED"

        cards.append({
            "story_id":          sid,
            "title":             best.get("title", "")[:200],
            "domain":            best.get("domain", ""),
            "state":             best.get("state", ""),
            "district":          best.get("district", ""),
            "sources":           sources,
            "source_count":      len(sources),
            "articles":          group,
            "trust_label":       trust_label,
            "trust_score":       best.get("trust_score", 0.85),
            "trust_reason":      (
                best.get("trust_reason", "") or
                (f"VERIFIED — official source covers this story"
                 if tier1 else
                 f"CORROBORATED — {len(sources)} independent sources: {', '.join(sources[:3])}")
            ),
            "conflict_severity": (
                "major" if any(
                    abs(int(re.search(r'(\d+)', c.split("—")[0]).group()) -
                        int(re.search(r'(\d+)', c.split("—")[1]).group())) /
                    max(int(re.search(r'(\d+)', c.split("—")[0]).group()),
                        int(re.search(r'(\d+)', c.split("—")[1]).group())) > 0.40
                    for c in conflicts
                    if re.search(r'(\d+)', c.split("—")[0]) and
                       re.search(r'(\d+)', c.split("—")[1])
                ) else ("minor" if conflicts else "none")
            ),
            "conflicts":         conflicts,
            "pub_date":          best.get("pub_date", ""),
        })

    # sort by source count descending
    cards.sort(key=lambda x: x["source_count"], reverse=True)
    return cards


# ════════════════════════════════════════════════════════════
# JOB 3 — 7 DAY TIMELINE
# ════════════════════════════════════════════════════════════

def _date_label(date_str: str) -> str:
    """Convert date string to human label."""
    try:
        date      = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        today     = datetime.utcnow().date()
        yesterday = today - timedelta(days=1)

        if date == today:
            return "Today"
        elif date == yesterday:
            return "Yesterday"
        else:
            return date.strftime("%a %b %d")
    except Exception:
        return date_str[:10]


def build_timeline(articles: list, days: int = 7) -> list:
    """
    Build day by day timeline for last N days.
    Returns list of day dicts newest first.
    Each day has articles, count, domain breakdown, emergencies.
    """
    today    = datetime.utcnow().date()
    by_date  = defaultdict(list)

    for art in articles:
        date_key = art.get("pub_date", "")[:10]
        if date_key:
            by_date[date_key].append(art)

    timeline = []
    for i in range(days):
        date     = today - timedelta(days=i)
        date_str = date.isoformat()
        day_arts = by_date.get(date_str, [])

        # count domains
        domain_counts = defaultdict(int)
        emergency_count = 0
        for art in day_arts:
            domain_counts[art.get("domain", "General")] += 1
            if art.get("is_emergency"):
                emergency_count += 1

        timeline.append({
            "date":       date_str,
            "label":      _date_label(date_str),
            "count":      len(day_arts),
            "articles":   day_arts[:20],
            "domains":    dict(sorted(
                domain_counts.items(),
                key=lambda x: x[1],
                reverse=True,
            )[:3]),
            "emergencies": emergency_count,
        })

    return timeline


# ════════════════════════════════════════════════════════════
# JOB 4 — STORY ORIGIN
# ════════════════════════════════════════════════════════════

def find_origin(articles: list, topic: str) -> dict:
    """
    Find when a topic first appeared in articles.
    Searches title for topic keywords.
    Returns origin dict with first article and progression.
    """
    topic_lower = topic.lower()

    # find matching articles
    matched = [
        a for a in articles
        if topic_lower in a.get("title", "").lower()
        or topic_lower in a.get("content", "").lower()
    ]

    if not matched:
        return {
            "found":       False,
            "origin_date": None,
            "first":       None,
            "progression": [],
            "summary":     f"No articles found for topic: {topic}",
            "days_running": 0,
        }

    # sort oldest first
    matched.sort(key=lambda x: x.get("pub_date", ""))

    first  = matched[0]
    latest = matched[-1]

    try:
        first_dt  = datetime.strptime(
            first["pub_date"][:10], "%Y-%m-%d")
        latest_dt = datetime.strptime(
            latest["pub_date"][:10], "%Y-%m-%d")
        days_running = (latest_dt - first_dt).days + 1
    except Exception:
        days_running = len(matched)

    summary = (
        f"This story was first reported on "
        f"{first['pub_date'][:10]} by {first.get('source','')}. "
        f"It has been covered for {days_running} day(s) "
        f"across {len(matched)} article(s)."
    )

    return {
        "found":        True,
        "origin_date":  first["pub_date"][:10],
        "first":        first,
        "progression":  matched,
        "summary":      summary,
        "days_running": days_running,
    }


def get_trending(articles: list, top_n: int = 10) -> list:
    """
    Get trending topics by article volume.
    Returns top N topics with count and sample titles.
    """
    topic_counts  = defaultdict(int)
    topic_samples = defaultdict(list)

    for art in articles:
        domain  = art.get("domain", "General")
        subtopic = art.get("subtopic", "")
        key     = f"{domain}: {subtopic}" if subtopic else domain

        topic_counts[key] += 1
        if len(topic_samples[key]) < 3:
            topic_samples[key].append(
                art.get("title", "")[:80])

    sorted_topics = sorted(
        topic_counts.items(),
        key=lambda x: x[1],
        reverse=True,
    )[:top_n]

    return [
        {
            "topic":   topic,
            "count":   count,
            "samples": topic_samples[topic],
        }
        for topic, count in sorted_topics
    ]


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("COMPARISON AGENT — SELF TEST")
    print("=" * 50)

    from datetime import datetime, timedelta
    today     = datetime.utcnow().date().isoformat()
    yesterday = (datetime.utcnow().date()
                 - timedelta(days=1)).isoformat()

    test_articles = [
        {
            "title":      "Cyclone hits Odisha coast 10 killed",
            "content":    "Cyclone makes landfall near Puri 10 dead",
            "source":     "BBC India",
            "trust_tier": 2,
            "trust_score": 0.92,
            "domain":     "Accident / Disaster",
            "state":      "Odisha",
            "district":   "Puri",
            "pub_date":   today,
            "is_emergency": True,
            "url":        "http://test.com/1",
        },
        {
            "title":      "Cyclone Odisha coast 15 dead rescue underway",
            "content":    "15 people killed as cyclone hits Odisha",
            "source":     "NDTV",
            "trust_tier": 2,
            "trust_score": 0.85,
            "domain":     "Accident / Disaster",
            "state":      "Odisha",
            "district":   "Puri",
            "pub_date":   today,
            "is_emergency": True,
            "url":        "http://test.com/2",
        },
        {
            "title":      "Cyclone warning Odisha IMD red alert issued",
            "content":    "IMD issues red alert for coastal Odisha",
            "source":     "PIB India",
            "trust_tier": 1,
            "trust_score": 1.0,
            "domain":     "Accident / Disaster",
            "state":      "Odisha",
            "district":   "Puri",
            "pub_date":   yesterday,
            "is_emergency": True,
            "url":        "http://test.com/3",
        },
        {
            "title":      "UPI fraud case Bhubaneswar 3 arrested",
            "content":    "Police arrested 3 for UPI fraud",
            "source":     "OrissaPost",
            "trust_tier": 3,
            "trust_score": 0.82,
            "domain":     "Digital Fraud",
            "state":      "Odisha",
            "district":   "Khordha",
            "pub_date":   today,
            "is_emergency": False,
            "url":        "http://test.com/4",
        },
        {
            "title":      "Mumbai flood warning heavy rains",
            "content":    "Heavy rains cause flooding in Mumbai",
            "source":     "Times of India",
            "trust_tier": 2,
            "trust_score": 0.85,
            "domain":     "Accident / Disaster",
            "state":      "Maharashtra",
            "district":   "Mumbai",
            "pub_date":   today,
            "is_emergency": True,
            "url":        "http://test.com/5",
        },
    ]

    # test story grouping
    print("\nTest 1 — Story grouping:")
    groups = group_stories(test_articles)
    print(f"  {len(test_articles)} articles → "
          f"{len(groups)} stories")
    for sid, group in groups.items():
        print(f"  Story {sid[:8]}: {len(group)} articles — "
              f"{group[0]['title'][:50]}")

    # test story cards
    print("\nTest 2 — Story cards:")
    cards = build_story_cards(test_articles)
    print(f"  Multi-source stories: {len(cards)}")
    for card in cards:
        print(f"  [{card['trust_label']:<14}] "
              f"{len(card['sources'])} sources | "
              f"{card['title'][:50]}")
        if card["conflicts"]:
            for c in card["conflicts"]:
                print(f"    ⚠ CONFLICT: {c}")

    # test timeline
    print("\nTest 3 — 7 day timeline:")
    timeline = build_timeline(test_articles, days=7)
    for day in timeline:
        if day["count"] > 0:
            print(f"  {day['label']:<12} — "
                  f"{day['count']} articles "
                  f"{day['emergencies']} emergencies "
                  f"| {day['domains']}")

    # test origin
    print("\nTest 4 — Story origin:")
    origin = find_origin(test_articles, "cyclone")
    print(f"  Found      : {origin['found']}")
    print(f"  Origin date: {origin['origin_date']}")
    print(f"  Days running: {origin['days_running']}")
    print(f"  Summary    : {origin['summary']}")

    # test trending
    print("\nTest 5 — Trending topics:")
    trends = get_trending(test_articles)
    for t in trends:
        print(f"  {t['topic']:<30} {t['count']} articles")

    print("\ncomparison OK")