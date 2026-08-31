"""
agents/story_agent.py
Generates complete intelligence report for any news event/topic.
Report includes:
  - Story origin (first report, who broke it)
  - Day by day timeline
  - All sources and their angles
  - Conflicts between sources
  - Current status summary
  - Key facts extracted
Uses RAG + live search + Groq for synthesis
"""

import os
import sys
import json
import time
from datetime import datetime, timedelta
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import settings

try:
    from groq import Groq
    GROQ_OK = True
except ImportError:
    GROQ_OK = False

try:
    import google.generativeai as genai
    GEMINI_OK = True
except ImportError:
    GEMINI_OK = False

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


# ════════════════════════════════════════════════════════════
# STEP 1 — GATHER ALL ARTICLES ABOUT TOPIC
# ════════════════════════════════════════════════════════════

def gather_articles(
    topic:    str,
    state:    str = "",
    days:     int = 7,
) -> list:
    """
    Gather all articles about a topic from RAG + DB + live search.
    Returns deduplicated list sorted oldest first.
    """
    articles = []
    seen_urls = set()

    # search RAG
    try:
        from agents.rag_agent import search
        rag = search(
            query     = topic,
            n_results = 15,
            state     = state,
        )
        for a in rag:
            url = a.get("url","")
            if url and url not in seen_urls:
                articles.append(a)
                seen_urls.add(url)
    except Exception as e:
        print(f"[story] RAG error: {e}")

    # search DB directly
    try:
        import db
        db_arts = db.get_articles(
            state = state or None,
            days  = days,
            limit = 200,
        )
        topic_lower = topic.lower()
        for a in db_arts:
            url = a.get("url","")
            if url in seen_urls:
                continue
            title   = a.get("title","").lower()
            content = a.get("content","").lower()
            # check if article is about topic
            topic_words = topic_lower.split()
            matches = sum(
                1 for w in topic_words
                if w in title or w in content
            )
            if matches >= max(1, len(topic_words) // 2):
                articles.append(a)
                seen_urls.add(url)
    except Exception as e:
        print(f"[story] DB error: {e}")

    # live search for fresh articles
    try:
        from agents.fetcher_agent import live_search
        location = state if state else "India"
        queries  = [
            f"{location} {topic} news",
            f"{topic} latest update",
        ]
        live = live_search(queries, max_per_query=8)
        for a in live:
            url = a.get("url","")
            if url and url not in seen_urls:
                articles.append(a)
                seen_urls.add(url)
    except Exception as e:
        print(f"[story] Live search error: {e}")

    # sort oldest first
    articles.sort(key=lambda x: x.get("pub_date",""))
    print(f"[story] Gathered {len(articles)} articles about '{topic}'")
    return articles


# ════════════════════════════════════════════════════════════
# STEP 2 — BUILD TIMELINE
# ════════════════════════════════════════════════════════════

def build_story_timeline(articles: list) -> list:
    """
    Build day by day timeline from articles.
    Returns list of day dicts.
    """
    by_date = defaultdict(list)
    for art in articles:
        date = art.get("pub_date","")[:10]
        if date:
            by_date[date].append(art)

    timeline = []
    for date in sorted(by_date.keys()):
        day_arts = by_date[date]
        sources  = list(set(
            a.get("source","") for a in day_arts))

        # get date label
        try:
            dt        = datetime.strptime(date, "%Y-%m-%d")
            today     = datetime.utcnow().date()
            yesterday = today - timedelta(days=1)
            if dt.date() == today:
                label = "Today"
            elif dt.date() == yesterday:
                label = "Yesterday"
            else:
                label = dt.strftime("%a %b %d")
        except Exception:
            label = date

        timeline.append({
            "date":     date,
            "label":    label,
            "articles": day_arts,
            "count":    len(day_arts),
            "sources":  sources,
        })

    return timeline


# ════════════════════════════════════════════════════════════
# STEP 3 — DETECT CONFLICTS
# ════════════════════════════════════════════════════════════

def find_conflicts(articles: list) -> list:
    """Find conflicting facts across sources."""
    import re
    num_pattern = re.compile(
        r'\b(\d+)\s*(killed|dead|injured|missing|arrested|crore|lakh)\b',
        re.IGNORECASE,
    )

    source_numbers = {}
    for art in articles:
        text    = f"{art.get('title','')} {art.get('content','')}"
        source  = art.get("source","Unknown")
        matches = num_pattern.findall(text)
        if matches:
            source_numbers[source] = {
                m[1].lower(): int(m[0]) for m in matches
            }

    conflicts = []
    sources   = list(source_numbers.keys())
    for i in range(len(sources)):
        for j in range(i+1, len(sources)):
            s1    = sources[i]
            s2    = sources[j]
            nums1 = source_numbers[s1]
            nums2 = source_numbers[s2]
            for word in set(nums1) & set(nums2):
                n1 = nums1[word]
                n2 = nums2[word]
                if n1 != n2:
                    conflicts.append({
                        "source1": s1,
                        "source2": s2,
                        "word":    word,
                        "num1":    n1,
                        "num2":    n2,
                        "text":    (
                            f"{s1} reports {n1} {word} — "
                            f"{s2} reports {n2} {word}"
                        ),
                    })
    return conflicts


# ════════════════════════════════════════════════════════════
# STEP 4 — GENERATE INTELLIGENCE REPORT WITH GROQ
# ════════════════════════════════════════════════════════════

def _generate_report_groq(
    topic:     str,
    articles:  list,
    timeline:  list,
    conflicts: list,
) -> dict:
    """
    Use Groq to synthesize all evidence into
    a structured intelligence report.
    """
    if not GROQ_OK:
        return None

    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    # build context
    context_lines = []
    for art in articles[:10]:
        context_lines.append(
            f"[{art.get('source','')} | "
            f"{art.get('pub_date','')[:10]}] "
            f"{art.get('title','')}"
        )
    context = "\n".join(context_lines)

    conflict_text = "\n".join(
        c["text"] for c in conflicts) if conflicts else "None"

    timeline_text = "\n".join(
        f"{d['label']}: {d['count']} articles from "
        f"{', '.join(d['sources'][:3])}"
        for d in timeline
    )

    prompt = """You are an intelligence analyst for Indian news.
Generate a complete intelligence report about this topic.

Topic: {topic}

Articles (oldest to newest):
{context}

Timeline:
{timeline}

Conflicts detected:
{conflicts}

Generate a structured intelligence report as JSON:
{{
  "headline": "one sentence headline summarizing current situation",
  "current_status": "2-3 sentences on what is happening right now",
  "origin_summary": "1-2 sentences on when and how this started",
  "key_developments": [
    "development 1",
    "development 2",
    "development 3"
  ],
  "key_facts": [
    "verified fact 1",
    "verified fact 2",
    "verified fact 3"
  ],
  "what_to_watch": "1-2 sentences on what to look for next",
  "confidence": 0.0 to 1.0
}}""".format(
        topic     = topic,
        context   = context,
        timeline  = timeline_text,
        conflicts = conflict_text,
    )

    key    = _next_groq_key()
    client = Groq(api_key=key)

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_MODEL,
            messages        = [{"role":"user","content":prompt}],
            max_tokens      = 600,
            temperature     = 0.2,
            response_format = {"type": "json_object"},
        )
        raw  = resp.choices[0].message.content.strip()
        data = json.loads(raw)
        return data

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_groq(key)
        print(f"[story] Groq report error: {e}")
        return None


def _generate_report_gemini(
    topic:     str,
    articles:  list,
    timeline:  list,
    conflicts: list,
) -> dict:
    """Gemini fallback for report generation."""
    if not GEMINI_OK:
        return None

    keys = [k for k in settings.GEMINI_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    context = "\n".join(
        f"[{a.get('source','')}] {a.get('title','')}"
        for a in articles[:8]
    )

    key = _next_gemini_key()
    try:
        genai.configure(api_key=key)
        model = genai.GenerativeModel(settings.GEMINI_MODEL)

        prompt = """Generate intelligence report for: {topic}

Articles: {context}

Reply ONLY with JSON:
{{
  "headline": "one sentence",
  "current_status": "2-3 sentences",
  "origin_summary": "1-2 sentences",
  "key_developments": ["dev1","dev2","dev3"],
  "key_facts": ["fact1","fact2","fact3"],
  "what_to_watch": "1-2 sentences",
  "confidence": 0.0 to 1.0
}}""".format(topic=topic, context=context)

        resp = model.generate_content(prompt)
        raw  = resp.text.strip()
        raw  = raw.replace("```json","").replace("```","").strip()
        return json.loads(raw)

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_gemini(key)
        print(f"[story] Gemini report error: {e}")
        return None


# ════════════════════════════════════════════════════════════
# MAIN REPORT FUNCTION
# ════════════════════════════════════════════════════════════

def generate_report(
    topic: str,
    state: str = "",
    days:  int = 7,
) -> dict:
    """
    Generate complete story intelligence report.

    Args:
        topic — what to report on (e.g. "cyclone Odisha")
        state — filter by state
        days  — how many days back to look

    Returns full report dict.
    """
    print(f"\n[story] Generating report for: '{topic}'")

    # step 1 — gather articles
    articles = gather_articles(topic, state, days)

    if not articles:
        return {
            "success":  False,
            "topic":    topic,
            "error":    "No articles found for this topic.",
            "articles": [],
        }

    # step 2 — build timeline
    timeline = build_story_timeline(articles)

    # step 3 — find conflicts
    conflicts = find_conflicts(articles)

    # step 4 — origin info
    first  = articles[0]
    latest = articles[-1]

    try:
        first_dt  = datetime.strptime(
            first.get("pub_date","")[:10], "%Y-%m-%d")
        latest_dt = datetime.strptime(
            latest.get("pub_date","")[:10], "%Y-%m-%d")
        days_running = (latest_dt - first_dt).days + 1
    except Exception:
        days_running = len(timeline)

    # step 5 — generate report
    report_data = _generate_report_groq(
        topic, articles, timeline, conflicts)
    if not report_data:
        report_data = _generate_report_gemini(
            topic, articles, timeline, conflicts)
    if not report_data:
        report_data = {
            "headline":         f"Latest updates on {topic}",
            "current_status":   f"{len(articles)} articles found.",
            "origin_summary":   f"First reported by "
                                f"{first.get('source','')} on "
                                f"{first.get('pub_date','')[:10]}.",
            "key_developments": [],
            "key_facts":        [],
            "what_to_watch":    "",
            "confidence":       0.5,
        }

    # all sources
    all_sources = list(set(
        a.get("source","") for a in articles))
    verified    = any(
        a.get("trust_tier",2) == 1 for a in articles)

    print(f"[story] Report generated — "
          f"{len(articles)} articles, "
          f"{len(timeline)} days, "
          f"{len(conflicts)} conflicts")

    return {
        "success":       True,
        "topic":         topic,
        "headline":      report_data.get("headline",""),
        "current_status":report_data.get("current_status",""),
        "origin_summary":report_data.get("origin_summary",""),
        "key_developments":report_data.get(
                           "key_developments",[]),
        "key_facts":     report_data.get("key_facts",[]),
        "what_to_watch": report_data.get("what_to_watch",""),
        "confidence":    float(report_data.get(
                         "confidence",0.7)),
        "timeline":      timeline,
        "conflicts":     conflicts,
        "articles":      articles,
        "all_sources":   all_sources,
        "article_count": len(articles),
        "days_running":  days_running,
        "first_report":  {
            "source":  first.get("source",""),
            "date":    first.get("pub_date","")[:10],
            "title":   first.get("title",""),
        },
        "latest_report": {
            "source":  latest.get("source",""),
            "date":    latest.get("pub_date","")[:10],
            "title":   latest.get("title",""),
        },
        "is_verified":   verified,
        "state":         state,
    }


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("STORY AGENT — SELF TEST")
    print("=" * 50)

    topics = [
        ("cyclone odisha",  "Odisha"),
        ("flood",           "Odisha"),
        ("UPI fraud",       ""),
    ]

    for topic, state in topics:
        print(f"\nTopic: '{topic}' State: '{state or 'All'}'")
        report = generate_report(topic, state, days=7)

        if report["success"]:
            print(f"  Headline     : {report['headline'][:80]}")
            print(f"  Status       : "
                  f"{report['current_status'][:100]}")
            print(f"  Articles     : {report['article_count']}")
            print(f"  Days running : {report['days_running']}")
            print(f"  Sources      : "
                  f"{', '.join(report['all_sources'][:5])}")
            print(f"  Conflicts    : {len(report['conflicts'])}")
            print(f"  First report : "
                  f"{report['first_report']['source']} on "
                  f"{report['first_report']['date']}")
            print(f"  Confidence   : "
                  f"{report['confidence']:.0%}")
        else:
            print(f"  Failed: {report['error']}")

    print("\nstory_agent OK")