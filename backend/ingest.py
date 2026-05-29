import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import httpx

from config import (
    AUDIO_EXTENSIONS,
    CHARS_PER_TOKEN,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    EMBED_MODEL,
    MIN_FILE_SIZE_BYTES,
    OLLAMA_BASE_URL,
    SUPPORTED_EXTENSIONS,
)

logger = logging.getLogger(__name__)


@dataclass
class IngestResult:
    path: Path
    chunk_count: int
    elapsed_seconds: float
    skipped: bool = False
    error: str | None = None


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _chunk_text(text: str) -> list[str]:
    chunk_chars = CHUNK_SIZE * CHARS_PER_TOKEN
    overlap_chars = CHUNK_OVERLAP * CHARS_PER_TOKEN
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_chars
        chunks.append(text[start:end].strip())
        start += chunk_chars - overlap_chars
    return [c for c in chunks if c]


def _extract_pdf(path: Path) -> list[tuple[str, int]]:
    """Returns list of (text, page_number) tuples."""
    import fitz  # type: ignore

    pages: list[tuple[str, int]] = []
    with fitz.open(str(path)) as doc:
        for i, page in enumerate(doc):
            text = page.get_text()
            if text.strip():
                pages.append((text, i + 1))
    return pages


def _extract_docx(path: Path) -> str:
    from docx import Document  # type: ignore

    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


async def _embed(texts: list[str]) -> list[list[float]]:
    async with httpx.AsyncClient(timeout=120.0) as client:
        embeddings: list[list[float]] = []
        for text in texts:
            resp = await client.post(
                f"{OLLAMA_BASE_URL}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": text},
            )
            resp.raise_for_status()
            embeddings.append(resp.json()["embedding"])
        return embeddings


async def ingest_file(path: Path, collection) -> IngestResult:
    import time

    start = time.perf_counter()

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return IngestResult(path=path, chunk_count=0, elapsed_seconds=0, skipped=True, error="unsupported type")

    if path.stat().st_size < MIN_FILE_SIZE_BYTES:
        return IngestResult(path=path, chunk_count=0, elapsed_seconds=0, skipped=True, error="file too small")

    file_hash = _hash_file(path)

    # check if already indexed with same hash
    existing = collection.get(where={"source_path": str(path)}, limit=1)
    if existing["ids"]:
        meta = existing["metadatas"][0]
        if meta.get("file_hash") == file_hash:
            return IngestResult(path=path, chunk_count=0, elapsed_seconds=0, skipped=True)
        # hash changed — delete old chunks before re-ingesting
        collection.delete(where={"source_path": str(path)})

    ext = path.suffix.lower()
    file_type = ext.lstrip(".")
    ingested_at = datetime.now(timezone.utc).isoformat()

    try:
        if ext == ".pdf":
            pages = await asyncio.get_event_loop().run_in_executor(None, _extract_pdf, path)
            all_chunks: list[tuple[str, int, int]] = []  # (text, page, chunk_index)
            for page_text, page_num in pages:
                for ci, chunk in enumerate(_chunk_text(page_text)):
                    all_chunks.append((chunk, page_num, ci))

        elif ext in {".md", ".txt"}:
            text = path.read_text(errors="replace")
            all_chunks = [(chunk, 1, ci) for ci, chunk in enumerate(_chunk_text(text))]

        elif ext == ".docx":
            text = await asyncio.get_event_loop().run_in_executor(None, _extract_docx, path)
            all_chunks = [(chunk, 1, ci) for ci, chunk in enumerate(_chunk_text(text))]

        elif ext in AUDIO_EXTENSIONS:
            from transcribe import transcribe_file

            text = await transcribe_file(path)
            all_chunks = [(chunk, 1, ci) for ci, chunk in enumerate(_chunk_text(text))]

        else:
            return IngestResult(path=path, chunk_count=0, elapsed_seconds=0, skipped=True, error="unsupported type")

    except Exception as e:
        logger.exception("Extraction failed for %s", path)
        elapsed = time.perf_counter() - start
        return IngestResult(path=path, chunk_count=0, elapsed_seconds=elapsed, error=str(e))

    if not all_chunks:
        elapsed = time.perf_counter() - start
        return IngestResult(path=path, chunk_count=0, elapsed_seconds=elapsed, skipped=True, error="no text extracted")

    texts = [c[0] for c in all_chunks]
    try:
        embeddings = await _embed(texts)
    except Exception as e:
        logger.exception("Embedding failed for %s", path)
        elapsed = time.perf_counter() - start
        return IngestResult(path=path, chunk_count=0, elapsed_seconds=elapsed, error=str(e))

    ids = [f"{file_hash}_{i}" for i in range(len(all_chunks))]
    metadatas = [
        {
            "source_path": str(path),
            "page_number": chunk[1],
            "chunk_index": chunk[2],
            "file_type": file_type,
            "ingested_at": ingested_at,
            "file_hash": file_hash,
        }
        for chunk in all_chunks
    ]

    collection.add(ids=ids, embeddings=embeddings, documents=texts, metadatas=metadatas)

    elapsed = time.perf_counter() - start
    return IngestResult(path=path, chunk_count=len(all_chunks), elapsed_seconds=elapsed)


async def ingest_folder(folder: Path, collection) -> list[IngestResult]:
    results: list[IngestResult] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        result = await ingest_file(path, collection)
        results.append(result)
    return results
