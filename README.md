# Illinois Government Document Intelligence System

An AI-powered RAG (Retrieval-Augmented Generation) pipeline that monitors Illinois
government websites for new PDF documents, embeds them into a vector database, and
lets you ask natural language questions grounded in the actual source documents.

## Architecture

```
Illinois Gov Websites
        ↓
  [Phase 1] scraper.py       ← fetch PDFs, extract text, store in SQLite
        ↓
  [Phase 2] embedder.py      ← chunk text, embed, store in ChromaDB
        ↓
  [Phase 3] query.py         ← RAG engine (semantic search + Claude)
        ↓
  [Phase 4] streamlit_app.py ← chat UI with citations
        ↓
  [Phase 5] GitHub Actions   ← scheduled runs + eval logging
```

## Tracked Agencies

| ID | Agency |
|----|--------|
| `il_auditor` | Illinois Auditor General |
| `il_comptroller` | Illinois Comptroller |
| `il_cgfa` | Commission on Government Forecasting & Accountability |
| `il_oeig` | Office of Executive Inspector General |
| `il_treasurer` | Illinois Treasurer |
| `chicago_ig` | City of Chicago Inspector General |
| `il_bga` | Better Government Association |
| `civic_fed` | Civic Federation |
| `il_lac` | Legislative Audit Commission |
| `il_supreme_court` | Illinois Supreme Court |

## Setup

```bash
# Clone and install
pip install -r requirements.txt

# List all configured sites
python scraper/scraper.py --list

# Scrape all sites
python scraper/scraper.py

# Scrape a single site
python scraper/scraper.py --site il_auditor
```

## Project Structure

```
illinois-doc-intelligence/
├── scraper/
│   ├── sites.yaml          # site configuration
│   └── scraper.py          # Phase 1: fetch + extract
├── pipeline/
│   ├── chunker.py          # Phase 2a: split docs into chunks
│   └── embedder.py         # Phase 2b: embed + store in ChromaDB
├── rag/
│   └── query.py            # Phase 3: RAG query engine
├── app/
│   └── streamlit_app.py    # Phase 4: chat UI
├── eval/
│   └── eval_log.db         # query/answer evaluation log
├── data/
│   ├── documents.db        # SQLite - scraped document metadata
│   └── pdfs/               # downloaded PDF files
├── .github/workflows/
│   └── ingest.yml          # Phase 5: scheduled GitHub Action
└── requirements.txt
```

## Data Flow

1. `scraper.py` fetches PDF links from each site, downloads new ones,
   extracts text with pdfplumber, and stores everything in `data/documents.db`

2. `embedder.py` reads unembedded documents from SQLite, splits them into
   overlapping chunks (~500 words), generates embeddings with sentence-transformers,
   and stores them in ChromaDB

3. `query.py` takes a natural language question, embeds it, retrieves the top-k
   most relevant chunks from ChromaDB, and sends them to Claude to generate
   a grounded, cited answer

4. `streamlit_app.py` wraps the query engine in a chat interface

5. GitHub Actions runs the full ingest pipeline on a schedule (daily/weekly)
