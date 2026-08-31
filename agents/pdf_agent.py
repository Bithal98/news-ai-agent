"""
agents/pdf_agent.py
Job 1 — download PDF from URL or accept uploaded file
Job 2 — extract text using Gemini Vision (page by page)
Job 3 — send extracted text through full pipeline
         geo → classify → emergency → store → RAG embed
Job 4 — make PDF content searchable and comparable with news
"""

import os
import sys
import json
import time
import tempfile
import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "config"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import settings

try:
    import google.generativeai as genai
    GEMINI_OK = True
except ImportError:
    GEMINI_OK = False

try:
    import fitz  # PyMuPDF
    PYMUPDF_OK = True
except ImportError:
    PYMUPDF_OK = False
    print("[pdf] PyMuPDF not installed — run: pip install pymupdf")

_gemini_index    = 0
_gemini_cooldown = {}


def _next_gemini_key() -> str:
    global _gemini_index
    keys = settings.GEMINI_API_KEYS
    for _ in range(len(keys)):
        key = keys[_gemini_index % len(keys)]
        _gemini_index += 1
        if time.time() > _gemini_cooldown.get(key, 0):
            return key
    return keys[0]


def _cooldown_gemini(key: str):
    _gemini_cooldown[key] = time.time() + 60


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


# ════════════════════════════════════════════════════════════
# JOB 1 — DOWNLOAD PDF
# ════════════════════════════════════════════════════════════

def download_pdf(url: str) -> str:
    """
    Download PDF from URL to temp file.
    Returns local file path or None on failure.
    """
    try:
        print(f"[pdf] Downloading: {url[:80]}")
        resp = requests.get(
            url,
            headers = HEADERS,
            timeout = 30,
            stream  = True,
        )
        if resp.status_code != 200:
            print(f"[pdf] Download failed: HTTP {resp.status_code}")
            return None

        # save to temp file
        tmp = tempfile.NamedTemporaryFile(
            delete = False,
            suffix = ".pdf",
        )
        for chunk in resp.iter_content(chunk_size=8192):
            tmp.write(chunk)
        tmp.close()

        size_kb = os.path.getsize(tmp.name) // 1024
        print(f"[pdf] Downloaded {size_kb}KB → {tmp.name}")
        return tmp.name

    except Exception as e:
        print(f"[pdf] Download error: {e}")
        return None


# ════════════════════════════════════════════════════════════
# JOB 2 — EXTRACT TEXT
# ════════════════════════════════════════════════════════════

def _extract_page_text_pymupdf(pdf_path: str, page_num: int) -> str:
    """Extract text from one PDF page using PyMuPDF."""
    try:
        doc  = fitz.open(pdf_path)
        page = doc[page_num]
        text = page.get_text("text")
        doc.close()
        return text.strip()
    except Exception as e:
        print(f"[pdf] PyMuPDF error page {page_num}: {e}")
        return ""


def _extract_page_text_gemini(
        pdf_path: str, page_num: int) -> str:
    """
    Extract text from one PDF page using Gemini Vision.
    Used when page has no selectable text (scanned PDF).
    """
    if not GEMINI_OK:
        return ""

    keys = [k for k in settings.GEMINI_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return ""

    try:
        # render page as image
        doc  = fitz.open(pdf_path)
        page = doc[page_num]
        mat  = fitz.Matrix(2.0, 2.0)  # 2x zoom for clarity
        pix  = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")
        doc.close()

        # send to Gemini Vision
        key = _next_gemini_key()
        genai.configure(api_key=key)
        model = genai.GenerativeModel("gemini-1.5-flash")

        import PIL.Image
        import io
        img = PIL.Image.open(io.BytesIO(img_bytes))

        prompt = """Extract ALL text from this document image.
This is an official Indian government document or news article.
Return only the extracted text, nothing else.
Preserve structure — headings, paragraphs, tables, numbers.
If it contains data in Hindi or Odia, extract that too."""

        resp = model.generate_content([prompt, img])
        return resp.text.strip()

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_gemini(_next_gemini_key())
        print(f"[pdf] Gemini Vision error page {page_num}: {e}")
        return ""


def extract_text(pdf_path: str,
                 max_pages: int = 10) -> list:
    """
    Extract text from all pages of a PDF.
    Tries PyMuPDF first (fast, free).
    Falls back to Gemini Vision for scanned pages.
    Returns list of page dicts.
    """
    if not PYMUPDF_OK:
        print("[pdf] PyMuPDF not available")
        return []

    try:
        doc        = fitz.open(pdf_path)
        num_pages  = min(len(doc), max_pages)
        doc.close()
    except Exception as e:
        print(f"[pdf] Cannot open PDF: {e}")
        return []

    pages = []
    print(f"[pdf] Extracting text from {num_pages} pages...")

    for i in range(num_pages):
        print(f"  Page {i+1}/{num_pages}...", end=" ")

        # try PyMuPDF first
        text = _extract_page_text_pymupdf(pdf_path, i)

        # if too short — likely scanned, use Gemini Vision
        if len(text.strip()) < 100:
            print("scanned — using Gemini Vision...", end=" ")
            text = _extract_page_text_gemini(pdf_path, i)

        if text:
            pages.append({
                "page":    i + 1,
                "text":    text,
                "chars":   len(text),
                "method":  "pymupdf" if len(text) >= 100
                           else "gemini_vision",
            })
            print(f"{len(text)} chars")
        else:
            print("empty")

    print(f"[pdf] Extracted {len(pages)} pages "
          f"with {sum(p['chars'] for p in pages)} total chars")
    return pages


# ════════════════════════════════════════════════════════════
# JOB 3 — ANALYZE PDF CONTENT
# ════════════════════════════════════════════════════════════
def _analyze_with_groq(text: str, source_name: str) -> dict:
    """Use Groq to analyze PDF content. Primary analyzer."""
    try:
        from groq import Groq
        keys = [k for k in settings.GROQ_API_KEYS
                if not k.startswith("your_")]
        if not keys:
            return {}

        client = Groq(api_key=keys[0])
        prompt = """Analyze this official Indian document and extract key information.

Document text:
{text}

Return ONLY valid JSON:
{{
  "title": "document title or main heading",
  "document_type": "government report / press release / survey / notification / other",
  "date": "date mentioned or empty string",
  "state": "Indian state mentioned or empty string",
  "district": "district mentioned or empty string",
  "summary": "2-3 sentence summary",
  "key_facts": ["fact 1", "fact 2", "fact 3"],
  "numbers": ["important statistics"],
  "domain": "Crime or Digital Fraud or Accident / Disaster or Politics or Environment or General",
  "is_emergency": true or false
}}""".format(text=text[:3000])

        resp = client.chat.completions.create(
            model           = settings.GROQ_MODEL,
            messages        = [{"role": "user", "content": prompt}],
            max_tokens      = 400,
            temperature     = 0.1,
            response_format = {"type": "json_object"},
        )
        raw  = resp.choices[0].message.content.strip()
        return json.loads(raw)

    except Exception as e:
        print(f"[pdf] Groq analysis error: {e}")
        return {}


def _analyze_with_gemini(
        text: str, source_name: str) -> dict:
    """
    Use Gemini to analyze PDF content and extract key information.
    Returns structured summary dict.
    """
    if not GEMINI_OK:
        return {}

    keys = [k for k in settings.GEMINI_API_KEYS
            if not k.startswith("your_")]
    if not keys:
        return {}

    key = _next_gemini_key()

    try:
        genai.configure(api_key=key)
        model = genai.GenerativeModel(settings.GEMINI_MODEL)

        prompt = """Analyze this official Indian document/report and extract key information.

Document text:
{text}

Extract and return ONLY valid JSON:
{{
  "title": "document title or main heading",
  "document_type": "government report / press release / survey / notification / other",
  "date": "date mentioned in document or empty string",
  "state": "Indian state mentioned or empty string",
  "district": "district mentioned or empty string",
  "summary": "2-3 sentence summary of main content",
  "key_facts": ["fact 1", "fact 2", "fact 3"],
  "numbers": ["any important statistics or numbers"],
  "domain": "Crime or Digital Fraud or Accident / Disaster or Politics or Environment or General",
  "is_emergency": true or false
}}""".format(text=text[:3000])

        resp = model.generate_content(prompt)
        raw  = resp.text.strip()
        raw  = raw.replace("```json","").replace("```","").strip()
        data = json.loads(raw)
        return data

    except Exception as e:
        err = str(e).lower()
        if "rate" in err or "429" in err:
            _cooldown_gemini(key)
        print(f"[pdf] Gemini analysis error: {e}")
        return {}


# ════════════════════════════════════════════════════════════
# JOB 4 — CONVERT TO ARTICLES AND STORE
# ════════════════════════════════════════════════════════════

def _pages_to_articles(
        pages:       list,
        source_name: str,
        source_url:  str,
        analysis:    dict) -> list:
    """
    Convert PDF pages into article dicts
    compatible with our pipeline.
    """
    from datetime import datetime

    articles = []
    title    = analysis.get("title", source_name)
    date     = analysis.get("date",
               datetime.utcnow().date().isoformat())
    state    = analysis.get("state", "")
    district = analysis.get("district", "")
    domain   = analysis.get("domain", "General")
    summary  = analysis.get("summary", "")

    # create one article per page
    for page in pages:
        art = {
            "url":         f"{source_url}#page{page['page']}",
            "title":       f"{title} — Page {page['page']}",
            "content":     page["text"][
                           :settings.MAX_CONTENT_CHARS],
            "source":      source_name,
            "trust_tier":  1,  # official documents are Tier 1
            "trust_score": 0.95,
            "trust_label": "VERIFIED",
            "domain":      domain,
            "subtopic":    analysis.get(
                           "document_type", ""),
            "state":       state,
            "district":    district,
            "pub_date":    date[:10] if date else
                          datetime.utcnow().date().isoformat(),
            "is_emergency": analysis.get(
                            "is_emergency", False),
            "severity":    "A" if analysis.get(
                           "is_emergency") else "",
            "source_type": "pdf",
            "pdf_url":     source_url,
        }
        articles.append(art)

    # also create a summary article
    if summary:
        key_facts = analysis.get("key_facts", [])
        numbers   = analysis.get("numbers", [])
        full_summary = (
            summary + "\n\nKey Facts:\n" +
            "\n".join(f"• {f}" for f in key_facts) +
            ("\n\nKey Numbers:\n" +
             "\n".join(f"• {n}" for n in numbers)
             if numbers else "")
        )
        articles.insert(0, {
            "url":         source_url,
            "title":       title,
            "content":     full_summary,
            "source":      source_name,
            "trust_tier":  1,
            "trust_score": 0.95,
            "trust_label": "VERIFIED",
            "domain":      domain,
            "subtopic":    analysis.get("document_type",""),
            "state":       state,
            "district":    district,
            "pub_date":    date[:10] if date else
                          datetime.utcnow().date().isoformat(),
            "is_emergency": analysis.get("is_emergency",False),
            "severity":    "A" if analysis.get(
                           "is_emergency") else "",
            "source_type": "pdf",
            "pdf_url":     source_url,
        })

    return articles


# ════════════════════════════════════════════════════════════
# MAIN PROCESS FUNCTION
# ════════════════════════════════════════════════════════════

def process_pdf(
    source:      str,
    source_name: str = "Official Document",
    is_url:      bool = True,
) -> dict:
    """
    Main entry point for PDF processing.
    Args:
        source      — URL or local file path
        source_name — name to give this source
        is_url      — True if source is URL, False if file path
    Returns dict with articles, analysis, and stats.
    """
    print(f"\n[pdf] Processing: {source_name}")
    print(f"[pdf] Source: {source[:80]}")

    # step 1 — get PDF file
    if is_url:
        pdf_path = download_pdf(source)
        if not pdf_path:
            return {
                "success":  False,
                "error":    "Could not download PDF",
                "articles": [],
            }
    else:
        pdf_path = source
        if not os.path.exists(pdf_path):
            return {
                "success":  False,
                "error":    f"File not found: {pdf_path}",
                "articles": [],
            }

    # step 2 — extract text
    pages = extract_text(pdf_path, max_pages=10)
    if not pages:
        return {
            "success":  False,
            "error":    "Could not extract text from PDF",
            "articles": [],
        }

    # step 3 — analyze content
    full_text = "\n\n".join(p["text"] for p in pages)
    print(f"[pdf] Analyzing content...")
    # try Groq first — faster and no daily limit
    analysis = _analyze_with_groq(full_text, source_name)
    if not analysis:
        print(f"[pdf] Groq failed — trying Gemini...")
        analysis = _analyze_with_gemini(full_text, source_name)
    if not analysis:
        analysis = {
            "title":         source_name,
            "document_type": "unknown",
            "date":          "",
            "state":         "",
            "district":      "",
            "summary":       "",
            "key_facts":     [],
            "numbers":       [],
            "domain":        "General",
            "is_emergency":  False,
        }
    print(f"[pdf] Analysis: title='{analysis.get('title','')}' "
          f"domain={analysis.get('domain','')} "
          f"state={analysis.get('state','')}")

    # step 4 — convert to articles
    articles = _pages_to_articles(
        pages       = pages,
        source_name = source_name,
        source_url  = source if is_url else f"file://{source}",
        analysis    = analysis,
    )

    # step 5 — store in DB
    import db
    db.init_db()
    stored = 0
    for art in articles:
        if db.insert_article(art):
            stored += 1

    # step 6 — embed in RAG
    from agents.rag_agent import embed_articles
    embedded = embed_articles(articles)

    # cleanup temp file
    if is_url and pdf_path:
        try:
            os.unlink(pdf_path)
        except Exception:
            pass

    print(f"[pdf] Done — {len(articles)} articles, "
          f"{stored} stored, {embedded} embedded")

    return {
        "success":   True,
        "articles":  articles,
        "analysis":  analysis,
        "pages":     len(pages),
        "stored":    stored,
        "embedded":  embedded,
        "title":     analysis.get("title", source_name),
        "summary":   analysis.get("summary", ""),
        "key_facts": analysis.get("key_facts", []),
        "numbers":   analysis.get("numbers", []),
        "state":     analysis.get("state", ""),
        "district":  analysis.get("district", ""),
        "domain":    analysis.get("domain", "General"),
    }


# ════════════════════════════════════════════════════════════
# SELF TEST
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 50)
    print("PDF AGENT — SELF TEST")
    print("=" * 50)

    print(f"\nPyMuPDF available : {PYMUPDF_OK}")
    print(f"Gemini available  : {GEMINI_OK}")

    if not PYMUPDF_OK:
        print("\nInstall PyMuPDF: pip install pymupdf")
        sys.exit(1)

    # test with a real government PDF
    test_url = (
        "https://pib.gov.in/PressReleasePage.aspx?PRID=2118846"
    )

    print(f"\nTesting with PIB press release...")
    print("Note: This tests the full pipeline")
    print("If URL fails we test with a simple text PDF\n")

    # create a simple test PDF for offline testing
    try:
        import fitz
        doc  = fitz.open()
        page = doc.new_page()
        page.insert_text(
            (50, 50),
            """GOVERNMENT OF ODISHA
DISASTER MANAGEMENT DEPARTMENT
Press Release — April 20, 2026

Cyclone Alert for Coastal Odisha

The India Meteorological Department has issued a red alert
for coastal districts of Odisha including Puri, Ganjam,
and Kendrapara districts.

As per latest reports, 15 families have been evacuated
from low-lying areas in Puri district.

Relief camps have been set up in 5 locations.
NDRF teams have been deployed in Puri and Ganjam.

Contact: Disaster Management Department, Bhubaneswar
Helpline: 1800-345-6789""",
            fontsize = 11,
        )
        test_path = "test_sample.pdf"
        doc.save(test_path)
        doc.close()
        print(f"Created test PDF: {test_path}")

        result = process_pdf(
            source      = test_path,
            source_name = "Odisha Disaster Management",
            is_url      = False,
        )

        if result["success"]:
            print(f"\nResult:")
            print(f"  Title    : {result['title']}")
            print(f"  Summary  : {result['summary'][:150]}")
            print(f"  Domain   : {result['domain']}")
            print(f"  State    : {result['state']}")
            print(f"  Pages    : {result['pages']}")
            print(f"  Articles : {len(result['articles'])}")
            print(f"  Stored   : {result['stored']}")
            print(f"  Key facts: {result['key_facts']}")
        else:
            print(f"Failed: {result['error']}")

        # cleanup
        os.unlink(test_path)

    except Exception as e:
        print(f"Test error: {e}")

    print("\npdf_agent OK")