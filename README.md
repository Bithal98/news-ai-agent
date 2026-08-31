# 📰 News AI Agent — India News Intelligence Platform

An AI-powered multi-agent news intelligence platform that collects, verifies, classifies, enriches, and analyzes Indian news using **Agentic AI, RAG, LLMs, and semantic search**.
<img width="1915" height="1022" alt="image" src="https://github.com/user-attachments/assets/464fda0e-9ee2-4ea5-8e9b-a7926bfead14" />

---

## 🚀 Overview

News AI Agent automates the processing of news from RSS feeds and web sources and converts unstructured articles into structured intelligence.

The platform can:

- Collect news from multiple sources
- Detect Indian states and districts
- Classify news by domain
- Verify source credibility
- Detect duplicate articles
- Translate and summarize news
- Detect emergency and public-safety events
- Search news using semantic retrieval
- Answer questions using RAG
- Analyze WhatsApp-style fake-news claims
- Extract and analyze government PDFs
- Provide news analytics through a Streamlit dashboard

---

## 🏗️ Architecture

```text
RSS Feeds / Web Search
          ↓
    News Collection
          ↓
     AI Processing
          ↓
 ┌───────────────────────┐
 │ Geo Detection         │
 │ Classification        │
 │ Source Verification   │
 │ Deduplication         │
 │ Translation           │
 │ Summarization         │
 │ Emergency Detection   │
 └───────────┬───────────┘
             ↓
      SQLite Database
             +
         ChromaDB
             ↓
        RAG Pipeline
             ↓
      Groq / Gemini LLM
             ↓
     Streamlit Dashboard
🤖 Multi-Agent Pipeline

The system is implemented using a 13-agent LangGraph architecture, where specialized agents handle different stages of the news-processing workflow.

News Sources
     ↓
Collection Agents
     ↓
Geo Validation
     ↓
News Classification
     ↓
Source Verification
     ↓
Duplicate Detection
     ↓
Translation
     ↓
Summarization
     ↓
Emergency Detection
     ↓
Database Storage
     ↓
Vector Indexing
     ↓
RAG / AI Chat

This modular design allows individual agents to be evaluated, improved, or replaced independently.

🔎 RAG & Semantic Search

The platform uses Retrieval-Augmented Generation (RAG) to answer questions using the processed news corpus.

User Question
      ↓
Query Embedding
      ↓
ChromaDB Semantic Search
      ↓
Relevant News
      ↓
Context
      ↓
LLM
      ↓
Grounded Answer

Technologies used:

ChromaDB
Sentence Transformers
Vector Embeddings
Groq / Gemini
RAG
📊 Key Features
📰 News Intelligence

Collects and processes Indian news from RSS feeds and web search sources.

📍 Geo-Tagging

Identifies Indian states and districts mentioned in news articles and enables location-based filtering.

🏷️ Domain Classification

Classifies news into domains such as:

Crime
Digital Fraud
Politics
Health
Accident / Disaster
Environment
Education
✅ Source Verification

Analyzes available sources and categorizes news based on credibility and supporting evidence.
<img width="1910" height="1001" alt="image" src="https://github.com/user-attachments/assets/431c0f5f-6a1a-447a-8034-d3209ebde6bf" />

🚨 Emergency Intelligence

Detects critical events including:

Floods
Accidents
Crime
Health emergencies
Public safety incidents

The Emergency Zone provides affected districts, severity indicators, casualty information, and emergency contacts.

📱 Fake News Checker

Allows users to submit:

WhatsApp messages
Headlines
News claims

The system evaluates the claim against available evidence and returns a verdict with confidence information.

📄 PDF Intelligence

Supports government/public-sector PDF analysis through:

PDF
 ↓
Text Extraction
 ↓
Chunking
 ↓
Embeddings
 ↓
ChromaDB
 ↓
Semantic Retrieval
 ↓
AI Analysis
📈 News Analytics

Provides:

Domain-wise analysis
Timeline analysis
Source comparison
Geographic filtering
Emergency statistics
Research metrics
🧪 Evaluation

The current project includes evaluation experiments for different components.

Component	Result
Geo-Relevance	0.90 F1
Deduplication	0.85 F1
Fact Check Accuracy	88%
Emergency Accuracy	93%
Classifier Accuracy	85%
WhatsApp Detection	100%

The metrics are based on the project's evaluation datasets and experimental setup.

🔬 Research & Ablation Study

The platform includes a Research Metrics module for evaluating the contribution of individual agents.

The system can compare:

Full System
     ↓
Remove Agent
     ↓
Evaluate
     ↓
Compare Accuracy

This helps identify which components contribute most to the overall system performance.

🖥️ Application Screenshots
News Intelligence Dashboard

Fake News Checker

PDF Intelligence

Emergency Impact Zone

Research Metrics

🛠️ Tech Stack
AI / LLM
Groq
Gemini
LangGraph
Agentic AI
RAG
NLP / Retrieval
Sentence Transformers
ChromaDB
Semantic Search
Vector Embeddings
Data
Python
SQLite
RSS Feeds
Web Search
Application
Streamlit
📁 Project Structure
News-AI-Agent/
│
├── app.py
├── agents/
├── pipeline/
├── rag/
├── database/
├── evaluation/
├── data/
├── docs/
│   └── images/
│       ├── dashboard.png
│       ├── fake-news-checker.png
│       ├── pdf-intelligence.png
│       ├── emergency-zone.png
│       └── research-metrics.png
│
├── requirements.txt
├── .env
└── README.md
⚙️ Installation
1. Clone the repository
git clone https://github.com/Bithal98/News-AI-Agent.git
cd News-AI-Agent
2. Create virtual environment
python -m venv venv

Activate it:

Windows

venv\Scripts\activate

Linux / macOS

source venv/bin/activate
3. Install dependencies
pip install -r requirements.txt
🔑 Configuration

Create a .env file:

GROQ_API_KEY=your_groq_api_key
GEMINI_API_KEY=your_gemini_api_key

Add other API credentials required by your configured services.

Do not commit API keys to GitHub.

▶️ Run the Application
streamlit run app.py

The Streamlit dashboard will open in your browser.

💡 Example Use Cases
Government & Public Intelligence

Monitor regional developments and public-sector events across India.

Emergency Monitoring

Identify and analyze disasters, accidents, crime, and public-safety events.

Media Monitoring

Compare reporting across different news sources.

Misinformation Detection

Analyze potentially misleading news and WhatsApp claims.

Document Intelligence

Extract and query information from government PDFs.

⚠️ Limitations

The system is an AI-assisted news intelligence platform, not an absolute source of truth.

Potential limitations include:

Source reliability
Conflicting reports
LLM errors
Classification errors
Translation errors
Incorrect location detection
False positives in emergency detection

Important claims should be verified against trusted primary sources.

🚀 Future Improvements
Real-time news alerts
Advanced multilingual support
Knowledge graph integration
Improved source credibility scoring
Claim-level evidence retrieval
Automated source triangulation
Real-time event clustering
Human-in-the-loop verification
Advanced agent evaluation
👨‍💻 Author

Bithal Kumar Sahoo

AI/ML | Credit Risk Analytics | Generative AI | Agentic AI

GitHub:
https://github.com/Bithal98

LinkedIn:
https://www.linkedin.com/in/bithal-sahoo-22787a2b6/
