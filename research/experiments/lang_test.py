import os, sys, json, time
sys.path.insert(0, 'D:/news_ai_agent')
from agents.fact_checker import check_claim

# Only your manually created claims — guaranteed Hindi and Odia
test_claims = [
    # Hindi
    {"claim": "WhatsApp kal se band ho jayega 10 logon ko forward karen",
     "true_verdict": "FALSE", "language": "hi"},
    {"claim": "5G tower se corona virus failta hai",
     "true_verdict": "FALSE", "language": "hi"},
    {"claim": "IMD ne Odisha tat ke liye toofan ki chetavni jari ki",
     "true_verdict": "TRUE", "language": "hi"},
    {"claim": "Bharat ne Chandrayaan-3 mission safaltapurvak pura kiya",
     "true_verdict": "TRUE", "language": "hi"},
    {"claim": "Pradhanmantri ne isteefa de diya",
     "true_verdict": "FALSE", "language": "hi"},
    # Odia
    {"claim": "WhatsApp kalitharu banda hoijiba 10 jananka forward karantu",
     "true_verdict": "FALSE", "language": "or"},
    {"claim": "5G tower ru corona virus bapuchhi",
     "true_verdict": "FALSE", "language": "or"},
    {"claim": "IMD Odisha upakulapain chakrabata chetabani jari kala",
     "true_verdict": "TRUE", "language": "or"},
    {"claim": "Odishare banya prabhabit anchalapain uddhar dala motayan",
     "true_verdict": "TRUE", "language": "or"},
    # English (good ones from manual)
    {"claim": "5G towers spread coronavirus and cause cancer",
     "true_verdict": "FALSE", "language": "en"},
    {"claim": "IMD issued cyclone warning for Odisha coast",
     "true_verdict": "TRUE", "language": "en"},
    {"claim": "India conducted successful moon mission Chandrayaan-3",
     "true_verdict": "TRUE", "language": "en"},
    {"claim": "WhatsApp will become paid from next month forward to keep free",
     "true_verdict": "FALSE", "language": "en"},
    {"claim": "COVID vaccine contains microchip to track people",
     "true_verdict": "FALSE", "language": "en"},
    {"claim": "PM Modi has resigned from his post as Prime Minister",
     "true_verdict": "FALSE", "language": "en"},
]

LANG_NAMES = {"en":"English","hi":"Hindi","or":"Odia"}
results = {}

for i, item in enumerate(test_claims):
    claim  = item["claim"]
    true_v = item["true_verdict"]
    lang   = item["language"]
    print(f"[{i+1}/{len(test_claims)}] [{lang}] {claim[:50]}")
    try:
        r    = check_claim(claim)
        pred = r.get("verdict","UNVERIFIED")
    except Exception as e:
        print(f"  Error: {e}")
        pred = "UNVERIFIED"
    if lang not in results:
        results[lang] = {"correct":0,"total":0}
    results[lang]["total"] += 1
    if pred == true_v:
        results[lang]["correct"] += 1
    match = "✓" if pred==true_v else "✗"
    print(f"  {match} true={true_v} pred={pred}")
    time.sleep(0.3)

print("\n" + "="*50)
print("PER-LANGUAGE RESULTS")
print("="*50)
all_results = {}
for lang, d in sorted(results.items()):
    acc = round(d["correct"]/d["total"]*100,1)
    name = LANG_NAMES.get(lang,lang)
    print(f"  {name:<10} {d['total']} claims  {d['correct']} correct  {acc}%")
    all_results[lang] = {"language_name":name,"total":d["total"],
                         "correct":d["correct"],"accuracy":acc}

out = "research/paper/results/language_eval.json"
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out,"w",encoding="utf-8") as f:
    json.dump(all_results, f, indent=2)
print(f"\nSaved → {out}")