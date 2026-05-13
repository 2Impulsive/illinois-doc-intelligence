"""
embedder.py
-----------
Phase 2: Read unembedded documents from SQLite, chunk the text,
embed each chunk with sentence-transformers, and store in Qdrant.

Run: py pipeline/embedder.py
     py pipeline/embedder.py --reset   (wipe and re-embed everything)
"""

import re
import sqlite3
import argparse
import logging
from pathlib import Path
from datetime import datetime, timezone

from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ── Paths & config ─────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent.parent
DB_PATH     = BASE_DIR / "data" / "documents.db"
QDRANT_PATH = BASE_DIR / "data" / "qdrant"

COLLECTION  = "illinois_docs"
MODEL_NAME  = "all-MiniLM-L6-v2"   # fast, 384-dim, great for semantic search
CHUNK_SIZE  = 500                   # words per chunk
CHUNK_OVERLAP = 50                  # word overlap between chunks
EMBED_BATCH = 32                    # chunks per embedding batch

QDRANT_PATH.mkdir(parents=True, exist_ok=True)


# ── Chunking ───────────────────────────────────────────────────────────────────

def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """
    Split text into overlapping word-based chunks.
    Returns a list of chunk strings.
    """
    if not text or not text.strip():
        return []

    # Normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()
    words = text.split()

    if len(words) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        if end == len(words):
            break
        start += chunk_size - overlap

    return chunks


# ── Qdrant setup ───────────────────────────────────────────────────────────────

def get_qdrant(reset: bool = False) -> QdrantClient:
    """Initialize Qdrant client with local file storage."""
    client = QdrantClient(path=str(QDRANT_PATH))

    collections = [c.name for c in client.get_collections().collections]

    if reset and COLLECTION in collections:
        client.delete_collection(COLLECTION)
        log.info(f"Deleted existing collection '{COLLECTION}'")
        collections = []

    if COLLECTION not in collections:
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=384, distance=Distance.COSINE),
        )
        log.info(f"Created collection '{COLLECTION}'")

    return client


# ── Main embedding pipeline ────────────────────────────────────────────────────

def run(reset: bool = False) -> None:
    # Load embedding model (downloads ~90MB on first run)
    log.info(f"Loading embedding model: {MODEL_NAME}")
    model = SentenceTransformer(MODEL_NAME, trust_remote_code=True)
    log.info("Model loaded")

    # Connect to SQLite
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # Connect to Qdrant
    client = get_qdrant(reset=reset)

    # Get current max point ID so we don't collide
    try:
        count = client.count(collection_name=COLLECTION).count
    except Exception:
        count = 0

    point_id = count

    # Fetch documents to embed
    if reset:
        docs = conn.execute(
            "SELECT id, url, agency, title, tags, full_text FROM documents WHERE full_text IS NOT NULL"
        ).fetchall()
    else:
        docs = conn.execute(
            "SELECT id, url, agency, title, tags, full_text FROM documents WHERE embedded = 0 AND full_text IS NOT NULL"
        ).fetchall()

    if not docs:
        log.info("No new documents to embed.")
        conn.close()
        return

    log.info(f"Embedding {len(docs)} document(s)...")

    total_chunks = 0

    for doc in docs:
        chunks = chunk_text(doc["full_text"])
        if not chunks:
            log.warning(f"  Skipping empty doc: {doc['title']}")
            continue

        log.info(f"  {doc['agency'][:20]:<20} {doc['title'][:50]:<50} → {len(chunks)} chunks")

        # Embed all chunks for this doc in batches
        points = []
        for i in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[i : i + EMBED_BATCH]
            vectors = model.encode(batch, show_progress_bar=False, convert_to_numpy=True).tolist()

            for j, (chunk_text_str, vector) in enumerate(zip(batch, vectors)):
                chunk_index = i + j
                points.append(
                    PointStruct(
                        id=point_id,
                        vector=vector,
                        payload={
                            "doc_id":      doc["id"],
                            "url":         doc["url"],
                            "agency":      doc["agency"],
                            "title":       doc["title"],
                            "tags":        doc["tags"],
                            "chunk_index": chunk_index,
                            "chunk_total": len(chunks),
                            "text":        chunk_text_str,
                        }
                    )
                )
                point_id += 1

        # Upsert to Qdrant
        client.upsert(collection_name=COLLECTION, points=points)
        total_chunks += len(points)

        # Mark as embedded in SQLite
        conn.execute(
            "UPDATE documents SET embedded = 1 WHERE id = ?", (doc["id"],)
        )
        conn.commit()

    conn.close()

    log.info("─" * 50)
    log.info(f"Done. {len(docs)} docs → {total_chunks} chunks stored in Qdrant")
    log.info(f"Vector store: {QDRANT_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Embed documents into Qdrant")
    parser.add_argument("--reset", action="store_true", help="Wipe and re-embed all documents")
    args = parser.parse_args()
    run(reset=args.reset)
