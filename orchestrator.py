"""
orchestrator.py
Master pipeline runner — connects all agents in correct order.
Fetch → Geo → Verify → Classify → Emergency → Translate → Store → RAG
"""

import os
import sys
import time
import uuid
import json
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "config"))
import settings
import db


def _log_step(run_id, step_num, agent, status, model="",
              inp=0, out=0, ms=0, fallback=False,
              fb_from="", fb_to="", err="", details=""):
    """Helper to log one agent step to DB."""
    try:
        db.log_agent_step(
            run_id=run_id, step_number=step_num,
            agent_name=agent, status=status,
            model_used=model, input_count=inp,
            output_count=out, duration_ms=ms,
            fallback_used=fallback, fallback_from=fb_from,
            fallback_to=fb_to, error_msg=err, details=details,
        )
    except Exception as e:
        print(f"[orchestrator] log error: {e}")


def run_pipeline(
    state:    str = "",
    district: str = "",
    domain:   str = "",
) -> dict:
    """
    Run full pipeline in correct agent order.
    Args:
        state    — filter for live search (e.g. "Odisha")
        district — filter for live search (e.g. "Puri")
        domain   — filter for live search (e.g. "Crime")
    Returns summary dict with counts and stats.
    """
    start_time = datetime.utcnow()
    run_id     = str(uuid.uuid4())[:8]   # short unique ID for this run
    print(f"\n{'='*55}")
    print(f"[orchestrator] Pipeline started at "
          f"{start_time.strftime('%Y-%m-%d %H:%M:%S')} UTC "
          f"| run_id={run_id}")
    print(f"[orchestrator] Filters: "
          f"state={state or 'All'} "
          f"district={district or 'All'} "
          f"domain={domain or 'All'}")
    print(f"{'='*55}\n")

    errors = []

    # ── Step 1 — FETCH ────────────────────────────────────────
    print("[orchestrator] Step 1 — Fetching articles...")
    t0 = time.time()
    try:
        from agents.fetcher_agent import fetch_all
        fetch_result = fetch_all(
            state    = state,
            district = district,
            domain   = domain,
        )
        articles = fetch_result["articles"]
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Fetched {len(articles)} articles")
        _log_step(run_id, 1, "fetcher_agent", "ok",
                  model="rss+search",
                  inp=0, out=len(articles), ms=ms,
                  details=json.dumps({
                      "rss": fetch_result.get("rss_count",0),
                      "live": fetch_result.get("live_count",0),
                      "state": state or "All",
                  }))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Fetch error: {e}")
        errors.append(f"fetch: {e}")
        _log_step(run_id, 1, "fetcher_agent", "error",
                  ms=ms, err=str(e))
        articles = []

    if not articles:
        print("[orchestrator] No articles fetched — stopping")
        _log_step(run_id, 0, "orchestrator", "error",
                  err="no articles fetched — pipeline stopped")
        db.log_run(articles_in=0, articles_new=0,
                   status="error", error="no articles fetched")
        return {"total":0,"stored":0,"embedded":0,
                "emergencies":0,"errors":errors,"duration":0}

    # ── Step 2 — GEO ──────────────────────────────────────────
    print(f"\n[orchestrator] Step 2 — Geo enrichment...")
    t0 = time.time()
    try:
        from agents.geo_agent import enrich_articles
        articles = enrich_articles(articles)
        with_state = sum(1 for a in articles if a.get("state"))
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Geo: {with_state}/{len(articles)} articles have state")
        _log_step(run_id, 2, "geo_agent", "ok",
                  model="keyword+wikipedia",
                  inp=len(articles), out=with_state, ms=ms,
                  details=json.dumps({"with_state": with_state,
                                      "total": len(articles)}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Geo error: {e}")
        errors.append(f"geo: {e}")
        _log_step(run_id, 2, "geo_agent", "error", ms=ms, err=str(e))

    # ── Step 3 — VERIFY ───────────────────────────────────────
    print(f"\n[orchestrator] Step 3 — Verification...")
    t0 = time.time()
    try:
        from agents.verifier import verify_all
        verify_result = verify_all(articles=articles, state="", district="")
        articles = verify_result["articles"]
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Verify: "
              f"VERIFIED:{verify_result['verified']} "
              f"CORROBORATED:{verify_result['corroborated']} "
              f"HIGH TRUST:{verify_result['high_trust']} "
              f"UNVERIFIED:{verify_result['unverified']}")
        _log_step(run_id, 3, "verifier", "ok",
                  model="rules+similarity",
                  inp=len(articles), out=len(articles), ms=ms,
                  details=json.dumps({
                      "verified":     verify_result["verified"],
                      "corroborated": verify_result["corroborated"],
                      "high_trust":   verify_result["high_trust"],
                      "unverified":   verify_result["unverified"],
                  }))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Verify error: {e}")
        errors.append(f"verify: {e}")
        _log_step(run_id, 3, "verifier", "error", ms=ms, err=str(e))

    if not articles:
        print("[orchestrator] No articles after geo filter — stopping")
        _log_step(run_id, 0, "orchestrator", "error",
                  err="no articles after geo filter")
        db.log_run(articles_in=len(fetch_result["articles"]),
                   articles_new=0, status="error",
                   error="no articles after geo filter")
        return {"total":0,"stored":0,"embedded":0,
                "emergencies":0,"errors":errors,"duration":0}

    # ── Step 4 — CLASSIFY ─────────────────────────────────────
    print(f"\n[orchestrator] Step 4 — Classification...")
    t0 = time.time()
    try:
        from agents.classifier import classify_batch, classify_by_keywords
        indian = [a for a in articles if a.get("state")]
        others = [a for a in articles if not a.get("state")]
        for a in others:
            result = classify_by_keywords(a.get("title",""), a.get("content",""))
            a["domain"] = result["domain"]
            a["subtopic"] = result.get("subtopic","")
            a["classify_method"] = "keywords"
        indian = classify_batch(indian)
        articles = indian + others
        ms = int((time.time()-t0)*1000)
        groq_c = sum(1 for a in articles if a.get("classify_method")=="groq")
        gem_c  = sum(1 for a in articles if a.get("classify_method")=="gemini")
        kw_c   = sum(1 for a in articles if a.get("classify_method")=="keywords")
        # determine primary model and if fallback happened
        primary = "groq" if groq_c > 0 else "keywords"
        fell_back = gem_c > 0
        print(f"[orchestrator] Classified — Groq:{groq_c} Gemini:{gem_c} Keywords:{kw_c}")
        _log_step(run_id, 4, "classifier", "ok" if not fell_back else "fallback",
                  model=f"groq({groq_c})+gemini({gem_c})+kw({kw_c})",
                  inp=len(articles), out=len(articles), ms=ms,
                  fallback=fell_back,
                  fb_from="groq" if fell_back else "",
                  fb_to="gemini" if fell_back else "",
                  details=json.dumps({"groq": groq_c, "gemini": gem_c,
                                      "keywords": kw_c}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Classify error: {e}")
        errors.append(f"classify: {e}")
        _log_step(run_id, 4, "classifier", "error", ms=ms, err=str(e))

    # ── Step 4b — CRITIC REVIEW ───────────────────────────────
    print(f"\n[orchestrator] Step 4b — Critic Agent review...")
    t0 = time.time()
    try:
        from agents.critic_agent import critique_batch
        articles  = critique_batch(articles)
        ms        = int((time.time()-t0)*1000)
        corrected = sum(1 for a in articles if a.get("critic_corrected"))
        escalated = sum(1 for a in articles if a.get("critic_escalated"))
        approved  = sum(1 for a in articles if a.get("critic_verdict")=="approved")
        _log_step(run_id, 45, "critic_agent", "ok",
                  model="groq+gemini",
                  inp=len(articles), out=len(articles), ms=ms,
                  details=json.dumps({"approved": approved,
                                      "corrected": corrected,
                                      "escalated": escalated}))
        print(f"[orchestrator] Critic — approved:{approved} "
              f"corrected:{corrected} escalated:{escalated}")
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Critic error: {e}")
        _log_step(run_id, 45, "critic_agent", "error", ms=ms, err=str(e))

    # ── Step 5 — EMERGENCY ────────────────────────────────────
    print(f"\n[orchestrator] Step 5 — Emergency detection...")
    t0 = time.time()
    try:
        from agents.emergency import scan_articles, _detect_by_keywords
        indian = [a for a in articles if a.get("state")]
        others = [a for a in articles if not a.get("state")]
        for a in others:
            result = _detect_by_keywords(a.get("title",""), a.get("content",""))
            a["is_emergency"] = result["is_emergency"]
            a["severity"]     = result["severity"] or ""
            a["casualties"]   = result["casualties"]
        indian = scan_articles(indian)
        articles = indian + others
        emergencies = sum(1 for a in articles if a.get("is_emergency"))
        sev_a = sum(1 for a in articles if a.get("severity")=="A")
        sev_b = sum(1 for a in articles if a.get("severity")=="B")
        ms = int((time.time()-t0)*1000)
        groq_e = sum(1 for a in indian if a.get("emerg_reason",""))
        fell_back_e = False
        print(f"[orchestrator] Emergency — Groq:{len(indian)} Keywords:{len(others)}")
        _log_step(run_id, 5, "emergency", "ok",
                  model=f"groq+keywords",
                  inp=len(articles), out=emergencies, ms=ms,
                  details=json.dumps({"emergencies": emergencies,
                                      "severity_a": sev_a, "severity_b": sev_b}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Emergency error: {e}")
        errors.append(f"emergency: {e}")
        emergencies = 0
        _log_step(run_id, 5, "emergency", "error", ms=ms, err=str(e))

    # ── Step 6 — TRANSLATE ────────────────────────────────────
    print(f"\n[orchestrator] Step 6 — Translation...")
    t0 = time.time()
    try:
        from agents.translator import translate_articles
        indian   = [a for a in articles if a.get("state")]
        others   = [a for a in articles if not a.get("state")]
        for a in others:
            a["title_hi"] = a.get("title","")
            a["title_od"] = a.get("title","")
        indian   = translate_articles(indian)
        articles = indian + others
        ms = int((time.time()-t0)*1000)
        translated = sum(1 for a in indian
                         if a.get("title_hi","") != a.get("title",""))
        fell_back_t = any(a.get("translate_method","")=="gemini"
                          for a in indian)
        _log_step(run_id, 6, "translator",
                  "fallback" if fell_back_t else "ok",
                  model="groq+gemini",
                  inp=len(indian), out=translated, ms=ms,
                  fallback=fell_back_t,
                  fb_from="groq" if fell_back_t else "",
                  fb_to="gemini" if fell_back_t else "",
                  details=json.dumps({"translated": translated,
                                      "skipped": len(indian)-translated}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Translate error: {e}")
        errors.append(f"translate: {e}")
        _log_step(run_id, 6, "translator", "error", ms=ms, err=str(e))

    # ── Step 7 — STORY IDs ────────────────────────────────────
    print(f"\n[orchestrator] Step 7 — Story grouping...")
    t0 = time.time()
    try:
        from agents.comparison import assign_story_ids
        before = len(articles)
        articles = assign_story_ids(articles)
        ms = int((time.time()-t0)*1000)
        stories = len(set(a.get("story_id","") for a in articles))
        multi   = sum(1 for a in articles
                      if a.get("source_count",1) > 1)
        _log_step(run_id, 7, "story_grouper", "ok",
                  model="jaccard-similarity",
                  inp=before, out=stories, ms=ms,
                  details=json.dumps({"stories": stories,
                                      "multi_source": multi}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Story grouping error: {e}")
        errors.append(f"comparison: {e}")
        _log_step(run_id, 7, "story_grouper", "error", ms=ms, err=str(e))

    # ── Step 8 — STORE ────────────────────────────────────────
    print(f"\n[orchestrator] Step 8 — Storing in database...")
    t0 = time.time()
    new_count = 0
    try:
        for art in articles:
            is_new = db.insert_article(art)
            if is_new:
                new_count += 1
        ms = int((time.time()-t0)*1000)
        dupes = len(articles) - new_count
        print(f"[orchestrator] Stored {new_count} new articles "
              f"({dupes} duplicates skipped)")
        _log_step(run_id, 8, "db_storage", "ok",
                  model="sqlite",
                  inp=len(articles), out=new_count, ms=ms,
                  details=json.dumps({"new": new_count, "duplicates": dupes}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Store error: {e}")
        errors.append(f"store: {e}")
        _log_step(run_id, 8, "db_storage", "error", ms=ms, err=str(e))

    # ── Step 9 — RAG EMBED ────────────────────────────────────
    print(f"\n[orchestrator] Step 9 — RAG embedding...")
    t0 = time.time()
    embedded = 0
    try:
        from agents.rag_agent import embed_articles
        embedded = embed_articles(articles)
        ms = int((time.time()-t0)*1000)
        _log_step(run_id, 9, "rag_embedder", "ok",
                  model="multilingual-MiniLM",
                  inp=len(articles), out=embedded, ms=ms,
                  details=json.dumps({"embedded": embedded}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] RAG embed error: {e}")
        errors.append(f"rag: {e}")
        _log_step(run_id, 9, "rag_embedder", "error", ms=ms, err=str(e))


    # ── Step 10 — LANGUAGE DETECTION ─────────────────────────
    print(f"\n[orchestrator] Step 10 — Language detection...")
    t0 = time.time()
    try:
        from agents.language_agent import enrich_articles_language
        articles = enrich_articles_language(articles)
        ms = int((time.time()-t0)*1000)
        langs = {}
        for a in articles:
            l = a.get("language_name", "English")
            langs[l] = langs.get(l, 0) + 1
        print(f"[orchestrator] Languages found: {langs}")
        _log_step(run_id, 10, "language_agent", "ok",
                  model="langdetect+unicode",
                  inp=len(articles), out=len(articles), ms=ms,
                  details=json.dumps(langs))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Language error: {e}")
        _log_step(run_id, 10, "language_agent", "error",
                  ms=ms, err=str(e))

    # ── Step 11 — CREDIBILITY SCORING ────────────────────────
    print(f"\n[orchestrator] Step 11 — Credibility scoring...")
    t0 = time.time()
    try:
        from agents.credibility_agent import score_batch
        articles = score_batch(articles)
        ms = int((time.time()-t0)*1000)
        high = sum(1 for a in articles
                   if a.get("credibility_label") == "HIGHLY CREDIBLE")
        low  = sum(1 for a in articles
                   if a.get("credibility_label") == "LOW CREDIBILITY")
        _log_step(run_id, 11, "credibility_agent", "ok",
                  model="rule_based_7features",
                  inp=len(articles), out=len(articles), ms=ms,
                  details=json.dumps({"highly_credible": high,
                                      "low_credibility": low}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Credibility error: {e}")
        _log_step(run_id, 11, "credibility_agent", "error",
                  ms=ms, err=str(e))

    # ── Step 12 — BIAS DETECTION ──────────────────────────────
    print(f"\n[orchestrator] Step 12 — Bias detection...")
    t0 = time.time()
    try:
        from agents.bias_agent import scan_bias
        articles = scan_bias(articles)
        ms = int((time.time()-t0)*1000)
        biased = sum(1 for a in articles if a.get("is_biased"))
        high_b = sum(1 for a in articles
                     if a.get("bias_level") == "HIGH")
        _log_step(run_id, 12, "bias_agent", "ok",
                  model="rule_based",
                  inp=len(articles), out=biased, ms=ms,
                  details=json.dumps({"biased": biased,
                                      "high_bias": high_b}))
    except Exception as e:
        ms = int((time.time()-t0)*1000)
        print(f"[orchestrator] Bias error: {e}")
        _log_step(run_id, 12, "bias_agent", "error",
                  ms=ms, err=str(e))

    # ── DONE ──────────────────────────────────────────────────
    duration = (datetime.utcnow() - start_time).seconds
    stats    = db.get_stats()

    print(f"\n{'='*55}")
    print(f"[orchestrator] Pipeline complete in {duration}s | run_id={run_id}")
    print(f"  Articles fetched : {len(articles)}")
    print(f"  New stored       : {new_count}")
    print(f"  RAG embedded     : {embedded}")
    print(f"  Emergencies      : {emergencies}")
    print(f"  DB total         : {stats['total']}")
    print(f"  Errors           : {len(errors)}")
    if errors:
        for e in errors:
            print(f"    - {e}")
    print(f"{'='*55}\n")

    # log run
    db.log_run(
        articles_in  = len(articles),
        articles_new = new_count,
        status       = "ok" if not errors else "partial",
        error        = "; ".join(errors) if errors else "",
    )

    return {
        "total":       len(articles),
        "stored":      new_count,
        "embedded":    embedded,
        "emergencies": emergencies,
        "errors":      errors,
        "duration":    duration,
        "db_stats":    stats,
        "run_id":      run_id,
    }


def run_quick(state: str = "", district: str = "") -> dict:
    """
    Quick pipeline — fetch + geo + verify + store only.
    No classification, no translation, no RAG.
    Used for rapid news collection without LLM costs.
    """
    print(f"\n[orchestrator] Quick pipeline — "
          f"state={state or 'All'} district={district or 'All'}")

    try:
        from agents.fetcher_agent import fetch_all
        from agents.geo_agent     import enrich_articles
        from agents.verifier      import verify_all

        fetch_result = fetch_all(state=state, district=district)
        articles     = fetch_result["articles"]

        articles = enrich_articles(articles)
        result   = verify_all(articles, state=state, district=district)
        articles = result["articles"]

        new_count = 0
        for art in articles:
            if db.insert_article(art):
                new_count += 1

        print(f"[orchestrator] Quick done — {new_count} new articles")
        return {"total": len(articles), "stored": new_count}

    except Exception as e:
        print(f"[orchestrator] Quick pipeline error: {e}")
        return {"total": 0, "stored": 0, "error": str(e)}


if __name__ == "__main__":
    # init DB first
    db.init_db()

    print("Running full pipeline test...")
    print("This will fetch live news and may take 2-3 minutes.\n")

    result = run_pipeline(
        state    = "Odisha",
        district = "",
        domain   = "",
    )

    print(f"\nPipeline result:")
    print(f"  Total articles : {result['total']}")
    print(f"  New stored     : {result['stored']}")
    print(f"  Embedded       : {result['embedded']}")
    print(f"  Emergencies    : {result['emergencies']}")
    print(f"  Duration       : {result['duration']}s")
    print(f"  Errors         : {result['errors']}")

    # show DB stats
    stats = db.get_stats()
    print(f"\nDatabase stats:")
    print(f"  Total articles : {stats['total']}")
    print(f"  Today          : {stats['today']}")
    print(f"  Emergencies    : {stats['emergency']}")
    print(f"  By domain      : {stats['by_domain']}")

    print("\norchestrator OK")