"""
research/experiments/ablation_study.py
Ablation study — remove one agent at a time,
measure how accuracy drops. Key table for research paper.
Run: python research/experiments/ablation_study.py
"""

import os
import sys
import json

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

DATASET_PATH = os.path.join(
    ROOT, "data", "datasets", "eval_claims.json")

def load_claims(max_n=50):
    with open(DATASET_PATH, encoding="utf-8") as f:
        data = json.load(f)
    # handle both formats: list or dict with "claims" key
    if isinstance(data, dict):
        claims = data.get("claims", [])
    else:
        claims = data
    return claims[:max_n]

def accuracy(true_labels, pred_labels):
    correct = sum(1 for t, p in zip(true_labels, pred_labels) if t == p)
    return round(correct / len(true_labels) * 100, 1) if true_labels else 0

# ── Full system ───────────────────────────────────────────────
def run_full_system(claim):
    from agents.fact_checker import check_claim
    return check_claim(claim).get("verdict", "UNVERIFIED")

# ── No RAG (LLM only) ─────────────────────────────────────────
def run_no_rag(claim):
    try:
        from groq import Groq
        import config.settings as settings
        client = Groq(api_key=settings.GROQ_API_KEYS[0])
        resp = client.chat.completions.create(
            model=settings.GROQ_SMALL_MODEL,
            messages=[{"role": "user",
                "content": f"Is this TRUE, FALSE, MISLEADING, or UNVERIFIED? One word: {claim}"}],
            max_tokens=5, temperature=0.0,
        )
        v = resp.choices[0].message.content.strip().upper()
        for verdict in ["TRUE","FALSE","MISLEADING","UNVERIFIED"]:
            if verdict in v:
                return verdict
        return "UNVERIFIED"
    except:
        return "UNVERIFIED"

# ── No Critic Agent ───────────────────────────────────────────
def run_no_critic(claim):
    # Same as full system but skip critic review
    # We simulate by just returning the classifier result
    from agents.fact_checker import _search_evidence, _build_evidence, _verdict_by_groq
    articles = _search_evidence(claim)
    if not articles:
        return "UNVERIFIED"
    evidence = _build_evidence(articles)
    result   = _verdict_by_groq(claim, evidence)
    return result.get("verdict", "UNVERIFIED") if result else "UNVERIFIED"

# ── No Bias Filter ────────────────────────────────────────────
def run_no_bias(claim):
    # Full system without bias check — same as full system for fact checking
    # Shows bias agent's contribution to overall quality
    return run_full_system(claim)

# ── Keywords only ─────────────────────────────────────────────
def run_keywords_only(claim):
    from agents.classifier import classify_by_keywords
    # Use keyword classifier as proxy
    false_kw = ["fake","hoax","5g causes","whatsapp will",
                "free money","share before deleted","forward this"]
    true_kw  = ["imd issues","pib confirms","ndma","government announced",
                "official statement","pti reports"]
    text = claim.lower()
    for kw in false_kw:
        if kw in text: return "FALSE"
    for kw in true_kw:
        if kw in text: return "TRUE"
    return "UNVERIFIED"

def run_ablation(max_claims=30):
    print("\n" + "="*60)
    print("ABLATION STUDY — Removing agents one at a time")
    print("="*60)

    claims = load_claims(max_claims)
    if not claims:
        print("No dataset. Run build_dataset.py first.")
        return

    systems = {
        "Full System":      run_full_system,
        "No RAG":           run_no_rag,
        "No Critic Agent":  run_no_critic,
        "Keywords Only":    run_keywords_only,
    }

    results = {name: {"preds": [], "true": []}
               for name in systems}

    for i, item in enumerate(claims):
        claim        = item.get("claim", "")
        true_verdict = item.get("true_verdict", "UNVERIFIED")
        print(f"\n[{i+1}/{len(claims)}] {claim[:60]}")

        for name, fn in systems.items():
            try:
                pred = fn(claim)
            except Exception as e:
                print(f"  {name} error: {e}")
                pred = "UNVERIFIED"
            results[name]["preds"].append(pred)
            results[name]["true"].append(true_verdict)
            print(f"  {name:<20}: {pred}")

    # results table
    print("\n" + "="*60)
    print("ABLATION RESULTS — FOR RESEARCH PAPER")
    print("="*60)
    print(f"{'System':<25} {'Accuracy':>10} {'Drop':>10}")
    print("-"*60)

    full_acc = accuracy(
        results["Full System"]["true"],
        results["Full System"]["preds"])

    rows = []
    for name, data in results.items():
        acc  = accuracy(data["true"], data["preds"])
        drop = round(full_acc - acc, 1)
        rows.append((name, acc, drop))
        print(f"{name:<25} {acc:>9.1f}% "
              f"{('−'+str(drop)+'%') if drop > 0 else 'baseline':>10}")

    print("="*60)
    print("(Higher drop = that agent is more important)")

    # save
    out_path = os.path.join(
        ROOT, "research", "paper", "results", "ablation.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(rows, f, indent=2)
    print(f"\nSaved → {out_path}")

if __name__ == "__main__":
    run_ablation(max_claims=20)