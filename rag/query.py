"""
query.py
--------
Phase 3: RAG query engine.
Embeds a question, retrieves the most relevant chunks from Qdrant,
and sends them to Claude to generate a grounded, cited answer.

Run: py -3.11 rag/query.py "What did the auditor find about DCFS?"
     py -3.11 rag/query.py "What is Illinois pension debt?"
"""

import sys
import argparse
import logging
from pathlib import Path

import anthropic
from fastembed import TextEmbedding
from qdrant_client import QdrantClient

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.WARNING,   # quiet by default — only show answer
    format="%(asctime)s  %(levelname)-8s  %(message)s",
)
log = logging.getLogger(__name__)

# ── Paths & config ─────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent.parent
QDRANT_PATH = BASE_DIR / "data" / "qdrant"

COLLECTION   = "illinois_docs"
MODEL_NAME   = "BAAI/bge-small-en-v1.5"
TOP_K        = 8      # number of chunks to retrieve
CLAUDE_MODEL = "claude-sonnet-4-5"

# ── Load models (cached after first call) ──────────────────────────────────────
_embed_model = None
_qdrant      = None

def get_embed_model():
    global _embed_model
    if _embed_model is None:
        _embed_model = TextEmbedding(model_name=MODEL_NAME)
    return _embed_model

def get_qdrant():
    global _qdrant
    if _qdrant is None:
        _qdrant = QdrantClient(path=str(QDRANT_PATH))
    return _qdrant


# ── Core RAG function ──────────────────────────────────────────────────────────

def query(question: str, top_k: int = TOP_K, verbose: bool = False) -> dict:
    """
    Run a RAG query against the Illinois government document corpus.

    Returns a dict with:
        answer    - Claude's grounded response
        sources   - list of source dicts (title, agency, url, chunk_text)
        question  - the original question
    """
    # 1. Embed the question
    model = get_embed_model()
    question_vector = list(model.embed([question]))[0].tolist()

    # 2. Retrieve top-k most relevant chunks
    client = get_qdrant()
    response = client.query_points(
        collection_name=COLLECTION,
        query=question_vector,
        limit=top_k,
        with_payload=True,
    )
    results = response.points

    if not results:
        return {
            "answer":   "No relevant documents found in the corpus for this question.",
            "sources":  [],
            "question": question,
        }

    if verbose:
        print(f"\n--- Retrieved {len(results)} chunks ---")
        for r in results:
            print(f"  [{r.score:.3f}] {r.payload['agency']} — {r.payload['title'][:60]}")

    # 3. Build context from retrieved chunks
    context_parts = []
    sources = []
    seen_docs = set()

    for i, result in enumerate(results):
        p = result.payload
        context_parts.append(
            f"[Source {i+1}] {p['agency']} — {p['title']}\n"
            f"URL: {p['url']}\n"
            f"{p['text']}\n"
        )
        # Deduplicate sources by URL
        if p["url"] not in seen_docs:
            sources.append({
                "title":      p["title"],
                "agency":     p["agency"],
                "url":        p["url"],
                "chunk_text": p["text"][:300] + "...",
                "score":      round(result.score, 3),
            })
            seen_docs.add(p["url"])

    context = "\n---\n".join(context_parts)

    # 4. Send to Claude
    claude = anthropic.Anthropic()

    system_prompt = """You are an expert analyst of Illinois state and Chicago city government documents.
You answer questions strictly based on the provided source documents.

Rules:
- Only use information from the provided sources. Do not use outside knowledge.
- Cite sources by referencing [Source N] inline when you use their information.
- If the sources don't contain enough information to answer, say so clearly.
- Be specific — include numbers, dates, agency names, and findings when available.
- Keep answers clear and concise. Use bullet points for lists of findings."""

    user_message = f"""Based on the following Illinois government documents, please answer this question:

QUESTION: {question}

SOURCES:
{context}

Please provide a thorough answer based only on the sources above, citing [Source N] where relevant."""

    response = claude.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        messages=[{"role": "user", "content": user_message}],
        system=system_prompt,
    )

    answer = response.content[0].text

    return {
        "answer":   answer,
        "sources":  sources,
        "question": question,
    }


def print_result(result: dict) -> None:
    """Pretty-print a query result to the terminal."""
    print("\n" + "═" * 70)
    print(f"Q: {result['question']}")
    print("═" * 70)
    print(result["answer"])
    print("\n" + "─" * 70)
    print("SOURCES:")
    for s in result["sources"]:
        print(f"  • {s['agency']} — {s['title']}")
        print(f"    {s['url']}")
    print("─" * 70 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Query Illinois government documents")
    parser.add_argument("question", nargs="?", help="Question to ask")
    parser.add_argument("--top-k", type=int, default=TOP_K, help="Number of chunks to retrieve")
    parser.add_argument("--verbose", action="store_true", help="Show retrieved chunks")
    args = parser.parse_args()

    if not args.question:
        print("Usage: py -3.11 rag/query.py \"Your question here\"")
        print("\nExample questions:")
        print("  py -3.11 rag/query.py \"What did the Chicago IG find about CPD?\"")
        print("  py -3.11 rag/query.py \"What is the state of Illinois pension debt?\"")
        print("  py -3.11 rag/query.py \"What PPP fraud cases did OEIG investigate?\"")
        sys.exit(0)

    result = query(args.question, top_k=args.top_k, verbose=args.verbose)
    print_result(result)
