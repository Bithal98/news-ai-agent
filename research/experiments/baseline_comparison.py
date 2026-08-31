"""
research/experiments/baseline_comparison.py
NEW FILE — Compare your system against 3 baselines.
This generates the key table for your research paper.
Run: python research/experiments/baseline_comparison.py
"""

import os
import sys
import json
from sklearn.metrics import precision_score, recall_score, f1_score

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

DATASET_PATH = os.path.join(ROOT, "data", "datasets", "eval_claims.json")

def load_dataset():
    if not os.path.exists(DATASET_PATH):
        print(f"Dataset not found: {DATASET_PATH}")
        return []
    with open(DATASET_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data.get("claims", [])
    return data

# ── Baseline 1: Keyword Only (no LLM, no RAG) ────────────────
def baseline_keywords(claim: str) -> str:
    false_kw = [
        "fake", "hoax", "rumor", "forward this",
        "5g causes", "whatsapp will charge",
        "free money", "share before deleted",
        "government hiding",
    ]
    true_kw = [
        "pib confirms", "imd issues", "official statement",
        "ndma announces", "government announced",
        "pti reports", "ani confirms",
    ]
    text = claim.lower()
    for kw in false_kw:
        if kw in text:
            return "FALSE"
    for kw in true_kw:
        if kw in text:
            return "TRUE"
    return "UNVERIFIED"

# ── Baseline 2: LLM Only (no RAG) ────────────────────────────
def baseline_llm_only(claim: str) -> str:
    try:
        from groq import Groq
        import sys, os
        sys.path.insert(0, os.path.join(ROOT, "config"))
        import settings
        client = Groq(api_key=settings.GROQ_API_KEYS[0])
        resp   = client.chat.completions.create(
            model    = settings.GROQ_SMALL_MODEL,
            messages = [{"role": "user",
                "content": (
                    f"Is this Indian news claim TRUE, FALSE, "
                    f"MISLEADING, or UNVERIFIED? "
                    f"Reply with exactly one word only.\n\n"
                    f"Claim: {claim}"
                )}],
            max_tokens  = 5,
            temperature = 0.0,
        )
        verdict = resp.choices[0].message.content.strip().upper()
        for v in ["TRUE", "FALSE", "MISLEADING", "UNVERIFIED"]:
            if v in verdict:
                return v
        return "UNVERIFIED"
    except Exception as e:
        print(f"LLM baseline error: {e}")
        return "UNVERIFIED"

# ── Your Full System ──────────────────────────────────────────
def your_system(claim: str) -> str:
    try:
        from agents.fact_checker import check_claim
        result = check_claim(claim)
        return result.get("verdict", "UNVERIFIED")
    except Exception as e:
        print(f"Your system error: {e}")
        return "UNVERIFIED"

# ── Metrics ───────────────────────────────────────────────────
def calculate_metrics(true_labels, pred_labels, system_name):
    """Calculate P/R/F1 for each system."""
    label_map = {
        "TRUE": 0, "FALSE": 1,
        "MISLEADING": 2, "UNVERIFIED": 3,
    }
    y_true = [label_map.get(l, 3) for l in true_labels]
    y_pred = [label_map.get(l, 3) for l in pred_labels]

    acc = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    acc = acc / len(y_true) * 100 if y_true else 0

    p = precision_score(y_true, y_pred, average="weighted",
                        zero_division=0) * 100
    r = recall_score(y_true, y_pred, average="weighted",
                     zero_division=0) * 100
    f = f1_score(y_true, y_pred, average="weighted",
                 zero_division=0) * 100

    return {
        "system":    system_name,
        "accuracy":  round(acc, 1),
        "precision": round(p, 1),
        "recall":    round(r, 1),
        "f1":        round(f, 1),
        "total":     len(y_true),
    }

# ── Main ──────────────────────────────────────────────────────
def run_comparison(max_claims: int = 50):
    claims = load_dataset()
    if not claims:
        print("No dataset found. Creating sample dataset...")
        claims = [
            {"claim": "5G towers spread coronavirus", "true_verdict": "FALSE"},
            {"claim": "WhatsApp will charge from tomorrow", "true_verdict": "FALSE"},
            {"claim": "IMD issues red alert for Odisha coast", "true_verdict": "TRUE"},
            {"claim": "Government giving free 10000 to all citizens", "true_verdict": "FALSE"},
            {"claim": "Cyclone warning issued by NDMA", "true_verdict": "TRUE"},
        ]

    claims = claims[:max_claims]
    print(f"\nRunning comparison on {len(claims)} claims...\n")

    results = {
        "keywords":   {"preds": [], "true": []},
        "llm_only":   {"preds": [], "true": []},
        "your_system":{"preds": [], "true": []},
    }

    for i, item in enumerate(claims):
        claim        = item.get("claim", "")
        true_verdict = item.get("true_verdict", "UNVERIFIED")

        print(f"[{i+1}/{len(claims)}] {claim[:60]}...")

        kw  = baseline_keywords(claim)
        llm = baseline_llm_only(claim)
        sys = your_system(claim)

        results["keywords"]["preds"].append(kw)
        results["keywords"]["true"].append(true_verdict)
        results["llm_only"]["preds"].append(llm)
        results["llm_only"]["true"].append(true_verdict)
        results["your_system"]["preds"].append(sys)
        results["your_system"]["true"].append(true_verdict)

        print(f"  Keywords:{kw:<12} LLM:{llm:<12} Yours:{sys}")

    # calculate metrics
    metrics = []
    for name, data in results.items():
        m = calculate_metrics(data["true"], data["preds"], name)
        metrics.append(m)

    # print table (for paper)
    print("\n" + "="*65)
    print("BASELINE COMPARISON — FOR RESEARCH PAPER")
    print("="*65)
    print(f"{'System':<20} {'Accuracy':>10} {'Precision':>10} "
          f"{'Recall':>10} {'F1':>10}")
    print("-"*65)
    for m in metrics:
        print(f"{m['system']:<20} {m['accuracy']:>9.1f}% "
              f"{m['precision']:>9.1f}% "
              f"{m['recall']:>9.1f}% "
              f"{m['f1']:>9.1f}%")
    print("="*65)

    # save results
    out_path = os.path.join(ROOT, "research", "paper",
                            "results", "baseline_comparison.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(metrics, f, indent=2)
    print(f"\nResults saved → {out_path}")
    return metrics

if __name__ == "__main__":
    run_comparison(max_claims=30)