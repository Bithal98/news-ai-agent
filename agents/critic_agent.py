"""
agents/critic_agent.py  — NEW (Upgrade 4)
Critic Agent: reviews classifier output after Step 4.
If confidence < 70% or Groq says escalate → gets Gemini second opinion.
Adds critic_verdict, critic_note, critic_corrected to each article.
"""

import os, sys, json, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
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

_groq_index    = 0
_gemini_index  = 0
_groq_cooldown = {}
_gemini_cooldown = {}

def _next_groq_key():
    global _groq_index
    keys = settings.GROQ_API_KEYS
    for _ in range(len(keys)):
        key = keys[_groq_index % len(keys)]
        _groq_index += 1
        if time.time() > _groq_cooldown.get(key, 0):
            return key
    return keys[0]

def _next_gemini_key():
    global _gemini_index
    keys = settings.GEMINI_API_KEYS
    for _ in range(len(keys)):
        key = keys[_gemini_index % len(keys)]
        _gemini_index += 1
        if time.time() > _gemini_cooldown.get(key, 0):
            return key
    return keys[0]

def _cooldown_groq(key): _groq_cooldown[key] = time.time() + 60
def _cooldown_gemini(key): _gemini_cooldown[key] = time.time() + 60

DOMAINS = list(settings.DOMAINS.keys())


def _critic_by_groq(title: str, content: str,
                    current_domain: str, current_trust: str) -> dict:
    """Groq challenges the classifier output."""
    if not GROQ_OK: return None
    keys = [k for k in settings.GROQ_API_KEYS if not k.startswith("your_")]
    if not keys: return None

    key    = _next_groq_key()
    client = Groq(api_key=key)

    prompt = """You are a Critic Agent reviewing another AI's classification.

Article:
Title: {title}
Content: {content}

Current classification:
- Domain: {domain}
- Trust label: {trust}

Your job: challenge this classification.
1. Is the domain correct or does it belong to a different domain?
2. Is the trust label appropriate?
3. Confidence score for the CURRENT classification (0-1).

Available domains: {domains}

Reply ONLY with valid JSON:
{{
  "domain_correct": true or false,
  "suggested_domain": "same or different domain",
  "trust_correct": true or false,
  "confidence": 0.0 to 1.0,
  "critique": "one sentence explaining your review",
  "escalate": true or false
}}""".format(title=title[:200], content=content[:300],
             domain=current_domain, trust=current_trust,
             domains=", ".join(DOMAINS))

    try:
        resp = client.chat.completions.create(
            model=settings.GROQ_SMALL_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=150, temperature=0.1,
            response_format={"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content.strip())
        return {
            "domain_correct":   bool(data.get("domain_correct", True)),
            "suggested_domain": data.get("suggested_domain", current_domain),
            "trust_correct":    bool(data.get("trust_correct", True)),
            "confidence":       float(data.get("confidence", 0.8)),
            "critique":         data.get("critique", ""),
            "escalate":         bool(data.get("escalate", False)),
            "method":           "groq",
        }
    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err: _cooldown_groq(key)
        return None


def _critic_by_gemini(title: str, content: str,
                      current_domain: str, current_trust: str) -> dict:
    """Gemini second opinion — used when Groq confidence < 70% or escalate=True."""
    if not GEMINI_OK: return None
    keys = [k for k in settings.GEMINI_API_KEYS if not k.startswith("your_")]
    if not keys: return None

    key = _next_gemini_key()
    try:
        genai.configure(api_key=key)
        model  = genai.GenerativeModel(settings.GEMINI_MODEL)
        prompt = """Review this article classification.

Title: {title}
Content: {content}
Current domain: {domain}
Current trust: {trust}
Available domains: {domains}

Reply ONLY with JSON:
{{
  "domain_correct": true or false,
  "suggested_domain": "domain name",
  "trust_correct": true or false,
  "confidence": 0.0 to 1.0,
  "critique": "one sentence"
}}""".format(title=title[:200], content=content[:300],
             domain=current_domain, trust=current_trust,
             domains=", ".join(DOMAINS))

        resp = model.generate_content(prompt)
        raw  = resp.text.strip().replace("```json","").replace("```","").strip()
        data = json.loads(raw)
        return {
            "domain_correct":   bool(data.get("domain_correct", True)),
            "suggested_domain": data.get("suggested_domain", current_domain),
            "trust_correct":    bool(data.get("trust_correct", True)),
            "confidence":       float(data.get("confidence", 0.8)),
            "critique":         data.get("critique", ""),
            "escalate":         False,
            "method":           "gemini",
        }
    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err: _cooldown_gemini(key)
        return None


def critique_article(article: dict) -> dict:
    """
    Critique one article's classification.
    If Groq says escalate=True or confidence < 0.70 → Gemini second opinion.
    Updates article with: critic_verdict, critic_note, critic_corrected,
    critic_escalated, critic_confidence, critic_method.
    """
    title   = article.get("title", "")
    content = article.get("content", "")
    domain  = article.get("domain", "General")
    trust   = article.get("trust_label", "UNVERIFIED")

    result    = _critic_by_groq(title, content, domain, trust)
    escalated = False

    if result and (result.get("escalate") or result.get("confidence", 1.0) < 0.70):
        gemini_result = _critic_by_gemini(title, content, domain, trust)
        if gemini_result:
            result    = gemini_result
            escalated = True

    if not result:
        article["critic_verdict"]    = "unchecked"
        article["critic_note"]       = "Critic agent unavailable"
        article["critic_corrected"]  = False
        article["critic_escalated"]  = False
        return article

    # update domain if critic disagrees
    if not result["domain_correct"]:
        suggested = result["suggested_domain"]
        if suggested in DOMAINS and suggested != domain:
            article["domain"]           = suggested
            article["critic_corrected"] = True
        else:
            article["critic_corrected"] = False
    else:
        article["critic_corrected"] = False

    article["critic_verdict"]    = "approved" if result["domain_correct"] else "corrected"
    article["critic_confidence"] = result["confidence"]
    article["critic_note"]       = result["critique"]
    article["critic_escalated"]  = escalated
    article["critic_method"]     = result["method"]
    return article


def critique_batch(articles: list) -> list:
    """
    Run Critic Agent on all LLM-classified articles.
    Skips keyword-only classified articles (low stakes).
    Pauses every 15 articles to respect rate limits.
    """
    to_critique = [a for a in articles if a.get("classify_method") in ("groq","gemini")]
    skip        = [a for a in articles if a.get("classify_method") not in ("groq","gemini")]

    approved = corrected = escalated = 0
    print(f"[critic] Critiquing {len(to_critique)} articles "
          f"(skipping {len(skip)} keyword-classified)...")

    for i, art in enumerate(to_critique):
        art = critique_article(art)
        v   = art.get("critic_verdict","unchecked")
        if v == "approved":  approved  += 1
        if v == "corrected": corrected += 1
        if art.get("critic_escalated"): escalated += 1
        if (i + 1) % 15 == 0:
            time.sleep(1)

    for art in skip:
        art["critic_verdict"]   = "skipped"
        art["critic_note"]      = "Keyword-classified — no critique needed"
        art["critic_corrected"] = False
        art["critic_escalated"] = False

    print(f"[critic] Done — approved:{approved} corrected:{corrected} escalated:{escalated}")
    return to_critique + skip


if __name__ == "__main__":
    test = [
        {"title": "Cyclone hits Odisha coast red alert",
         "content": "IMD issues red alert for Puri",
         "domain": "Politics",  # wrong domain — critic should catch this
         "trust_label": "VERIFIED",
         "classify_method": "groq"},
        {"title": "New education policy announced",
         "content": "Government announces new NEP",
         "domain": "Politics",
         "trust_label": "HIGH TRUST",
         "classify_method": "groq"},
    ]
    results = critique_batch(test)
    for art in results:
        print(f"\n[{art.get('critic_verdict','?')}] {art['title'][:50]}")
        print(f"  Domain    : {art['domain']}")
        print(f"  Corrected : {art.get('critic_corrected')}")
        print(f"  Note      : {art.get('critic_note','')[:80]}")
    print("\ncritic_agent OK")
