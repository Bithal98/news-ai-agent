"""
agents/rag_agent.py
Job 1 — embed articles into ChromaDB vector store
Job 2 — semantic search for relevant articles
Uses multilingual model — works for English, Hindi, Odia automatically.
"""

import os
os.environ["TOKENIZERS_PARALLELISM"] = "false"
import torch
torch.classes.__path__ = []


import os
import sys
import hashlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
import settings

# ── ChromaDB ──────────────────────────────────────────────────
try:
    import chromadb
    CHROMA_OK = True
except ImportError:
    CHROMA_OK = False
    print("[rag] chromadb not installed")

# ── Sentence Transformers ─────────────────────────────────────
try:
    from sentence_transformers import SentenceTransformer
    ST_OK = True
except ImportError:
    ST_OK = False
    print("[rag] sentence-transformers not installed")



# silence ChromaDB telemetry warnings
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"]     = "False"
# ── Globals loaded once ───────────────────────────────────────
_model      = None
_client     = None
_collection = None


def _get_model():
    """Load embedding model once and reuse."""
    global _model
    if _model is None and ST_OK:
        print(f"[rag] Loading embedding model "
              f"{settings.EMBEDDING_MODEL}...")
        _model = SentenceTransformer(settings.EMBEDDING_MODEL)
        print("[rag] Model loaded")
    return _model


def _get_collection():
    """Get or create ChromaDB collection."""
    global _client, _collection
    if _collection is not None:
        return _collection

    if not CHROMA_OK:
        return None

    os.makedirs(settings.CHROMA_DIR, exist_ok=True)
    _client = chromadb.PersistentClient(path=settings.CHROMA_DIR)
    _collection = _client.get_or_create_collection(
        name     = "news_articles",
        metadata = {"hnsw:space": "cosine"},
    )
    return _collection


def _make_doc_text(article: dict) -> str:
    """
    Build text to embed for each article.
    Combines title + domain + state + district + content.
    Richer text = better semantic search.
    """
    parts = []
    if article.get("title"):
        parts.append(article["title"])
    if article.get("domain"):
        parts.append(article["domain"])
    if article.get("state"):
        parts.append(article["state"])
    if article.get("district"):
        parts.append(article["district"])
    if article.get("content"):
        parts.append(article["content"][:300])
    return " | ".join(parts)


# ════════════════════════════════════════════════════════════
# JOB 1 — EMBED ARTICLES
# ════════════════════════════════════════════════════════════

def embed_articles(articles: list) -> int:
    """
    Embed articles into ChromaDB.
    Skips articles already in the store.
    Returns count of newly embedded articles.
    """
    col   = _get_collection()
    model = _get_model()

    if col is None or model is None:
        print("[rag] Skipping embed — ChromaDB or model not available")
        return 0

    # filter out already embedded articles
    new_articles = []
    for art in articles:
        url = art.get("url", "")
        if not url:
            continue
        doc_id = hashlib.md5(url.encode()).hexdigest()
        try:
            existing = col.get(ids=[doc_id])
            if not existing["ids"]:
                new_articles.append((doc_id, art))
        except Exception:
            new_articles.append((doc_id, art))

    if not new_articles:
        print("[rag] No new articles to embed")
        return 0

    # build texts and metadata
    ids       = []
    texts     = []
    metadatas = []

    for doc_id, art in new_articles:
        ids.append(doc_id)
        texts.append(_make_doc_text(art))
        metadatas.append({
            "title":        art.get("title", "")[:200],
            "source":       art.get("source", ""),
            "domain":       art.get("domain", "General"),
            "state":        art.get("state", ""),
            "district":     art.get("district", ""),
            "pub_date":     art.get("pub_date", ""),
            "trust_tier":   str(art.get("trust_tier", 2)),
            "trust_score":  str(art.get("trust_score", 0.85)),
            "trust_label":  art.get("trust_label", ""),
            "is_emergency": str(art.get("is_emergency", False)),
            "severity":     art.get("severity", ""),
            "url":          art.get("url", ""),
        })

    # embed in batches of 50
    batch_size = 50
    total_done = 0

    for i in range(0, len(ids), batch_size):
        batch_ids   = ids[i:i + batch_size]
        batch_texts = texts[i:i + batch_size]
        batch_meta  = metadatas[i:i + batch_size]

        embeddings = model.encode(
            batch_texts,
            show_progress_bar=False,
        ).tolist()

        col.add(
            ids        = batch_ids,
            embeddings = embeddings,
            documents  = batch_texts,
            metadatas  = batch_meta,
        )
        total_done += len(batch_ids)

    print(f"[rag] Embedded {total_done} new articles "
          f"(total in store: {col.count()})")
    return total_done


# ════════════════════════════════════════════════════════════
# JOB 2 — SEMANTIC SEARCH
# ════════════════════════════════════════════════════════════

def search(
    query:    str,
    n_results: int = 5,
    state:    str = "",
    district: str = "",
    domain:   str = "",
) -> list:
    """
    Semantic search in ChromaDB.
    Returns list of relevant article metadata dicts.
    Supports English, Hindi, Odia queries automatically.

    Args:
        query    — user question in any language
        n_results — number of results to return
        state    — filter by state
        district — filter by district
        domain   — filter by domain
    """
    col   = _get_collection()
    model = _get_model()

    if col is None or model is None:
        return []

    if col.count() == 0:
        print("[rag] Store is empty — run pipeline first")
        return []

    # build where filter
    conditions = []
    if state:
        conditions.append({"state": {"$eq": state}})
    if district:
        conditions.append({"district": {"$eq": district}})
    if domain and domain != "All":
        conditions.append({"domain": {"$eq": domain}})

    if len(conditions) == 0:
        where = None
    elif len(conditions) == 1:
        where = conditions[0]
    else:
        where = {"$and": conditions}

    try:
        # encode query
        query_embedding = model.encode([query]).tolist()

        kwargs = {
            "query_embeddings": query_embedding,
            "n_results":        min(n_results, col.count()),
            "include":          ["metadatas", "distances", "documents"],
        }
        if where:
            kwargs["where"] = where

        results = col.query(**kwargs)

        articles = []
        for i, meta in enumerate(results["metadatas"][0]):
            dist  = results["distances"][0][i]
            score = round(1 - dist, 3)

            articles.append({
                **meta,
                "relevance_score": score,
            })

        return articles

    except Exception as e:
        print(f"[rag] Search error: {e}")
        return []


def get_count() -> int:
    """Return number of articles in ChromaDB store."""
    col = _get_collection()
    if col is None:
        return 0
    try:
        return col.count()
    except Exception:
        return 0


def rebuild(articles: list) -> int:
    """
    Clear ChromaDB and re-embed all articles.
    Use when you want a fresh start.
    """
    col = _get_collection()
    if col is None:
        return 0

    # clear existing
    try:
        existing = col.get()
        if existing["ids"]:
            col.delete(ids=existing["ids"])
            print(f"[rag] Cleared {len(existing['ids'])} embeddings")
    except Exception:
        pass

    return embed_articles(articles)


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("RAG AGENT — SELF TEST")
    print("=" * 50)

    print(f"\nChromaDB available    : {CHROMA_OK}")
    print(f"SentenceTransformer   : {ST_OK}")

    if not CHROMA_OK or not ST_OK:
        print("Install: pip install chromadb sentence-transformers")
        sys.exit(1)

    # test articles in multiple languages
    test_articles = [
        {
            "url":         "http://test.com/1",
            "title":       "Cyclone warning issued for Odisha coast",
            "content":     "IMD issues red alert for Puri and Ganjam",
            "domain":      "Accident / Disaster",
            "state":       "Odisha",
            "district":    "Puri",
            "source":      "IMD",
            "trust_tier":  1,
            "trust_score": 1.0,
            "trust_label": "VERIFIED",
            "pub_date":    "2026-04-20",
            "is_emergency": True,
            "severity":    "A",
        },
        {
            "url":         "http://test.com/2",
            "title":       "UPI fraud case registered in Bhubaneswar",
            "content":     "Three arrested for online banking fraud",
            "domain":      "Digital Fraud",
            "state":       "Odisha",
            "district":    "Khordha",
            "source":      "OrissaPost",
            "trust_tier":  3,
            "trust_score": 0.82,
            "trust_label": "UNVERIFIED",
            "pub_date":    "2026-04-20",
            "is_emergency": False,
            "severity":    "",
        },
        {
            "url":         "http://test.com/3",
            "title":       "Mumbai flood warning heavy rains Maharashtra",
            "content":     "IMD issues orange alert for Mumbai",
            "domain":      "Accident / Disaster",
            "state":       "Maharashtra",
            "district":    "Mumbai",
            "source":      "NDTV",
            "trust_tier":  2,
            "trust_score": 0.85,
            "trust_label": "HIGH TRUST",
            "pub_date":    "2026-04-20",
            "is_emergency": True,
            "severity":    "B",
        },
        {
            "url":         "http://test.com/4",
            "title":       "ଓଡ଼ିଶାରେ ବନ୍ୟା ସତର୍କ ଜାରି",
            "content":     "ପୁରୀ ଜିଲ୍ଲାରେ ଭାରି ବର୍ଷା",
            "domain":      "Accident / Disaster",
            "state":       "Odisha",
            "district":    "Puri",
            "source":      "Dharitri",
            "trust_tier":  3,
            "trust_score": 0.80,
            "trust_label": "UNVERIFIED",
            "pub_date":    "2026-04-20",
            "is_emergency": True,
            "severity":    "A",
        },
    ]

    # embed test articles
    print("\nEmbedding test articles...")
    count = embed_articles(test_articles)
    print(f"Embedded  : {count}")
    print(f"Store size: {get_count()}")

    # search tests
    print("\nSearch tests:")
    queries = [
        ("cyclone odisha puri",          "Odisha", "",  ""),
        ("UPI fraud bhubaneswar",         "Odisha", "",  "Digital Fraud"),
        ("flood warning",                 "",       "",  "Accident / Disaster"),
        ("ବନ୍ୟା ଓଡ଼ିଶା",                  "Odisha", "",  ""),
    ]

    for query, state, district, domain in queries:
        results = search(
            query    = query,
            n_results = 3,
            state    = state,
            district = district,
            domain   = domain,
        )
        print(f"\n  Query : '{query}'")
        print(f"  Filter: state={state or 'All'} "
              f"domain={domain or 'All'}")
        if results:
            top = results[0]
            print(f"  Top   : {top['title'][:60]}")
            print(f"  Score : {top['relevance_score']}")
        else:
            print("  No results found")

    print("\nrag_agent OK")