"""
research/experiments/language_eval.py
Per-language accuracy breakdown.
Shows system works across English, Hindi, Odia.
Key figure for research paper.
Run: python research/experiments/language_eval.py
"""

import os
import sys
import json

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

DATASET_PATH = os.path.join(
    ROOT, "data", "datasets", "eval_claims.json")

def run_language_eval():
    print("\n" + "="*55)
    print("PER-LANGUAGE EVALUATION")
    print("="*55)

    with open(DATASET_PATH, encoding="utf-8") as f:
        data = json.load(f)
    claims = data.get("claims", data) if isinstance(data, dict) else data
    claims = claims[:100]  # only run 50 claims to save API tokens

    from agents.fact_checker import check_claim

    lang_results = {}

    for i, item in enumerate(claims):
        claim    = item.get("claim", "")
        true_v   = item.get("true_verdict", "UNVERIFIED")
        lang     = item.get("language", "en")

        print(f"[{i+1}/{len(claims)}] [{lang}] {claim[:50]}")

        try:
            result = check_claim(claim)
            pred   = result.get("verdict", "UNVERIFIED")
        except Exception as e:
            print(f"  Error: {e}")
            pred = "UNVERIFIED"

        if lang not in lang_results:
            lang_results[lang] = {"correct": 0, "total": 0, "preds": [], "true": []}

        lang_results[lang]["total"] += 1
        lang_results[lang]["preds"].append(pred)
        lang_results[lang]["true"].append(true_v)
        if pred == true_v:
            lang_results[lang]["correct"] += 1

    # print table
    LANG_NAMES = {
        "en": "English", "hi": "Hindi", "or": "Odia",
        "ta": "Tamil", "te": "Telugu", "bn": "Bengali",
    }

    print("\n" + "="*55)
    print("PER-LANGUAGE RESULTS — FOR RESEARCH PAPER")
    print("="*55)
    print(f"{'Language':<15} {'Claims':>8} {'Correct':>8} {'Accuracy':>10}")
    print("-"*55)

    for lang, data in sorted(lang_results.items()):
        acc  = round(data["correct"] / data["total"] * 100, 1)
        name = LANG_NAMES.get(lang, lang)
        print(f"{name:<15} {data['total']:>8} "
              f"{data['correct']:>8} {acc:>9.1f}%")

    print("="*55)

    # save
    out = {lang: {
        "language_name": LANG_NAMES.get(lang, lang),
        "total":    d["total"],
        "correct":  d["correct"],
        "accuracy": round(d["correct"]/d["total"]*100, 1),
    } for lang, d in lang_results.items()}

    out_path = os.path.join(
        ROOT, "research", "paper", "results", "language_eval.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\nSaved → {out_path}")

if __name__ == "__main__":
    run_language_eval()