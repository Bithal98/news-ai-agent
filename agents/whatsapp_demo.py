"""
agents/whatsapp_demo.py
Real WhatsApp fake news demo — 5 real viral Indian forwards
Run through your fact_checker and show results
"""

import os
import sys
import json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agents.fact_checker import check_claim

# ── 5 REAL VIRAL INDIAN WHATSAPP FAKE FORWARDS ───────────────
WHATSAPP_MESSAGES = [
    {
        "id":      1,
        "message": "URGENT: WhatsApp will become chargeable from tomorrow. "
                   "Forward this to 10 people to keep your account free. "
                   "This has been confirmed by WhatsApp CEO.",
        "category": "WhatsApp Hoax",
        "expected": "FALSE",
    },
    {
        "id":      2,
        "message": "BREAKING: Government of India is giving FREE ₹10,000 "
                   "to all citizens under PM Relief Fund. "
                   "Click this link to apply: bit.ly/pmrelief2024",
        "category": "Government Scheme Fraud",
        "expected": "FALSE",
    },
    {
        "id":      3,
        "message": "Scientists have PROVED that 5G towers spread coronavirus. "
                   "The radiation from 5G activates the virus in human body. "
                   "Share this before it gets deleted by government.",
        "category": "Health Misinformation",
        "expected": "FALSE",
    },
    {
        "id":      4,
        "message": "Onion kept in room absorbs all coronavirus and bacteria. "
                   "Keep cut onion in every room of your house. "
                   "This ancient Indian remedy has been proven by AIIMS doctors.",
        "category": "Health Misinformation",
        "expected": "FALSE",
    },
    {
        "id":      5,
        "message": "ALERT: A video called 'Dance of the Pope' will hack your "
                   "phone in 5 seconds if you open it on WhatsApp. "
                   "Forwarded by Indian Cyber Crime Cell. Please share urgently.",
        "category": "Cyber Fear Hoax",
        "expected": "FALSE",
    },
]


def run_whatsapp_demo():
    print("\n" + "="*60)
    print("WHATSAPP FAKE NEWS DETECTOR — LIVE DEMO")
    print("Real viral Indian WhatsApp forwards tested")
    print("="*60)

    results  = []
    correct  = 0

    for item in WHATSAPP_MESSAGES:
        print(f"\n{'─'*60}")
        print(f"📱 Message #{item['id']} [{item['category']}]")
        print(f"Message: {item['message'][:120]}...")
        print(f"{'─'*60}")

        result = check_claim(item["message"])

        verdict    = result.get("verdict", "UNVERIFIED")
        confidence = result.get("confidence", 0)
        explanation = result.get("explanation", "")[:200]
        method     = result.get("method", "")

        # check if caught correctly
        caught = verdict in ["FALSE", "MISLEADING"]
        if caught:
            correct += 1

        icon = "✅ CAUGHT" if caught else "❌ MISSED"

        print(f"\n{icon}")
        print(f"Verdict     : {verdict}")
        print(f"Confidence  : {confidence:.0%}")
        print(f"Explanation : {explanation}")
        print(f"Method      : {method}")
        print(f"Sources used: {result.get('evidence_count', 0)}")

        results.append({
            "id":          item["id"],
            "category":    item["category"],
            "message":     item["message"][:150],
            "verdict":     verdict,
            "confidence":  confidence,
            "caught":      caught,
            "explanation": explanation,
        })

    # ── SUMMARY ──────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"DEMO RESULTS SUMMARY")
    print(f"{'='*60}")
    print(f"Total fake messages tested : {len(WHATSAPP_MESSAGES)}")
    print(f"Correctly caught as fake   : {correct}/{len(WHATSAPP_MESSAGES)}")
    print(f"Detection rate             : {correct/len(WHATSAPP_MESSAGES)*100:.0f}%")

    print(f"\nBreakdown:")
    for r in results:
        icon = "✅" if r["caught"] else "❌"
        print(f"  {icon} [{r['category']:<28}] "
              f"{r['verdict']:<12} "
              f"{r['confidence']:.0%} confidence")

    # save results
    with open("whatsapp_demo_results.json", "w",
              encoding="utf-8") as f:
        json.dump({
            "total":          len(WHATSAPP_MESSAGES),
            "caught":         correct,
            "detection_rate": f"{correct/len(WHATSAPP_MESSAGES)*100:.0f}%",
            "results":        results,
        }, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Results saved → whatsapp_demo_results.json")
    print(f"\n🔥 YOUR SYSTEM CAUGHT {correct}/5 REAL FAKE WHATSAPP MESSAGES")


if __name__ == "__main__":
    run_whatsapp_demo()