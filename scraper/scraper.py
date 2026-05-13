"""
scraper.py
----------
Phase 1: Scrape Illinois government sites for PDF documents,
download them, extract text, and save to a local SQLite database.

Run: python scraper.py
     python scraper.py --site il_auditor   (single site)
     python scraper.py --list              (show all sites)
"""

import os
import re
import time
import random
import hashlib
import sqlite3
import argparse
import logging
import requests
import pdfplumber
import yaml
import concurrent.futures
from datetime import datetime, timezone
from pathlib import Path
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).parent.parent          # project root
DATA_DIR   = BASE_DIR / "data"
PDF_DIR    = DATA_DIR / "pdfs"
DB_PATH    = DATA_DIR / "documents.db"
SITES_YAML = Path(__file__).parent / "sites.yaml"

DATA_DIR.mkdir(parents=True, exist_ok=True)
PDF_DIR.mkdir(parents=True, exist_ok=True)

# ── HTTP session ───────────────────────────────────────────────────────────────
# Rotating user agents — government sites sometimes block default requests UA
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": random.choice(USER_AGENTS),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
})

# ── Database ───────────────────────────────────────────────────────────────────

def init_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Create the database and tables if they don't exist."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")   # safe concurrent reads
    conn.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            url           TEXT    UNIQUE NOT NULL,
            sha256        TEXT,
            site_id       TEXT    NOT NULL,
            agency        TEXT    NOT NULL,
            title         TEXT,
            tags          TEXT,
            pdf_path      TEXT,
            text_preview  TEXT,
            full_text     TEXT,
            page_count    INTEGER,
            embedded      INTEGER DEFAULT 0,   -- 0 = not yet embedded
            first_seen    TEXT    NOT NULL,
            last_seen     TEXT    NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scrape_runs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at  TEXT NOT NULL,
            finished_at TEXT,
            sites_checked INTEGER DEFAULT 0,
            new_docs      INTEGER DEFAULT 0,
            errors        INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    return conn


def is_known(conn: sqlite3.Connection, url: str) -> bool:
    """Return True if we've already seen this URL."""
    row = conn.execute("SELECT 1 FROM documents WHERE url = ?", (url,)).fetchone()
    return row is not None


def save_document(conn: sqlite3.Connection, doc: dict) -> None:
    """Insert a new document row."""
    now = datetime.now(timezone.utc).isoformat()
    conn.execute("""
        INSERT INTO documents
            (url, sha256, site_id, agency, title, tags, pdf_path,
             text_preview, full_text, page_count, first_seen, last_seen)
        VALUES
            (:url, :sha256, :site_id, :agency, :title, :tags, :pdf_path,
             :text_preview, :full_text, :page_count, :first_seen, :last_seen)
        ON CONFLICT(url) DO UPDATE SET
            last_seen = excluded.last_seen,
            sha256    = excluded.sha256
    """, {**doc, "first_seen": now, "last_seen": now})
    conn.commit()


# ── PDF helpers ────────────────────────────────────────────────────────────────

def clean_text(raw: str) -> str:
    """Remove excessive whitespace and non-printable characters."""
    raw = re.sub(r"[^\x20-\x7E\n]", " ", raw)    # keep printable ASCII + newlines
    raw = re.sub(r"\n{3,}", "\n\n", raw)           # collapse blank lines
    raw = re.sub(r"[ \t]{2,}", " ", raw)           # collapse spaces
    return raw.strip()


def pdf_to_text(pdf_path: Path, max_pages: int = 50) -> tuple[str, int]:
    """
    Extract text from a PDF file.
    Returns (full_text, page_count).
    Caps at max_pages to avoid token overload on huge reports.
    """
    text_parts = []
    page_count = 0

    try:
        with pdfplumber.open(pdf_path) as pdf:
            page_count = len(pdf.pages)
            for page in pdf.pages[:max_pages]:
                t = page.extract_text()
                if t:
                    text_parts.append(t)
    except Exception as e:
        log.warning(f"pdfplumber error on {pdf_path.name}: {e}")

    full_text = clean_text("\n\n".join(text_parts))
    return full_text, page_count


def hash_file(path: Path) -> str:
    """SHA-256 of a file — used to detect duplicate/updated PDFs."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


# ── Scraping ───────────────────────────────────────────────────────────────────

def fetch_pdf_links_html(site: dict) -> list[dict]:
    """Scrape a standard HTML page for PDF links."""
    links = []
    try:
        resp = SESSION.get(site["url"], timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href.lower().endswith(".pdf"):
                continue

            full_url = urljoin(site["url"], href)

            # Skip off-domain PDFs
            base_domain = urlparse(site["url"]).netloc
            link_domain = urlparse(full_url).netloc
            if base_domain not in link_domain and link_domain not in base_domain:
                continue

            title = a.get_text(strip=True) or Path(urlparse(full_url).path).stem
            title = re.sub(r"\s+", " ", title)[:200]
            links.append({"url": full_url, "title": title})

    except requests.RequestException as e:
        log.warning(f"  {site['id']}: fetch error — {e}")

    return links


def fetch_pdf_links_rss(site: dict) -> list[dict]:
    """
    Parse an RSS/Atom feed and extract any PDF enclosures or
    links found in item descriptions/content.
    """
    import xml.etree.ElementTree as ET
    links = []
    try:
        resp = SESSION.get(site["url"], timeout=20)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)

        # Handle both RSS (channel/item) and Atom (feed/entry) formats
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = root.findall(".//item") or root.findall(".//atom:entry", ns)

        for item in items:
            # Try to get title
            title_el = item.find("title") or item.find("atom:title", ns)
            title = title_el.text.strip() if title_el is not None and title_el.text else "Untitled"

            # Look for PDF in enclosure tag
            enclosure = item.find("enclosure")
            if enclosure is not None:
                url = enclosure.get("url", "")
                if url.lower().endswith(".pdf"):
                    links.append({"url": url, "title": title})
                    continue

            # Look for PDF link in <link> or <atom:link>
            link_el = item.find("link") or item.find("atom:link", ns)
            if link_el is not None:
                url = (link_el.text or link_el.get("href", "")).strip()
                if url.lower().endswith(".pdf"):
                    links.append({"url": url, "title": title})
                    continue

            # Search description/content for PDF URLs
            for tag in ["description", "content", "atom:content", "atom:summary"]:
                el = item.find(tag) or item.find(tag, ns)
                if el is not None and el.text:
                    soup = BeautifulSoup(el.text, "html.parser")
                    for a in soup.find_all("a", href=True):
                        href = a["href"].strip()
                        if href.lower().endswith(".pdf"):
                            full_url = urljoin(site["url"], href)
                            links.append({"url": full_url, "title": title})

    except Exception as e:
        log.warning(f"  {site['id']}: RSS parse error — {e}")

    return links


def fetch_pdf_links_hardcoded(site: dict) -> list[dict]:
    """
    For sites where PDFs follow a known URL pattern and can't be scraped.
    URLs and titles are defined directly in sites.yaml under pdf_urls.
    """
    return [
        {"url": entry["url"], "title": entry["title"]}
        for entry in site.get("pdf_urls", [])
    ]


def fetch_pdf_links(site: dict) -> list[dict]:
    """Route to the correct fetcher based on site handler config."""
    handler = site.get("handler", "html")
    if handler == "rss":
        links = fetch_pdf_links_rss(site)
    elif handler == "hardcoded":
        links = fetch_pdf_links_hardcoded(site)
    else:
        links = fetch_pdf_links_html(site)

    log.info(f"  {site['id']}: found {len(links)} PDF links")
    return links


def download_pdf(url: str, site_id: str) -> Path | None:
    """
    Download a PDF to data/pdfs/<site_id>/.
    Returns the local Path, or None on failure.
    """
    site_pdf_dir = PDF_DIR / site_id
    site_pdf_dir.mkdir(parents=True, exist_ok=True)

    # Use URL hash as filename to avoid collisions
    filename = hashlib.md5(url.encode()).hexdigest() + ".pdf"
    dest = site_pdf_dir / filename

    if dest.exists():
        return dest   # already downloaded

    try:
        resp = SESSION.get(url, timeout=30, stream=True)
        resp.raise_for_status()

        content_type = resp.headers.get("Content-Type", "")
        if "pdf" not in content_type.lower() and not url.lower().endswith(".pdf"):
            log.debug(f"  Skipping non-PDF content at {url}")
            return None

        with open(dest, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)

        log.debug(f"  Downloaded: {dest.name}")
        return dest

    except Exception as e:
        log.warning(f"  Download failed {url}: {e}")
        return None


# ── Per-site processing ────────────────────────────────────────────────────────

def process_site(site: dict, db_path: Path) -> dict:
    """
    Full pipeline for one site:
      fetch links → filter new → download → extract text → save
    Each thread creates its own SQLite connection to avoid threading issues.
    Returns a summary dict.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")

    summary = {"site_id": site["id"], "new": 0, "skipped": 0, "errors": 0}
    links = fetch_pdf_links(site)

    for link in links:
        url = link["url"]

        if is_known(conn, url):
            summary["skipped"] += 1
            continue

        # Small delay to be polite
        time.sleep(0.5)

        pdf_path = download_pdf(url, site["id"])
        if pdf_path is None:
            summary["errors"] += 1
            continue

        try:
            full_text, page_count = pdf_to_text(pdf_path)
            sha256 = hash_file(pdf_path)

            doc = {
                "url":          url,
                "sha256":       sha256,
                "site_id":      site["id"],
                "agency":       site["agency"],
                "title":        link["title"],
                "tags":         ", ".join(site.get("tags", [])),
                "pdf_path":     str(pdf_path),
                "text_preview": full_text[:500],
                "full_text":    full_text,
                "page_count":   page_count,
            }

            save_document(conn, doc)
            summary["new"] += 1
            log.info(f"  ✓ Saved: {link['title'][:60]}  ({page_count}pp)")

        except Exception as e:
            log.warning(f"  Error processing {url}: {e}")
            summary["errors"] += 1

    conn.close()
    return summary


# ── Main ───────────────────────────────────────────────────────────────────────

def run(site_filter: str | None = None) -> None:
    sites = yaml.safe_load(open(SITES_YAML, encoding="utf-8"))["sites"]

    if site_filter:
        sites = [s for s in sites if s["id"] == site_filter]
        if not sites:
            log.error(f"No site found with id '{site_filter}'")
            return

    conn = init_db()
    started = datetime.now(timezone.utc).isoformat()

    run_id = conn.execute(
        "INSERT INTO scrape_runs (started_at) VALUES (?)", (started,)
    ).lastrowid
    conn.commit()

    log.info(f"Starting scrape of {len(sites)} site(s)...")
    totals = {"new": 0, "skipped": 0, "errors": 0}

    # Each thread gets the db_path and creates its own connection (SQLite threading requirement)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(process_site, site, DB_PATH): site
            for site in sites
        }
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            for k in totals:
                totals[k] += result[k]

    finished = datetime.now(timezone.utc).isoformat()
    conn.execute("""
        UPDATE scrape_runs
        SET finished_at = ?, sites_checked = ?, new_docs = ?, errors = ?
        WHERE id = ?
    """, (finished, len(sites), totals["new"], totals["errors"], run_id))
    conn.commit()
    conn.close()

    log.info("─" * 50)
    log.info(f"Done.  New: {totals['new']}  |  Skipped: {totals['skipped']}  |  Errors: {totals['errors']}")
    log.info(f"Database: {DB_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Illinois Gov PDF Scraper")
    parser.add_argument("--site", help="Scrape a single site by id")
    parser.add_argument("--list", action="store_true", help="List all configured sites")
    args = parser.parse_args()

    if args.list:
        sites = yaml.safe_load(open(SITES_YAML, encoding="utf-8"))["sites"]
        print(f"\n{'ID':<25} {'Agency':<30} {'URL'}")
        print("─" * 90)
        for s in sites:
            print(f"{s['id']:<25} {s['agency']:<30} {s['url']}")
        print()
    else:
        run(site_filter=args.site)
