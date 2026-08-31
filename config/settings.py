import os

# API keys are loaded from environment variables so secrets are not committed.
def _split_env(name):
    return [value.strip() for value in os.getenv(name, "").split(",") if value.strip()]

GROQ_API_KEYS = _split_env("GROQ_API_KEYS")
GEMINI_API_KEYS = _split_env("GEMINI_API_KEYS")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
HF_TOKEN = os.getenv("HF_TOKEN", "")
# â”€â”€ Models â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
GROQ_MODEL       = "llama-3.3-70b-versatile"
GROQ_SMALL_MODEL = "llama-3.1-8b-instant"
GEMINI_MODEL     = "gemini-3-flash-preview"
EMBEDDING_MODEL  = "paraphrase-multilingual-MiniLM-L12-v2"

# â”€â”€ Paths â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
BASE_DIR        = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH         = os.path.join(BASE_DIR, "data", "news.db")
CHROMA_DIR      = os.path.join(BASE_DIR, "data", "chroma")
DISTRICTS_CACHE = os.path.join(BASE_DIR, "data", "districts.json")

# â”€â”€ Pipeline Settings â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
MAX_ARTICLES_PER_SOURCE = 20
MAX_CONTENT_CHARS       = 2000
DAYS_TO_KEEP            = 30
PIPELINE_INTERVAL_HOURS = 6

# â”€â”€ 5 Domains â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
DOMAINS = {
    "Crime": {
        "keywords": [
            "murder", "killed", "arrested", "robbery", "theft",
            "kidnap", "rape", "assault", "crime", "criminal",
            "police", "fir", "custody", "drug", "smuggling",
        ],
        "subtopics": ["Murder", "Robbery", "Drug Trafficking", "Kidnapping"],
    },
    "Digital Fraud": {
        "keywords": [
            "fraud", "scam", "cyber", "upi", "phishing", "hacked",
            "cheated", "online fraud", "bank fraud", "otp fraud",
            "fake call", "investment scam", "identity theft",
        ],
        "subtopics": ["UPI Fraud", "Phishing", "Investment Scam", "Identity Theft"],
    },
    "Accident / Disaster": {
        "keywords": [
            "accident", "crash", "flood", "cyclone", "earthquake",
            "fire", "collapse", "landslide", "storm", "tsunami",
            "explosion", "blast", "disaster", "rescue", "relief",
        ],
        "subtopics": ["Road Accident", "Flood", "Cyclone", "Fire", "Building Collapse"],
    },
    "Politics": {
        "keywords": [
            "election", "government", "minister", "parliament",
            "policy", "modi", "cm", "pm", "bjp", "congress",
            "assembly", "vote", "mla", "mp", "chief minister",
        ],
        "subtopics": ["Election", "Policy", "Parliament", "State Government"],
    },
   "Environment": {
        "keywords": [
            "climate", "pollution", "forest", "wildlife",
            "drought", "environment", "deforestation", "air quality",
            "water crisis", "global warming", "biodiversity",
            "forest fire", "wildfire", "jungle fire", "simlipal",
            "sanctuary", "national park", "reserve forest",
        ],
        "subtopics": ["Climate Change", "Pollution", "Wildlife", "Deforestation"],
    },
}

# â”€â”€ Indian States â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar",
    "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan",
    "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
    "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Delhi", "Jammu and Kashmir", "Ladakh", "Puducherry",
]

# â”€â”€ National RSS Sources (covers all India) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# These are fixed trusted sources only
# State level news comes from live search automatically
RSS_SOURCES = {
    # Tier 1 â€” Official Government
    "PIB India": {
        "url":   "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
        "tier":  1,
        "trust": 1.0,
        "geo":   "India",
    },
   "IMD": {
        "url":   "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
        "tier":  1,
        "trust": 1.0,
        "geo":   "India",
    },
    "NDMA": {
        "url":   "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
        "tier":  1,
        "trust": 1.0,
        "geo":   "India",
    },

    # Tier 2 â€” National Media
    "The Hindu": {
        "url":   "https://www.thehindu.com/news/national/?service=rss",
        "tier":  2,
        "trust": 0.90,
        "geo":   "India",
    },
    "NDTV": {
        "url":   "https://feeds.feedburner.com/ndtvnews-india-news",
        "tier":  2,
        "trust": 0.85,
        "geo":   "India",
    },
    "BBC India": {
        "url":   "https://feeds.bbci.co.uk/news/world/asia/rss.xml",
        "tier":  2,
        "trust": 0.92,
        "geo":   "India",
    },
    "Times of India": {
        "url":   "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
        "tier":  2,
        "trust": 0.85,
        "geo":   "India",
    },
    "Indian Express": {
        "url":   "https://indianexpress.com/feed/",
        "tier":  2,
        "trust": 0.88,
        "geo":   "India",
    },
    "India Today": {
        "url":   "https://www.indiatoday.in/rss/home",
        "tier":  2,
        "trust": 0.85,
        "geo":   "India",
    },
    "News18": {
        "url":   "https://www.news18.com/rss/india.xml",
        "tier":  2,
        "trust": 0.83,
        "geo":   "India",

    },
    # â”€â”€ Hindi National Sources â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "Dainik Bhaskar": {
        "url":   "https://www.bhaskar.com/rss-feed/1061/",
        "tier":  2,
        "trust": 0.82,
        "geo":   "India",
        "lang":  "hi",
    },
    "Amar Ujala": {
        "url":   "https://www.amarujala.com/rss/breaking-news.xml",
        "tier":  2,
        "trust": 0.81,
        "geo":   "India",
        "lang":  "hi",
    },
    "Navbharat Times": {
        "url":   "https://navbharattimes.indiatimes.com/rssfeedstopstories.cms",
        "tier":  2,
        "trust": 0.80,
        "geo":   "India",
        "lang":  "hi",
    },

    # â”€â”€ Wire Services (high trust) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "PTI": {
        "url":   "https://www.ptinews.com/rss/topstories.xml",
        "tier":  1,
        "trust": 0.95,
        "geo":   "India",
        "lang":  "en",
    },
    "ANI": {
        "url":   "https://www.aninews.in/rss/",
        "tier":  1,
        "trust": 0.92,
        "geo":   "India",
        "lang":  "en",
    },

    # â”€â”€ Official Fact Check â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "PIB Fact Check": {
        "url":   "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
        "tier":  1,
        "trust": 1.0,
        "geo":   "India",
        "lang":  "en",
    },

    # â”€â”€ South Indian Sources â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "Deccan Herald": {
        "url":   "https://www.deccanherald.com/rss-feeds",
        "tier":  2,
        "trust": 0.83,
        "geo":   "Karnataka",
        "lang":  "en",
    },
    "Deccan Chronicle": {
        "url":   "https://www.deccanchronicle.com/rss_feed/",
        "tier":  2,
        "trust": 0.81,
        "geo":   "Andhra Pradesh",
        "lang":  "en",
    },
    "The New Indian Express": {
        "url":   "https://www.newindianexpress.com/rss/",
        "tier":  2,
        "trust": 0.82,
        "geo":   "Chennai",
        "lang":  "en",
    },

    # â”€â”€ Bengali Sources â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "The Telegraph India": {
        "url":   "https://www.telegraphindia.com/rss/",
        "tier":  2,
        "trust": 0.85,
        "geo":   "West Bengal",
        "lang":  "en",
    },

    # â”€â”€ Business / Economy â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "The Economic Times": {
        "url":   "https://economictimes.indiatimes.com/rssfeedstopstories.cms",
        "tier":  2,
        "trust": 0.85,
        "geo":   "India",
        "lang":  "en",
    },
    "Business Standard": {
        "url":   "https://www.business-standard.com/rss/home_page_top_stories.rss",
        "tier":  2,
        "trust": 0.86,
        "geo":   "India",
        "lang":  "en",
    },

    # â”€â”€ Digital/Fact Check Specific â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    "The Quint": {
        "url":   "https://www.thequint.com/rss",
        "tier":  2,
        "trust": 0.80,
        "geo":   "India",
        "lang":  "en",
    },
    "Scroll": {
        "url":   "https://scroll.in/rss",
        "tier":  2,
        "trust": 0.82,
        "geo":   "India",
        "lang":  "en",
    },
    "The Wire": {
        "url":   "https://thewire.in/rss",
        "tier":  2,
        "trust": 0.81,
        "geo":   "India",
        "lang":  "en",
    },
}

# â”€â”€ Live Search Queries (auto-built per state/district) â”€â”€â”€â”€â”€â”€â”€
# These are templates. geo_agent fills in the state and district.
# Example: "Odisha Puri crime news today"
LIVE_SEARCH_TEMPLATES = [
    "{state} {district} news today",
    "{state} {district} {domain} news",
    "{state} {district} latest news",
]















