"""
agents/fact_checker.py  ── UPGRADED v2
Checks any news claim against verified sources.

NEW in v2:
  - Claim-level breakdown: splits claim into atomic sub-claims
  - Confidence intervals: TRUE (92%, 3 sources agree)
  - Structured evidence trail: source tier, conflict count,
    corroboration signal, missing-data penalty
  - "INSUFFICIENT EVIDENCE" state instead of forced UNVERIFIED

Chain: RAG search → Live search → Groq verdict → Gemini fallback
"""

import os
import sys
import json
import time
import re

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
# EVIDENCE SEARCH  (unchanged from v1)
# ════════════════════════════════════════════════════════════

def _search_evidence(claim: str) -> list:
    articles = []
    try:
        from agents.rag_agent import search
        rag_results = search(query=claim, n_results=5)
        articles.extend(rag_results)
    except Exception as e:
        print(f"[fact_checker] RAG search error: {e}")

    try:
        from agents.fetcher_agent import live_search
        queries = [
            f"fact check {claim[:100]}",
            f"{claim[:80]} true or false",
        ]
        live = live_search(queries[:2], max_per_query=5)
        seen = {a.get("url", "") for a in articles}
        for a in live:
            if a.get("url", "") not in seen:
                articles.append(a)
                seen.add(a.get("url", ""))
    except Exception as e:
        print(f"[fact_checker] Live search error: {e}")

    return articles


def _build_evidence(articles: list) -> str:
    if not articles:
        return "No evidence found."
    lines = []
    for i, art in enumerate(articles[:8], 1):
        title   = art.get("title", "")
        source  = art.get("source", "Unknown")
        date    = art.get("pub_date", "")[:10]
        tier    = int(art.get("trust_tier", 2))
        trust   = ("VERIFIED" if tier == 1
                   else "HIGH TRUST" if tier == 2
                   else "UNVERIFIED")
        content = str(art.get("content", "") or
                      art.get("documents", ""))[:200]
        lines.append(
            f"[{i}] {title}\n"
            f"    Source: {source} | Date: {date} "
            f"| Trust: {trust} | Tier: {tier}\n"
            f"    {content}"
        )
    return "\n\n".join(lines)


# ════════════════════════════════════════════════════════════
# NEW — SPLIT CLAIM INTO ATOMIC SUB-CLAIMS
# ════════════════════════════════════════════════════════════

def _split_claims(claim: str) -> list:
    """
    Split a complex claim into atomic verifiable sub-claims.
    Falls back to returning the original claim as one item.
    """
    if not GROQ_OK:
        return [claim]

    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return [claim]

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """Split this news claim into atomic sub-claims.
Each sub-claim must be a single verifiable statement (one fact, one number, one event).
If the claim is already a single fact, return it as is.
Return maximum 4 sub-claims.

Claim: {claim}

Reply ONLY with valid JSON:
{{"sub_claims": ["sub-claim 1", "sub-claim 2"]}}""".format(
        claim=claim[:400])

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_SMALL_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 200,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content.strip())
        subs = data.get("sub_claims", [claim])
        return [s for s in subs if s.strip()][:4] or [claim]
    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_groq(key)
        return [claim]


def _verify_sub_claim(sub_claim: str, evidence: str) -> dict:
    """Verify a single atomic sub-claim against evidence."""
    if not GROQ_OK:
        return {"sub_claim": sub_claim, "verdict": "UNVERIFIED",
                "confidence": 0.3, "reason": "LLM unavailable"}

    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return {"sub_claim": sub_claim, "verdict": "UNVERIFIED",
                "confidence": 0.3, "reason": "No API key"}

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """Verify this single fact against the evidence.

FACT: {claim}

EVIDENCE:
{evidence}

Reply ONLY with valid JSON:
{{"verdict": "SUPPORTED or CONTRADICTED or UNVERIFIED",
  "confidence": 0.0,
  "reason": "one sentence citing specific source"}}""".format(
        claim=sub_claim[:200], evidence=evidence[:800])

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_SMALL_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 120,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content.strip())
        return {
            "sub_claim":  sub_claim,
            "verdict":    data.get("verdict", "UNVERIFIED"),
            "confidence": float(data.get("confidence", 0.5)),
            "reason":     data.get("reason", ""),
        }
    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_groq(key)
        return {"sub_claim": sub_claim, "verdict": "UNVERIFIED",
                "confidence": 0.3, "reason": str(e)[:80]}


# ════════════════════════════════════════════════════════════
# NEW — BUILD STRUCTURED EVIDENCE TRAIL
# ════════════════════════════════════════════════════════════

def _confidence_label(confidence: float) -> str:
    if confidence >= 0.90: return "Very High"
    if confidence >= 0.75: return "High"
    if confidence >= 0.55: return "Moderate"
    if confidence >= 0.35: return "Low"
    return "Very Low"


def _build_evidence_trail(articles: list, verdict: str,
                           confidence: float) -> dict:
    """
    Build structured why-this-verdict data for the dashboard.
    Shows source tier breakdown, conflict detection,
    corroboration signal, trust signals, and plain-English reason.
    """
    if not articles:
        return {
            "source_count":         0,
            "unique_source_count":  0,
            "tier1_sources":        [],
            "tier2_sources":        [],
            "tier3_sources":        [],
            "unique_sources":       [],
            "corroboration":        "No sources found",
            "conflict_count":       0,
            "conflicts_detected":   [],
            "recency_signal":       "No date data",
            "missing_data_penalty": True,
            "trust_signals":        ["⚠️ No sources found in database"],
            "confidence_label":     _confidence_label(confidence),
            "verdict_reason":       "No evidence found in database",
        }

    tier1 = [a for a in articles if int(a.get("trust_tier", 2)) == 1]
    tier2 = [a for a in articles if int(a.get("trust_tier", 2)) == 2]
    tier3 = [a for a in articles if int(a.get("trust_tier", 2)) >= 3]
    unique_sources = list(set(a.get("source", "") for a in articles))

    # corroboration signal
    if len(unique_sources) >= 3:
        corroboration = f"Strong — {len(unique_sources)} independent sources"
    elif len(unique_sources) == 2:
        corroboration = "Moderate — 2 sources found"
    elif tier1:
        corroboration = "Official source confirmed"
    else:
        corroboration = "Weak — single source only"

    # conflict detection — number disagreements between sources
    conflicts = []
    num_pat = re.compile(r'\b(\d+)\b')
    src_nums = {}
    for art in articles[:6]:
        src  = art.get("source", "Unknown")
        text = f"{art.get('title','')} {art.get('content','')}".lower()
        nums = [int(n) for n in num_pat.findall(text)
                if 1 < int(n) < 10000]
        if nums:
            src_nums[src] = max(nums)

    pairs = list(src_nums.items())
    for i in range(len(pairs)):
        for j in range(i + 1, len(pairs)):
            s1, n1 = pairs[i]
            s2, n2 = pairs[j]
            if n1 != n2:
                diff = abs(n1 - n2) / max(n1, n2)
                if diff > 0.20:
                    conflicts.append(
                        f"{s1} says {n1} vs {s2} says {n2} "
                        f"({diff:.0%} difference)")

    # recency
    dates = [a.get("pub_date","")[:10] for a in articles
             if a.get("pub_date")]
    recency = f"Most recent: {max(dates)}" if dates else "No date info"

    # trust signals (human-readable bullets)
    signals = []
    if tier1:
        names = ", ".join(a.get("source","") for a in tier1[:2])
        signals.append(f"✅ Official source confirmed ({names})")
    if len(unique_sources) >= 2:
        signals.append(f"✅ {len(unique_sources)} independent sources checked")
    if tier2 and not tier1:
        names = ", ".join(a.get("source","") for a in tier2[:2])
        signals.append(f"✅ Established media found ({names})")
    if conflicts:
        signals.append(
            f"⚠️ {len(conflicts)} number conflict(s) between sources")
    if not tier1 and not tier2:
        signals.append("⚠️ No Tier 1 or Tier 2 source — lower reliability")
    if len(articles) < 2:
        signals.append("⚠️ Only one source — needs more confirmation")

    # plain-English verdict reason
    if verdict == "TRUE" and tier1:
        reason = (f"Marked TRUE — official source "
                  f"({tier1[0].get('source','')}) confirms the claim")
    elif verdict == "TRUE":
        reason = (f"Marked TRUE — {len(unique_sources)} sources "
                  f"corroborate without contradiction")
    elif verdict == "FALSE" and conflicts:
        reason = f"Marked FALSE — sources contradict: {conflicts[0]}"
    elif verdict == "FALSE":
        reason = ("Marked FALSE — verified sources "
                  "directly refute the claim")
    elif verdict == "MISLEADING":
        reason = ("Marked MISLEADING — claim has some truth "
                  "but missing important context")
    elif verdict == "INSUFFICIENT EVIDENCE":
        reason = ("Cannot verify — fewer than 2 sources found "
                  "and no official source confirms or denies")
    else:
        reason = ("Marked UNVERIFIED — evidence is "
                  "insufficient or inconclusive")

    return {
        "source_count":         len(articles),
        "unique_source_count":  len(unique_sources),
        "tier1_sources":        [a.get("source","") for a in tier1],
        "tier2_sources":        [a.get("source","") for a in tier2],
        "tier3_sources":        [a.get("source","") for a in tier3],
        "unique_sources":       unique_sources[:8],
        "corroboration":        corroboration,
        "conflict_count":       len(conflicts),
        "conflicts_detected":   conflicts,
        "recency_signal":       recency,
        "missing_data_penalty": len(articles) < 2,
        "trust_signals":        signals,
        "confidence_label":     _confidence_label(confidence),
        "verdict_reason":       reason,
    }


# ════════════════════════════════════════════════════════════
# LLM VERDICT FUNCTIONS
# ════════════════════════════════════════════════════════════

def _verdict_by_groq(claim: str, evidence: str) -> dict:
    if not GROQ_OK:
        return None
    keys = [k for k in settings.GROQ_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """You are a professional fact-checker for Indian news.
Analyze this claim against the evidence and give a verdict.

CLAIM: {claim}

EVIDENCE FROM TRUSTED SOURCES:
{evidence}

Verdict options:
- TRUE: Evidence strongly supports the claim
- FALSE: Evidence contradicts the claim
- MISLEADING: Claim has some truth but missing context or exaggerated
- UNVERIFIED: Some evidence exists but not enough to confirm or deny
- INSUFFICIENT EVIDENCE: Fewer than 2 sources, cannot verify

Reply ONLY with valid JSON:
{{
  "verdict": "one of the 5 options",
  "confidence": 0.0,
  "explanation": "2-3 sentences with source names and dates",
  "supporting_sources": [],
  "contradicting_sources": [],
  "key_finding": "one sentence — the single most important finding"
}}""".format(claim=claim[:500], evidence=evidence)

    try:
        resp = client.chat.completions.create(
            model           = settings.GROQ_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 350,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content.strip())
        return {
            "verdict":               data.get("verdict", "UNVERIFIED"),
            "confidence":            float(data.get("confidence", 0.5)),
            "explanation":           data.get("explanation", ""),
            "supporting_sources":    data.get("supporting_sources", []),
            "contradicting_sources": data.get("contradicting_sources", []),
            "key_finding":           data.get("key_finding", ""),
            "method":                "groq",
        }
    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_groq(key)
        print(f"[fact_checker] Groq error: {e}")
        return None


def _verdict_by_gemini(claim: str, evidence: str) -> dict:
    if not GEMINI_OK:
        return None
    keys = [k for k in settings.GEMINI_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return None

    key = _next_gemini_key()
    try:
        genai.configure(api_key=key)
        model  = genai.GenerativeModel(settings.GEMINI_MODEL)
        prompt = """Fact-check this Indian news claim.

CLAIM: {claim}

EVIDENCE:
{evidence}

Reply ONLY with JSON:
{{
  "verdict": "TRUE or FALSE or MISLEADING or UNVERIFIED or INSUFFICIENT EVIDENCE",
  "confidence": 0.0,
  "explanation": "2-3 sentences with source names",
  "supporting_sources": [],
  "contradicting_sources": [],
  "key_finding": "one sentence summary"
}}""".format(claim=claim[:500], evidence=evidence)

        resp = model.generate_content(prompt)
        raw  = resp.text.strip().replace("```json","").replace("```","").strip()
        data = json.loads(raw)
        return {
            "verdict":               data.get("verdict", "UNVERIFIED"),
            "confidence":            float(data.get("confidence", 0.5)),
            "explanation":           data.get("explanation", ""),
            "supporting_sources":    data.get("supporting_sources", []),
            "contradicting_sources": data.get("contradicting_sources", []),
            "key_finding":           data.get("key_finding", ""),
            "method":                "gemini",
        }
    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_gemini(key)
        print(f"[fact_checker] Gemini error: {e}")
        return None


# ════════════════════════════════════════════════════════════
# MAIN CHECK FUNCTION
# ════════════════════════════════════════════════════════════

def check_claim(claim: str) -> dict:
    """
    Full fact-check pipeline v2.

    Returns:
      verdict               — TRUE/FALSE/MISLEADING/UNVERIFIED/INSUFFICIENT EVIDENCE
      confidence            — 0.0 to 1.0
      confidence_label      — Very High / High / Moderate / Low / Very Low
      confidence_interval   — e.g. "TRUE (92%, 3 sources agree)"
      explanation           — LLM explanation
      key_finding           — single most important finding
      supporting_sources    — list of source names
      contradicting_sources — list of source names
      evidence_count        — number of articles found
      articles              — top 5 evidence articles
      method                — groq / gemini / fallback
      sub_claims            — atomic sub-claim verifications  [NEW]
      evidence_trail        — why-this-verdict structured data [NEW]
    """
    print(f"\n[fact_checker] Checking: '{claim[:80]}'")

    articles = _search_evidence(claim)
    print(f"[fact_checker] Found {len(articles)} evidence articles")

    if not articles:
        trail = _build_evidence_trail([], "INSUFFICIENT EVIDENCE", 0.0)
        return {
            "verdict":               "INSUFFICIENT EVIDENCE",
            "confidence":            0.0,
            "confidence_label":      "Very Low",
            "confidence_interval":   "INSUFFICIENT EVIDENCE (0%, no sources found)",
            "explanation":           "No evidence found. Run the pipeline first.",
            "key_finding":           "No sources found to verify this claim.",
            "supporting_sources":    [],
            "contradicting_sources": [],
            "evidence_count":        0,
            "articles":              [],
            "method":                "no_evidence",
            "sub_claims":            [],
            "evidence_trail":        trail,
        }

    evidence = _build_evidence(articles)

    # get full verdict
    result = _verdict_by_groq(claim, evidence)
    if not result:
        result = _verdict_by_gemini(claim, evidence)
    if not result:
        result = {
            "verdict":               "UNVERIFIED",
            "confidence":            0.3,
            "explanation":           "Could not verify automatically.",
            "key_finding":           "Automated verification unavailable.",
            "supporting_sources":    [],
            "contradicting_sources": [],
            "method":                "fallback",
        }

    verdict    = result["verdict"]
    confidence = result["confidence"]

    # split into sub-claims and verify each
    print(f"[fact_checker] Splitting into sub-claims...")
    sub_texts  = _split_claims(claim)
    sub_claims = []

    if len(sub_texts) > 1:
        for sc in sub_texts:
            sc_result = _verify_sub_claim(sc, evidence)
            sub_claims.append(sc_result)
            time.sleep(0.3)
    else:
        sub_claims = [{
            "sub_claim":  claim,
            "verdict":    ("SUPPORTED"    if verdict == "TRUE"
                           else "CONTRADICTED" if verdict == "FALSE"
                           else "UNVERIFIED"),
            "confidence": confidence,
            "reason":     result.get("explanation","")[:150],
        }]

    # build evidence trail
    trail = _build_evidence_trail(articles, verdict, confidence)

    # confidence interval string
    src_count = trail["unique_source_count"]
    conf_pct  = f"{confidence:.0%}"
    src_note  = (f"{src_count} sources checked" if src_count >= 2
                 else "1 source found" if src_count == 1
                 else "no sources")
    confidence_interval = f"{verdict} ({conf_pct}, {src_note})"

    result["evidence_count"]      = len(articles)
    result["articles"]            = articles[:5]
    result["confidence_label"]    = trail["confidence_label"]
    result["confidence_interval"] = confidence_interval
    result["key_finding"]         = result.get("key_finding", "")
    result["sub_claims"]          = sub_claims
    result["evidence_trail"]      = trail

    print(f"[fact_checker] Verdict: {verdict} ({confidence:.0%}) "
          f"via {result['method']} | {len(sub_claims)} sub-claims")

    return result


if __name__ == "__main__":
    for claim in [
        "Cyclone warning issued for Odisha coast",
        "5G causes coronavirus",
    ]:
        print(f"\nClaim: {claim}")
        r = check_claim(claim)
        print(f"Interval : {r['confidence_interval']}")
        print(f"Trail    : {r['evidence_trail']['verdict_reason']}")
        for sc in r["sub_claims"]:
            print(f"  [{sc['verdict']}] {sc['sub_claim'][:60]}")
    print("\nfact_checker v2 OK")
