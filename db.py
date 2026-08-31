"""
db.py — single SQLite database for all agents
One file, one connection, clean schema from day one.
"""

import sqlite3
import hashlib
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "config"))
import settings


def get_conn():
    """Get DB connection with WAL mode for safe concurrent access."""
    os.makedirs(os.path.dirname(settings.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(settings.DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """
    Create all tables on first run.
    Safe to call multiple times — will not overwrite existing data.
    """
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS articles (
            id              TEXT PRIMARY KEY,
            url             TEXT UNIQUE NOT NULL,
            title           TEXT NOT NULL,
            title_hi        TEXT DEFAULT '',
            title_od        TEXT DEFAULT '',
            content         TEXT DEFAULT '',
            source          TEXT DEFAULT '',
            trust_tier      INTEGER DEFAULT 2,
            trust_score     REAL DEFAULT 0.85,
            domain          TEXT DEFAULT 'General',
            subtopic        TEXT DEFAULT '',
            state           TEXT DEFAULT '',
            district        TEXT DEFAULT '',
            is_emergency    INTEGER DEFAULT 0,
            severity        TEXT DEFAULT '',
            is_verified     INTEGER DEFAULT 0,
            story_id        TEXT DEFAULT '',
            pub_date        TEXT DEFAULT '',
            collected_at    TEXT DEFAULT '',
            language        TEXT DEFAULT 'en',
            language_name   TEXT DEFAULT 'English',
            script          TEXT DEFAULT 'Latin',
            credibility_score REAL DEFAULT 0.80,
            credibility_label TEXT DEFAULT 'CREDIBLE',
            bias_score      INTEGER DEFAULT 0,
            bias_level      TEXT DEFAULT 'MINIMAL',
            is_biased       INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS stories (
            story_id      TEXT PRIMARY KEY,
            title         TEXT DEFAULT '',
            domain        TEXT DEFAULT '',
            state         TEXT DEFAULT '',
            district      TEXT DEFAULT '',
            first_seen    TEXT DEFAULT '',
            last_seen     TEXT DEFAULT '',
            article_count INTEGER DEFAULT 1,
            is_emergency  INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS run_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            run_time     TEXT DEFAULT '',
            articles_in  INTEGER DEFAULT 0,
            articles_new INTEGER DEFAULT 0,
            status       TEXT DEFAULT '',
            error        TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS agent_log (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id        TEXT DEFAULT '',
            run_time      TEXT DEFAULT '',
            step_number   INTEGER DEFAULT 0,
            agent_name    TEXT DEFAULT '',
            status        TEXT DEFAULT '',
            model_used    TEXT DEFAULT '',
            input_count   INTEGER DEFAULT 0,
            output_count  INTEGER DEFAULT 0,
            duration_ms   INTEGER DEFAULT 0,
            fallback_used INTEGER DEFAULT 0,
            fallback_from TEXT DEFAULT '',
            fallback_to   TEXT DEFAULT '',
            error_msg     TEXT DEFAULT '',
            details       TEXT DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_agent_log_run
            ON agent_log(run_id);
        CREATE INDEX IF NOT EXISTS idx_agent_log_time
            ON agent_log(run_time);

        CREATE INDEX IF NOT EXISTS idx_domain
            ON articles(domain);
        CREATE INDEX IF NOT EXISTS idx_state
            ON articles(state);
        CREATE INDEX IF NOT EXISTS idx_district
            ON articles(district);
        CREATE INDEX IF NOT EXISTS idx_pub_date
            ON articles(pub_date);
        CREATE INDEX IF NOT EXISTS idx_emergency
            ON articles(is_emergency);
        CREATE INDEX IF NOT EXISTS idx_story
            ON articles(story_id);
    """)
    conn.commit()
    conn.close()
    print("[db] Tables ready")


def make_id(url: str) -> str:
    """Create stable unique ID from URL."""
    return hashlib.md5(url.encode()).hexdigest()


def insert_article(data: dict) -> bool:
    """
    Insert one article into DB.
    Returns True if new article, False if duplicate.
    """
    if not data.get("url") or not data.get("title"):
        return False

    article_id = make_id(data["url"])
    now        = datetime.utcnow().isoformat()

    conn = get_conn()
    try:
        conn.execute("""
            INSERT OR IGNORE INTO articles (
                id, url, title, title_hi, title_od,
                content, source, trust_tier, trust_score,
                domain, subtopic, state, district,
                is_emergency, severity, is_verified,
                story_id, pub_date, collected_at,
                language, language_name, script,
                credibility_score, credibility_label,
                bias_score, bias_level, is_biased
            ) VALUES (
                :id, :url, :title, :title_hi, :title_od,
                :content, :source, :trust_tier, :trust_score,
                :domain, :subtopic, :state, :district,
                :is_emergency, :severity, :is_verified,
                :story_id, :pub_date, :collected_at,
                :language, :language_name, :script,
                :credibility_score, :credibility_label,
                :bias_score, :bias_level, :is_biased
            )
        """, {
            "id":               article_id,
            "url":              data.get("url", ""),
            "title":            data.get("title", "")[:500],
            "title_hi":         data.get("title_hi", ""),
            "title_od":         data.get("title_od", ""),
            "content":          data.get("content", "")[:settings.MAX_CONTENT_CHARS],
            "source":           data.get("source", ""),
            "trust_tier":       data.get("trust_tier", 2),
            "trust_score":      data.get("trust_score", 0.85),
            "domain":           data.get("domain", "General"),
            "subtopic":         data.get("subtopic", ""),
            "state":            data.get("state", ""),
            "district":         data.get("district", ""),
            "is_emergency":     int(data.get("is_emergency", False)),
            "severity":         data.get("severity", ""),
            "is_verified":      int(data.get("is_verified", False)),
            "story_id":         data.get("story_id", ""),
            "pub_date":         data.get("pub_date", now[:10]),
            "collected_at":     now,
            "language":         data.get("language", "en"),
            "language_name":    data.get("language_name", "English"),
            "script":           data.get("script", "Latin"),
            "credibility_score": data.get("credibility_score", 0.80),
            "credibility_label": data.get("credibility_label", "CREDIBLE"),
            "bias_score":       data.get("bias_score", 0),
            "bias_level":       data.get("bias_level", "MINIMAL"),
            "is_biased":        int(data.get("is_biased", False)),
        })
        changed = conn.execute("SELECT changes() as c").fetchone()["c"]
        conn.commit()
        return changed > 0

    except Exception as e:
        print(f"[db] insert error: {e}")
        return False

    finally:
        conn.close()


def get_articles(
    state=None,
    district=None,
    domain=None,
    days=7,
    emergency_only=False,
    limit=200,
) -> list:
    """
    Fetch articles with filters.
    Returns list of dicts.
    """
    conn  = get_conn()
    since = (datetime.utcnow() - timedelta(days=days)).isoformat()

    where  = ["collected_at >= ?"]
    params = [since]

    if state:
        where.append("state = ?")
        params.append(state)
    if district:
        where.append("district = ?")
        params.append(district)
    if domain and domain != "All":
        where.append("domain = ?")
        params.append(domain)
    if emergency_only:
        where.append("is_emergency = 1")

    sql = """
        SELECT * FROM articles
        WHERE {}
        ORDER BY collected_at DESC
        LIMIT ?
    """.format(" AND ".join(where))

    params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_states() -> list:
    """All states currently in DB."""
    conn = get_conn()
    rows = conn.execute("""
        SELECT DISTINCT state FROM articles
        WHERE state != ''
        ORDER BY state
    """).fetchall()
    conn.close()
    return [r["state"] for r in rows]


def get_districts(state: str) -> list:
    """All districts for a given state in DB."""
    conn = get_conn()
    rows = conn.execute("""
        SELECT DISTINCT district FROM articles
        WHERE state = ? AND district != ''
        ORDER BY district
    """, (state,)).fetchall()
    conn.close()
    return [r["district"] for r in rows]


def get_stats() -> dict:
    """Dashboard KPI numbers."""
    conn     = get_conn()
    today    = datetime.utcnow().date().isoformat()
    week_ago = (datetime.utcnow() - timedelta(days=7)).isoformat()

    total     = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    today_n   = conn.execute(
        "SELECT COUNT(*) FROM articles WHERE pub_date = ?",
        (today,)).fetchone()[0]
    week_n    = conn.execute(
        "SELECT COUNT(*) FROM articles WHERE collected_at >= ?",
        (week_ago,)).fetchone()[0]
    emergency = conn.execute(
        "SELECT COUNT(*) FROM articles WHERE is_emergency = 1"
    ).fetchone()[0]
    states_n  = conn.execute(
        "SELECT COUNT(DISTINCT state) FROM articles WHERE state != ''"
    ).fetchone()[0]

    domain_counts = {}
    for row in conn.execute("""
        SELECT domain, COUNT(*) as n
        FROM articles
        GROUP BY domain
        ORDER BY n DESC
    """).fetchall():
        domain_counts[row["domain"]] = row["n"]

    conn.close()
    return {
        "total":       total,
        "today":       today_n,
        "this_week":   week_n,
        "emergency":   emergency,
        "states":      states_n,
        "by_domain":   domain_counts,
    }


def log_run(articles_in=0, articles_new=0, status="ok", error=""):
    """Log each pipeline run."""
    conn = get_conn()
    conn.execute("""
        INSERT INTO run_log (run_time, articles_in, articles_new, status, error)
        VALUES (?, ?, ?, ?, ?)
    """, (datetime.utcnow().isoformat(), articles_in, articles_new, status, error))
    conn.commit()
    conn.close()


# ════════════════════════════════════════════════════════════
# AGENT LOG
# ════════════════════════════════════════════════════════════

def log_agent_step(
    run_id:        str,
    step_number:   int,
    agent_name:    str,
    status:        str,          # "ok" / "error" / "fallback" / "skipped"
    model_used:    str  = "",    # "groq" / "gemini" / "keywords" / "rules"
    input_count:   int  = 0,     # articles/items going IN
    output_count:  int  = 0,     # articles/items coming OUT
    duration_ms:   int  = 0,     # milliseconds taken
    fallback_used: bool = False,
    fallback_from: str  = "",    # e.g. "groq"
    fallback_to:   str  = "",    # e.g. "gemini"
    error_msg:     str  = "",
    details:       str  = "",    # JSON string of extra info
):
    """Log one agent step from a pipeline run."""
    conn = get_conn()
    conn.execute("""
        INSERT INTO agent_log (
            run_id, run_time, step_number, agent_name,
            status, model_used, input_count, output_count,
            duration_ms, fallback_used, fallback_from,
            fallback_to, error_msg, details
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        run_id,
        datetime.utcnow().isoformat(),
        step_number,
        agent_name,
        status,
        model_used,
        input_count,
        output_count,
        duration_ms,
        int(fallback_used),
        fallback_from,
        fallback_to,
        error_msg[:500] if error_msg else "",
        details[:1000] if details else "",
    ))
    conn.commit()
    conn.close()


def get_agent_logs(last_n_runs: int = 5) -> list:
    """
    Get agent logs for the last N pipeline runs.
    Returns list of run dicts, each with list of step dicts.
    Sorted newest first.
    """
    conn = get_conn()

    # get distinct run_ids ordered by time, limit to last N
    run_ids = conn.execute("""
        SELECT DISTINCT run_id, MIN(run_time) as first_time
        FROM agent_log
        GROUP BY run_id
        ORDER BY first_time DESC
        LIMIT ?
    """, (last_n_runs,)).fetchall()

    if not run_ids:
        conn.close()
        return []

    runs = []
    for row in run_ids:
        rid   = row["run_id"]
        rtime = row["first_time"]

        steps = conn.execute("""
            SELECT * FROM agent_log
            WHERE run_id = ?
            ORDER BY step_number ASC
        """, (rid,)).fetchall()

        step_list = [dict(s) for s in steps]

        # summary stats for this run
        total_steps    = len(step_list)
        ok_steps       = sum(1 for s in step_list if s["status"] == "ok")
        error_steps    = sum(1 for s in step_list if s["status"] == "error")
        fallback_steps = sum(1 for s in step_list if s["fallback_used"])
        total_duration = sum(s["duration_ms"] for s in step_list)

        runs.append({
            "run_id":            rid,
            "run_time":          rtime,
            "steps":             step_list,
            "total_steps":       total_steps,
            "ok_steps":          ok_steps,
            "error_steps":       error_steps,
            "fallback_steps":    fallback_steps,
            "total_duration_ms": total_duration,
        })

    conn.close()
    return runs


def get_latest_run_id() -> str:
    """Get the run_id of the most recent pipeline run."""
    conn = get_conn()
    row  = conn.execute("""
        SELECT run_id FROM agent_log
        ORDER BY run_time DESC LIMIT 1
    """).fetchone()
    conn.close()
    return row["run_id"] if row else ""


def purge_old():
    """Delete articles older than DAYS_TO_KEEP setting."""
    conn    = get_conn()
    cutoff  = (datetime.utcnow() - timedelta(days=settings.DAYS_TO_KEEP)).isoformat()
    deleted = conn.execute(
        "DELETE FROM articles WHERE collected_at < ?", (cutoff,)
    ).rowcount
    conn.commit()
    conn.close()
    print(f"[db] Purged {deleted} old articles")
    return deleted


if __name__ == "__main__":
    init_db()
    stats = get_stats()
    print(f"Total articles : {stats['total']}")
    print(f"Today          : {stats['today']}")
    print(f"This week      : {stats['this_week']}")
    print(f"Emergencies    : {stats['emergency']}")
    print(f"States         : {stats['states']}")
    print("db.py OK")