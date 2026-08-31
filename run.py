"""
run.py — single entry point for everything
Usage:
  python run.py setup              — first time setup
  python run.py pipeline           — run pipeline once
  python run.py pipeline --loop    — run every 6h forever
  python run.py pipeline --state Odisha --district Puri
  python run.py ui                 — open Streamlit dashboard
  python run.py chat "your query"  — ask a question
  python run.py status             — show DB stats
  python run.py purge              — delete old articles
"""

import os
import sys
import time
import argparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "config"))

import settings
import db


# ════════════════════════════════════════════════════════════
# COMMANDS
# ════════════════════════════════════════════════════════════

def cmd_setup():
    """First time setup — create DB tables and verify config."""
    print("\n=== News AI Agent — Setup ===\n")

    # create DB
    db.init_db()
    print("  Database tables created")

    # create folders
    os.makedirs(settings.CHROMA_DIR,  exist_ok=True)
    os.makedirs(os.path.dirname(settings.DISTRICTS_CACHE),
                exist_ok=True)
    print("  Folders created")

    # check Groq keys
    groq_keys = [k for k in settings.GROQ_API_KEYS
                 if not k.startswith("your_")]
    if groq_keys:
        print(f"  Groq keys     : {len(groq_keys)} configured")
    else:
        print("  WARNING: No Groq keys set in config/settings.py")

    # check Gemini keys
    gem_keys = [k for k in settings.GEMINI_API_KEYS
                if not k.startswith("your_")]
    if gem_keys:
        print(f"  Gemini keys   : {len(gem_keys)} configured")
    else:
        print("  WARNING: No Gemini keys set in config/settings.py")

    # check Tavily
    if settings.TAVILY_API_KEY:
        print("  Tavily search : configured")
    else:
        print("  Tavily search : not set "
              "(DuckDuckGo fallback will be used)")

    # check HuggingFace
    if settings.HF_TOKEN:
        print("  HuggingFace   : configured")
    else:
        print("  HuggingFace   : not set (Groq/Gemini used for translation)")

    # check RSS sources
    print(f"  RSS sources   : {len(settings.RSS_SOURCES)} configured")
    print(f"  Domains       : {list(settings.DOMAINS.keys())}")
    print(f"  States        : {len(settings.INDIAN_STATES)} states loaded")

    print("\nSetup complete.")
    print("Next step: python run.py pipeline --state Odisha")


def cmd_pipeline(
    loop:     bool = False,
    state:    str  = "",
    district: str  = "",
    domain:   str  = "",
):
    """Run full pipeline once or in loop."""
    from orchestrator import run_pipeline

    if loop:
        print(f"Starting pipeline loop "
              f"(every {settings.PIPELINE_INTERVAL_HOURS}h)...")
        print("Press Ctrl+C to stop\n")

        while True:
            try:
                run_pipeline(
                    state    = state,
                    district = district,
                    domain   = domain,
                )
                next_time = datetime.utcnow().strftime("%H:%M UTC")
                print(f"\nNext run in "
                      f"{settings.PIPELINE_INTERVAL_HOURS}h. "
                      f"Current time: {next_time}")
                time.sleep(
                    settings.PIPELINE_INTERVAL_HOURS * 3600)

            except KeyboardInterrupt:
                print("\nStopped by user.")
                break
            except Exception as e:
                print(f"Pipeline error: {e} — retrying in 30 min")
                time.sleep(1800)
    else:
        result = run_pipeline(
            state    = state,
            district = district,
            domain   = domain,
        )
        print(f"\nPipeline complete.")
        print(f"  New articles : {result['stored']}")
        print(f"  Emergencies  : {result['emergencies']}")
        print(f"  Duration     : {result['duration']}s")
        if result["errors"]:
            print(f"  Errors       : {result['errors']}")


def cmd_ui():
    """Launch Streamlit dashboard."""
    import subprocess
    print("Starting dashboard at http://localhost:8501")
    print("Press Ctrl+C to stop\n")
    subprocess.run([
        sys.executable, "-m", "streamlit", "run",
        "dashboard.py",
        "--server.headless", "false",
    ])


def cmd_chat(question: str,
             state:    str = "",
             district: str = "",
             language: str = "English"):
    """Ask a question from command line."""
    from agents.chat_agent import chat

    print(f"\nQuestion : {question}")
    print(f"Filters  : state={state or 'All'} "
          f"district={district or 'All'}\n")

    result = chat(
        question = question,
        state    = state,
        district = district,
        language = language,
    )

    print(f"Method   : {result['method']}")
    print(f"Sources  : {result['source_count']}")
    print(f"\nAnswer:\n{result['answer']}")

    if result["articles"]:
        print(f"\nTop sources used:")
        for art in result["articles"][:3]:
            print(f"  - {art.get('title','')[:60]} "
                  f"[{art.get('source','')}]")


def cmd_status():
    """Show current DB and system status."""
    print("\n=== News AI Agent — Status ===\n")

    stats = db.get_stats()
    print(f"  Total articles : {stats['total']}")
    print(f"  Today          : {stats['today']}")
    print(f"  This week      : {stats['this_week']}")
    print(f"  Emergencies    : {stats['emergency']}")
    print(f"  States covered : {stats['states']}")

    print(f"\n  By domain:")
    for domain, count in stats["by_domain"].items():
        print(f"    {domain:<25} {count}")

    # RAG store
    try:
        from agents.rag_agent import get_count
        rag_count = get_count()
        print(f"\n  RAG store      : {rag_count} embeddings")
    except Exception:
        print(f"\n  RAG store      : unavailable")

    # district cache
    if os.path.exists(settings.DISTRICTS_CACHE):
        import json
        with open(settings.DISTRICTS_CACHE, "r") as f:
            cache = json.load(f)
        total_districts = sum(len(v) for v in cache.values())
        print(f"  District cache : {len(cache)} states, "
              f"{total_districts} districts")
    else:
        print(f"  District cache : not built yet "
              f"(run pipeline to build)")

    # keys status
    groq_ok = any(not k.startswith("your_")
                  for k in settings.GROQ_API_KEYS)
    gem_ok  = any(not k.startswith("your_")
                  for k in settings.GEMINI_API_KEYS)
    print(f"\n  Groq key       : {'OK' if groq_ok else 'NOT SET'}")
    print(f"  Gemini key     : {'OK' if gem_ok else 'NOT SET'}")
    print(f"  RSS sources    : {len(settings.RSS_SOURCES)}")


def cmd_purge():
    """Delete articles older than DAYS_TO_KEEP."""
    deleted = db.purge_old()
    print(f"Purged {deleted} old articles "
          f"(older than {settings.DAYS_TO_KEEP} days)")


# ════════════════════════════════════════════════════════════
# CLI ARGUMENT PARSER
# ════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="News AI Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run.py setup
  python run.py pipeline
  python run.py pipeline --state Odisha
  python run.py pipeline --state Odisha --district Puri
  python run.py pipeline --loop
  python run.py pipeline --loop --state Odisha
  python run.py ui
  python run.py chat "What is happening in Odisha?"
  python run.py chat "Puri flood news" --state Odisha --district Puri
  python run.py status
  python run.py purge
        """
    )

    parser.add_argument(
        "command",
        choices=["setup", "pipeline", "ui",
                 "chat", "status", "purge"],
        help="Command to run",
    )
    parser.add_argument(
        "question",
        nargs="?",
        default="",
        help="Question for chat command",
    )
    parser.add_argument(
        "--loop",
        action="store_true",
        help="Run pipeline in loop mode every 6 hours",
    )
    parser.add_argument(
        "--state",
        default="",
        help="Filter by Indian state (e.g. Odisha)",
    )
    parser.add_argument(
        "--district",
        default="",
        help="Filter by district (e.g. Puri)",
    )
    parser.add_argument(
        "--domain",
        default="",
        help="Filter by domain (e.g. Crime)",
    )
    parser.add_argument(
        "--language",
        default="English",
        choices=["English", "Hindi", "Odia"],
        help="Response language for chat",
    )

    args = parser.parse_args()

    # always init DB
    db.init_db()

    if args.command == "setup":
        cmd_setup()

    elif args.command == "pipeline":
        cmd_pipeline(
            loop     = args.loop,
            state    = args.state,
            district = args.district,
            domain   = args.domain,
        )

    elif args.command == "ui":
        cmd_ui()

    elif args.command == "chat":
        if not args.question:
            print("Usage: python run.py chat \"your question\"")
            sys.exit(1)
        cmd_chat(
            question = args.question,
            state    = args.state,
            district = args.district,
            language = args.language,
        )

    elif args.command == "status":
        cmd_status()

    elif args.command == "purge":
        cmd_purge()


if __name__ == "__main__":
    main()