import json
import logging
from pathlib import Path
from typing import AsyncGenerator

import httpx

from config import EMBED_MODEL, LLM_MODEL, OLLAMA_BASE_URL, TOP_K_RESULTS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_WITH_DOCS = """You are a personal knowledge assistant. You answer questions based on the user's indexed documents.
Always cite your sources by referring to the document name and page number when available.
If the retrieved context doesn't contain enough information to answer confidently, say so honestly.
Be concise and precise."""

SYSTEM_PROMPT_GENERAL = """You are a helpful, knowledgeable assistant. Answer the user's question directly and accurately.
Be concise and precise."""


async def _embed_query(question: str) -> list[float]:
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            f"{OLLAMA_BASE_URL}/api/embeddings",
            json={"model": EMBED_MODEL, "prompt": question},
        )
        resp.raise_for_status()
        return resp.json()["embedding"]


def _build_context(documents: list[str], metadatas: list[dict]) -> tuple[str, list[dict]]:
    """Returns (context_text, sources_list)."""
    context_parts: list[str] = []
    sources: list[dict] = []
    seen: set[tuple[str, int]] = set()

    for doc, meta in zip(documents, metadatas):
        source_path = Path(meta.get("source_path", "unknown"))
        page = meta.get("page_number", 1)
        context_parts.append(f"[Source: {source_path.name}, page {page}]\n{doc}")

        key = (str(source_path), page)
        if key not in seen:
            seen.add(key)
            sources.append(
                {
                    "filename": source_path.name,
                    "full_path": str(source_path),
                    "page_number": page,
                    "chunk_index": meta.get("chunk_index", 0),
                }
            )

    return "\n\n---\n\n".join(context_parts), sources


async def stream_query(question: str, collection, search_files: bool = True) -> AsyncGenerator[str, None]:
    sources: list[dict] = []

    if search_files:
        try:
            query_embedding = await _embed_query(question)
        except Exception as e:
            logger.exception("Embedding failed")
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
            return

        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=TOP_K_RESULTS,
            include=["documents", "metadatas"],
        )

        documents: list[str] = results["documents"][0] if results["documents"] else []
        metadatas: list[dict] = results["metadatas"][0] if results["metadatas"] else []
        context, sources = _build_context(documents, metadatas)

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_WITH_DOCS},
            {
                "role": "user",
                "content": f"Context from your documents:\n\n{context}\n\nQuestion: {question}",
            },
        ]
    else:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_GENERAL},
            {"role": "user", "content": question},
        ]

    async with httpx.AsyncClient(timeout=300.0) as client:
        async with client.stream(
            "POST",
            f"{OLLAMA_BASE_URL}/api/chat",
            json={"model": LLM_MODEL, "messages": messages, "stream": True},
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue

                content = chunk.get("message", {}).get("content", "")
                if content:
                    yield f"data: {json.dumps({'type': 'token', 'content': content})}\n\n"

                if chunk.get("done"):
                    break

    yield f"data: {json.dumps({'type': 'sources', 'sources': sources})}\n\n"
    yield "data: [DONE]\n\n"
