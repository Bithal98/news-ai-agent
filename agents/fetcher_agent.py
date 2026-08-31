"""
agents/fetcher_agent.py
Job 1 — fetch from national RSS sources
Job 2 — live search for state/district specific news
Job 3 — fetch full article content from URL
Job 4 — combine and deduplicate
"""

import os
import sys
import requests
import feedparser
from datetime import datetime
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
import settings

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# ── DuckDuckGo ───────────────────────────────────────────────
try:
    from duckduckgo_search import DDGS
    DDG_OK = True
except ImportError:
    DDG_OK = False
    print("[fetcher] duckduckgo-search not installed")

# ── Tavily ───────────────────────────────────────────────────
TAVILY_OK = bool(settings.TAVILY_API_KEY)


# ════════════════════════════════════════════════════════════
# JOB 1 — RSS FETCH
# ════════════════════════════════════════════════════════════

def fetch_rss(source_name: str, source_info: dict) -> list:
    """
    Fetch one RSS feed.
    Returns list of raw article dicts.
    """
    url      = source_info["url"]
    articles = []

    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        feed = feedparser.parse(resp.content)

        for entry in feed.entries[:settings.MAX_ARTICLES_PER_SOURCE]:
            title   = entry.get("title", "").strip()
            link    = entry.get("link",  "").strip()
            summary = entry.get("summary", "").strip()

            if not title or not link:
                continue

            # clean HTML from summary
            if summary:
                try:
                    summary = BeautifulSoup(
                        summary, "lxml"
                    ).get_text(" ", strip=True)
                except Exception:
                    pass

            # parse publish date
            pub_date = ""
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                try:
                    pub_date = datetime(
                        *entry.published_parsed[:6]
                    ).date().isoformat()
                except Exception:
                    pass
            if not pub_date:
                pub_date = datetime.utcnow().date().isoformat()

            articles.append({
                "url":        link,
                "title":      title,
                "content":    summary,
                "source":     source_name,
                "trust_tier": source_info.get("tier", 2),
                "trust_score": source_info.get(
                    "trust",
                    1.0 if source_info.get("tier") == 1 else 0.85
                ),
                "geo_hint":   source_info.get("geo", ""),
                "pub_date":   pub_date,
            })

    except Exception as e:
        print(f"  [fetcher] SKIP {source_name}: {e}")

    return articles


def fetch_all_rss() -> list:
    """
    Fetch all RSS sources from settings.
    Returns combined list of raw articles.
    """
    all_articles = []
    ok           = 0
    failed       = 0

    print(f"[fetcher] Fetching {len(settings.RSS_SOURCES)} RSS sources...")

    for name, info in settings.RSS_SOURCES.items():
        print(f"  {name}...", end=" ", flush=True)
        arts = fetch_rss(name, info)
        if arts:
            print(f"{len(arts)} articles")
            all_articles.extend(arts)
            ok += 1
        else:
            print("0 (failed or empty)")
            failed += 1

    print(f"[fetcher] RSS done — {len(all_articles)} articles "
          f"({ok} ok, {failed} failed)")
    return all_articles


# ════════════════════════════════════════════════════════════
# JOB 2 — LIVE SEARCH
# ════════════════════════════════════════════════════════════

def search_ddg(query: str, max_results: int = 10) -> list:
    """
    Search DuckDuckGo news. Free, no key needed.
    Returns list of article dicts.
    """
    if not DDG_OK:
        return []

    results = []
    try:
        with DDGS() as ddgs:
            for r in ddgs.news(
                query,
                max_results=max_results,
                safesearch="off",
            ):
                results.append({
                    "url":         r.get("url", ""),
                    "title":       r.get("title", ""),
                    "content":     r.get("body", ""),
                    "source":      r.get("source", "Web Search"),
                    "trust_tier":  3,
                    "trust_score": 0.70,
                    "geo_hint":    "",
                    "pub_date":    r.get("date",
                        datetime.utcnow().date().isoformat())[:10],
                })
    except Exception as e:
        print(f"  [fetcher] DDG error: {e}")

    return results


def search_tavily(query: str, max_results: int = 10) -> list:
    """
    Search via Tavily API.
    Only runs if TAVILY_API_KEY is set in settings.
    """
    if not TAVILY_OK:
        return []

    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key":      settings.TAVILY_API_KEY,
                "query":        query,
                "search_depth": "basic",
                "max_results":  max_results,
            },
            timeout=15,
        )
        results = []
        for r in resp.json().get("results", []):
            results.append({
                "url":         r.get("url", ""),
                "title":       r.get("title", ""),
                "content":     r.get("content", ""),
                "source":      "Tavily Search",
                "trust_tier":  3,
                "trust_score": 0.72,
                "geo_hint":    "",
                "pub_date":    datetime.utcnow().date().isoformat(),
            })
        return results

    except Exception as e:
        print(f"  [fetcher] Tavily error: {e}")
        return []


def live_search(queries: list, max_per_query: int = 10) -> list:
    """
    Run live search for a list of queries.
    Tries Tavily first, falls back to DuckDuckGo.
    Returns combined deduplicated articles.
    """
    all_results = []
    seen_urls   = set()

    for query in queries:
        print(f"  [fetcher] Live search: '{query}'")

        # try Tavily first
        results = search_tavily(query, max_per_query)

        # fallback to DDG
        if not results:
            results = search_ddg(query, max_per_query)

        for art in results:
            url = art.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                all_results.append(art)

    print(f"  [fetcher] Live search: {len(all_results)} articles found")
    return all_results


# ════════════════════════════════════════════════════════════
# JOB 3 — FULL CONTENT FETCH
# ════════════════════════════════════════════════════════════

def fetch_full_content(url: str) -> str:
    """
    Fetch full article text from URL.
    Used when RSS summary is too short (under 200 chars).
    Returns plain text or empty string on failure.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        soup = BeautifulSoup(resp.content, "lxml")

        # remove unwanted tags
        for tag in soup(["script", "style", "nav",
                          "footer", "header", "aside"]):
            tag.decompose()

        # try article containers first
        for selector in ["article", "main", ".content",
                          ".article-body", "#content", ".post-content"]:
            block = soup.select_one(selector)
            if block:
                text = block.get_text(" ", strip=True)
                if len(text) > 200:
                    return text[:settings.MAX_CONTENT_CHARS]

        # fallback — all paragraphs
        paras = soup.find_all("p")
        text  = " ".join(
            p.get_text(" ", strip=True) for p in paras
        )
        return text[:settings.MAX_CONTENT_CHARS]

    except Exception:
        return ""


def enrich_content(articles: list) -> list:
    """
    For articles with short content, fetch full text.
    Only fetches if content is under 200 chars.
    """
    enriched = 0
    for art in articles:
        if len(art.get("content", "")) < 200:
            full = fetch_full_content(art["url"])
            if full:
                art["content"] = full
                enriched += 1
    print(f"[fetcher] Content enriched: {enriched} articles")
    return articles


# ════════════════════════════════════════════════════════════
# JOB 4 — COMBINE AND DEDUPLICATE
# ════════════════════════════════════════════════════════════

def deduplicate(articles: list) -> list:
    """
    Remove duplicate articles by URL.
    Keeps first occurrence.
    """
    seen = set()
    unique = []
    for art in articles:
        url = art.get("url", "")
        if url and url not in seen:
            seen.add(url)
            unique.append(art)
    return unique


def fetch_all(state: str = "", district: str = "",
              domain: str = "") -> dict:
    """
    Main entry point for fetcher.
    Fetches RSS + live search, combines, deduplicates.

    Args:
        state    — selected state (e.g. "Odisha")
        district — selected district (e.g. "Puri")
        domain   — selected domain (e.g. "Crime") or "" for all

    Returns dict with articles and stats.
    """
    print(f"\n[fetcher] Starting fetch — "
          f"state={state or 'All'} "
          f"district={district or 'All'} "
          f"domain={domain or 'All'}")

    # step 1 — RSS fetch
    rss_articles = fetch_all_rss()

    # step 2 — live search if state selected
    live_articles = []
    if state:
        from agents.geo_agent import build_search_queries
        queries = build_search_queries(state, district, domain)
        live_articles = live_search(queries)

    # step 3 — combine
    all_articles = rss_articles + live_articles

    # step 4 — deduplicate
    unique = deduplicate(all_articles)

    print(f"[fetcher] Total unique articles: {len(unique)} "
          f"(RSS: {len(rss_articles)}, "
          f"Live: {len(live_articles)})")

    return {
        "articles":     unique,
        "total":        len(unique),
        "rss_count":    len(rss_articles),
        "live_count":   len(live_articles),
    }


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    print("=" * 50)
    print("FETCHER AGENT — SELF TEST")
    print("=" * 50)

    # test RSS only first
    print("\nTest 1 — RSS fetch only:")
    rss = fetch_all_rss()
    print(f"Total RSS articles: {len(rss)}")
    if rss:
        a = rss[0]
        print(f"Sample title  : {a['title'][:70]}")
        print(f"Sample source : {a['source']}")
        print(f"Sample date   : {a['pub_date']}")

    # test live search
    print("\nTest 2 — Live search for Odisha Puri:")
    from agents.geo_agent import build_search_queries
    queries = build_search_queries("Odisha", "Puri", "Crime")
    live    = live_search(queries[:1], max_per_query=3)
    print(f"Live search results: {len(live)}")
    if live:
        print(f"Sample: {live[0]['title'][:70]}")

    # test full fetch
    print("\nTest 3 — Full fetch for Odisha:")
    result = fetch_all(state="Odisha", district="Puri")
    print(f"Total articles : {result['total']}")
    print(f"RSS articles   : {result['rss_count']}")
    print(f"Live articles  : {result['live_count']}")

    print("\nfetcher_agent OK")





















