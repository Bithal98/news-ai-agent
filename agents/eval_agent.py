"""
agents/eval_agent.py
Fetch real claims from Google Fact Check API â†’ run through your fact_checker â†’
compare verdicts â†’ calculate accuracy
"""

import os
import sys
import requests
import json
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agents.fact_checker import check_claim

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

VERDICT_MAP = {
    "false":           "FALSE",
    "fake":            "FALSE",
    "incorrect":       "FALSE",
    "inaccurate":      "FALSE",
    "misinformation":  "FALSE",
    "misleading":      "MISLEADING",
    "partially false": "MISLEADING",
    "partly false":    "MISLEADING",
    "manipulated":     "MISLEADING",
    "missing context": "MISLEADING",
    "true":            "TRUE",
    "correct":         "TRUE",
    "accurate":        "TRUE",
    "verified":        "TRUE",
}

def _map_verdict(raw: str) -> str:
    text = raw.lower().strip()
    for key, val in VERDICT_MAP.items():
        if key in text:
            return val
    return "UNVERIFIED"


def fetch_claims(max_claims: int = 50) -> list:
    claims = []
    seen   = set()

    queries = [
        "India", "Modi", "Odisha",
        "fake news India", "WhatsApp India",
        "Indian government", "BJP", "Congress",
        "flood India", "COVID India",
    ]

    print("[eval] Fetching from Google Fact Check API...")

    for query in queries:
        if len(claims) >= max_claims:
            break
        try:
            resp = requests.get(
                "https://factchecktools.googleapis.com/v1alpha1/claims:search",
                params={
                    "key":          GOOGLE_API_KEY,
                    "query":        query,
                    "languageCode": "en",
                    "pageSize":     10,
                },
                timeout=15,
            )
            data = resp.json()

            if "error" in data:
                print(f"[eval] API error: {data['error']['message']}")
                break

            for item in data.get("claims", []):
                text = item.get("text", "").strip()
                if not text or text in seen or len(text) < 15:
                    continue
                reviews = item.get("claimReview", [])
                if not reviews:
                    continue
                raw_verdict = reviews[0].get("textualRating", "")
                mapped      = _map_verdict(raw_verdict)
                if mapped == "UNVERIFIED":
                    continue
                seen.add(text)
                claims.append({
                    "claim":       text[:300],
                    "pib_verdict": mapped,
                    "raw_verdict": raw_verdict,
                    "source":      reviews[0].get("publisher", {}).get("name", ""),
                    "source_url":  reviews[0].get("url", ""),
                })

            print(f"[eval] '{query}' â†’ {len(claims)} claims so far")
            time.sleep(0.5)

        except Exception as e:
            print(f"[eval] Error '{query}': {e}")
            continue

    print(f"[eval] Total: {len(claims)} claims fetched")
    return claims[:max_claims]


def run_evaluation(claims: list) -> dict:
    results = []
    correct = 0
    partial = 0
    total   = len(claims)

    print(f"\n[eval] Running {total} claims through fact checker...")

    for i, item in enumerate(claims):
        claim        = item["claim"]
        true_verdict = item["pib_verdict"]

        print(f"\n  [{i+1}/{total}] {claim[:70]}...")
        print(f"  Ground truth : {true_verdict}")

        your_result  = check_claim(claim)
        your_verdict = your_result.get("verdict", "UNVERIFIED")

        is_match   = your_verdict == true_verdict
        is_partial = (
            your_verdict in ["FALSE", "MISLEADING"] and
            true_verdict in ["FALSE", "MISLEADING"]
        )

        if is_match:
            correct += 1
        if is_match or is_partial:
            partial += 1

        icon = "âœ“" if is_match else "~" if is_partial else "âœ—"
        print(f"  Your verdict : {your_verdict} {icon}")

        results.append({
            "claim":        claim[:150],
            "true_verdict": true_verdict,
            "your_verdict": your_verdict,
            "raw_verdict":  item.get("raw_verdict", ""),
            "match":        is_match,
            "partial":      is_partial,
            "confidence":   your_result.get("confidence", 0),
            "explanation":  your_result.get("explanation", "")[:150],
            "source":       item.get("source", ""),
        })

        if (i + 1) % 5 == 0:
            time.sleep(2)

    exact_acc   = round(correct / total * 100, 1) if total else 0
    partial_acc = round(partial  / total * 100, 1) if total else 0

    breakdown = {}
    for r in results:
        tv = r["true_verdict"]
        if tv not in breakdown:
            breakdown[tv] = {"total": 0, "correct": 0}
        breakdown[tv]["total"] += 1
        if r["match"]:
            breakdown[tv]["correct"] += 1

    return {
        "total":            total,
        "correct":          correct,
        "exact_accuracy":   exact_acc,
        "partial_accuracy": partial_acc,
        "breakdown":        breakdown,
        "results":          results,
    }


def print_report(result: dict):
    print("\n" + "="*55)
    print("EVALUATION REPORT â€” Google Fact Check API")
    print("="*55)
    print(f"Total claims tested  : {result['total']}")
    print(f"Exact accuracy       : {result['exact_accuracy']}%")
    print(f"Partial accuracy     : {result['partial_accuracy']}%")
    print(f"\nBreakdown by verdict:")
    for verdict, stats in result["breakdown"].items():
        acc = round(stats["correct"]/stats["total"]*100,1) if stats["total"] else 0
        print(f"  {verdict:<15} {stats['correct']}/{stats['total']} = {acc}%")
    print(f"\nSample results:")
    for r in result["results"][:10]:
        icon = "âœ“" if r["match"] else "~" if r["partial"] else "âœ—"
        print(f"  [{icon}] TRUE:{r['true_verdict']:<12} "
              f"YOU:{r['your_verdict']:<12} | {r['claim'][:50]}")


def save_report(result: dict, path: str = "eval_report.json"):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\n[eval] Report saved â†’ {path}")


if __name__ == "__main__":
    if "YOUR_KEY" in GOOGLE_API_KEY:
        print("ERROR: Set GOOGLE_API_KEY first")
        sys.exit(1)

    claims = fetch_claims(max_claims=50)
    if not claims:
        print("No claims fetched â€” check key or internet")
        sys.exit(1)

    result = run_evaluation(claims)
    print_report(result)
    save_report(result)
