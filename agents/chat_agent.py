"""
agents/chat_agent.py
AI Chat — answers questions using real fetched articles.
Chain: RAG search → Live search if empty → Groq → Gemini → fallback
Works for questions in English, Hindi, Odia automatically.
"""

import os
import sys
import json
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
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


# ════════════════════════════════════════════════════════════
# STEP 1 — RAG SEARCH
# ════════════════════════════════════════════════════════════

def _search_rag(question: str,
                state: str = "",
                district: str = "",
                domain: str = "") -> list:
    """
    Search ChromaDB for relevant articles.
    Returns list of article dicts.
    """
    try:
        from agents.rag_agent import search
        results = search(
            query     = question,
            n_results = 10,
            state     = state,
            district  = district,
            domain    = domain,
        )
        return results
    except Exception as e:
        print(f"[chat] RAG search error: {e}")
        return []


# ════════════════════════════════════════════════════════════
# STEP 2 — LIVE SEARCH FALLBACK
# ════════════════════════════════════════════════════════════

def _search_live(question: str,
                state: str = "",
                district: str = "") -> list:
    """
    Live search when RAG returns nothing.
    Builds smart query from question + state + district.
    """
    try:
        from agents.fetcher_agent import live_search

        # build query
        location = ""
        if district and state:
            location = f"{state} {district}"
        elif state:
            location = state

        query = f"{location} {question}".strip()
        queries = [query, f"{query} news today"]

        results = live_search(queries, max_per_query=5)
        return results
    except Exception as e:
        print(f"[chat] Live search error: {e}")
        return []


# ════════════════════════════════════════════════════════════
# STEP 3 — BUILD CONTEXT
# ════════════════════════════════════════════════════════════

def _build_context(articles: list, max_articles: int = 5) -> str:
    """
    Build context string from top articles.
    This is sent to LLM along with the question.
    """
    if not articles:
        return ""

    lines = []
    for i, art in enumerate(articles[:max_articles], 1):
        title   = art.get("title", "")
        source  = art.get("source", "Unknown")
        date    = art.get("pub_date", "")[:10]
        content = art.get("content", "") or art.get("documents", "")
        trust   = art.get("trust_label", "")

        lines.append(
            f"[{i}] {title}\n"
            f"    Source: {source} | Date: {date} | Trust: {trust}\n"
            f"    {str(content)[:200]}"
        )

    return "\n\n".join(lines)


# ════════════════════════════════════════════════════════════
# STEP 4 — GROQ ANSWER
# ════════════════════════════════════════════════════════════

def _answer_by_groq(question: str, context: str,
                    language: str = "English") -> str:
    """
    Generate answer using Groq LLM.
    Uses real article context — not hallucinated.
    Responds in the same language as the question.
    """
    if not GROQ_OK:
        return ""

    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return ""

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """You are a trusted Indian news assistant.
Answer the question using ONLY the news articles provided below.
Be concise — 3 to 5 sentences.
Cite sources by name and date like: (Source: IMD, April 20).
If articles do not have enough information say so clearly.
Respond in {language}.

Question: {question}

News Articles:
{context}

Answer:""".format(
        language = language,
        question = question,
        context  = context,
    )

    try:
        resp = client.chat.completions.create(
            model       = settings.GROQ_MODEL,
            messages    = [{"role": "user", "content": prompt}],
            max_tokens  = 400,
            temperature = 0.2,
        )
        return resp.choices[0].message.content.strip()

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_groq(key)
        print(f"[chat] Groq error: {e}")
        return ""


# ════════════════════════════════════════════════════════════
# STEP 5 — GEMINI FALLBACK
# ════════════════════════════════════════════════════════════

def _answer_by_gemini(question: str, context: str,
                    language: str = "English") -> str:
    """
    Generate answer using Gemini LLM.
    Fallback when Groq fails.
    """
    if not GEMINI_OK:
        return ""

    keys = [k for k in settings.GEMINI_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return ""

    key = _next_gemini_key()

    try:
        genai.configure(api_key=key)
        model = genai.GenerativeModel(settings.GEMINI_MODEL)

        prompt = """You are a trusted Indian news assistant.
Answer using ONLY these articles. Be concise — 3 to 5 sentences.
Cite sources by name. Respond in {language}.

Question: {question}

Articles:
{context}

Answer:""".format(
            language = language,
            question = question,
            context  = context,
        )

        resp = model.generate_content(prompt)
        return resp.text.strip()

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err or "quota" in err:
            _cooldown_gemini(key)
        print(f"[chat] Gemini error: {e}")
        return ""


# ════════════════════════════════════════════════════════════
# STEP 6 — FALLBACK SUMMARY
# ════════════════════════════════════════════════════════════

def _answer_fallback(articles: list) -> str:
    """
    Simple fallback when no LLM available.
    Just lists article titles and sources.
    """
    if not articles:
        return "No relevant articles found. Try running the pipeline first."

    lines = ["Here are the latest relevant articles:\n"]
    for art in articles[:5]:
        title  = art.get("title", "")
        source = art.get("source", "")
        date   = art.get("pub_date", "")[:10]
        lines.append(f"• {title} [{source}, {date}]")

    return "\n".join(lines)


# ════════════════════════════════════════════════════════════
# MAIN CHAT FUNCTION
# ════════════════════════════════════════════════════════════

def chat(
    question: str,
    state:    str = "",
    district: str = "",
    domain:   str = "",
    language: str = "English",
) -> dict:
    """
    Main chat entry point.
    Args:
        question — user question in any language
        state    — selected state filter
        district — selected district filter
        domain   — selected domain filter
        language — response language (English/Hindi/Odia)

    Returns dict:
    {
        answer   : str,
        articles : list,
        method   : str,
        source_count : int,
    }
    """
    print(f"\n[chat] Question: '{question[:80]}'")
    print(f"[chat] Filters: state={state or 'All'} "
        f"district={district or 'All'} "
        f"domain={domain or 'All'} "
        f"language={language}")

    # step 1 — RAG search
    articles = _search_rag(question, state, district, domain)
    live_fetched = False

    # step 2 — live search if RAG empty
    if not articles:
        print("[chat] RAG empty — trying live search...")
        articles     = _search_live(question, state, district)
        live_fetched = True

    if not articles:
        return {
            "answer":       "No articles found. Please run the pipeline first "
                            "or try a different question.",
            "articles":     [],
            "method":       "none",
            "source_count": 0,
            "live_fetched": False,
        }

    # step 3 — build context
    context = _build_context(articles, max_articles=5)

    # step 4 — generate answer
    method = "fallback"
    answer = _answer_by_groq(question, context, language)
    if answer:
        method = "groq"
    else:
        answer = _answer_by_gemini(question, context, language)
        if answer:
            method = "gemini"
        else:
            answer = _answer_fallback(articles)

    print(f"[chat] Answer via {method} "
        f"({len(articles)} articles used)")

    return {
        "answer":       answer,
        "articles":     articles[:10],
        "method":       method,
        "source_count": len(articles),
        "live_fetched": live_fetched,
    }


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("CHAT AGENT — SELF TEST")
    print("=" * 50)

    questions = [
        {
            "question": "What is the latest news from Odisha?",
            "state":    "Odisha",
            "district": "",
            "domain":   "",
            "language": "English",
        },
        {
            "question": "Tell me about floods in Puri",
            "state":    "Odisha",
            "district": "Puri",
            "domain":   "Accident / Disaster",
            "language": "English",
        },
        {
            "question": "ओडिशा में क्या हो रहा है?",
            "state":    "Odisha",
            "district": "",
            "domain":   "",
            "language": "Hindi",
        },
    ]

    for q in questions:
        print(f"\n{'='*40}")
        result = chat(
            question = q["question"],
            state    = q["state"],
            district = q["district"],
            domain   = q["domain"],
            language = q["language"],
        )
        print(f"Method   : {result['method']}")
        print(f"Sources  : {result['source_count']}")
        print(f"Answer   :\n{result['answer'][:300]}")

    print("\nchat_agent OK")