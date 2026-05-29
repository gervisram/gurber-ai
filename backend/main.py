from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import chromadb
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import chat_history as ch
from config import (
    CHAT_DB_PATH,
    CHROMA_COLLECTION,
    CHROMA_DIR,
    DEFAULT_WATCHED_FOLDERS,
    LLM_MODEL,
    OLLAMA_BASE_URL,
    SETTINGS_PATH,
)
from ingest import ingest_file, ingest_folder
from query import stream_query
from watcher import watcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Second Brain")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── global state ──────────────────────────────────────────────────────────────
_chroma_client: chromadb.PersistentClient | None = None
_collection = None


def get_collection():
    if _collection is None:
        raise HTTPException(status_code=503, detail="ChromaDB not initialized")
    return _collection


def _load_settings() -> dict:
    if SETTINGS_PATH.exists():
        return json.loads(SETTINGS_PATH.read_text())
    return {"watched_folders": [str(f) for f in DEFAULT_WATCHED_FOLDERS]}


def _save_settings(data: dict) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, indent=2))


# ── lifecycle ─────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup() -> None:
    global _chroma_client, _collection

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    _chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    _collection = _chroma_client.get_or_create_collection(CHROMA_COLLECTION)
    logger.info("ChromaDB ready — collection '%s'", CHROMA_COLLECTION)

    ch.init_db(CHAT_DB_PATH)
    logger.info("SQLite chat history ready at %s", CHAT_DB_PATH)

    settings = _load_settings()
    folders = [Path(f).expanduser().resolve() for f in settings.get("watched_folders", [])]
    loop = asyncio.get_event_loop()
    watcher.start(folders, _collection, loop)


@app.on_event("shutdown")
async def shutdown() -> None:
    watcher.stop()


# ── status ────────────────────────────────────────────────────────────────────
@app.get("/status")
async def status():
    ollama_ok = False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            ollama_ok = resp.status_code == 200
    except Exception:
        pass

    chromadb_ok = _collection is not None
    doc_count = _collection.count() if chromadb_ok else 0

    return {
        "ollama": ollama_ok,
        "chromadb": chromadb_ok,
        "model": LLM_MODEL,
        "document_chunks": doc_count,
    }


# ── ingest ────────────────────────────────────────────────────────────────────
class IngestRequest(BaseModel):
    path: str


@app.post("/ingest")
async def ingest(req: IngestRequest):
    col = get_collection()
    target = Path(req.path).expanduser().resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Path not found: {target}")

    if target.is_dir():
        results = await ingest_folder(target, col)
    else:
        results = [await ingest_file(target, col)]

    return [
        {
            "path": str(r.path),
            "chunk_count": r.chunk_count,
            "elapsed_seconds": round(r.elapsed_seconds, 2),
            "skipped": r.skipped,
            "error": r.error,
        }
        for r in results
    ]


# ── files ─────────────────────────────────────────────────────────────────────
@app.get("/files")
async def list_files():
    col = get_collection()
    results = col.get(include=["metadatas"])
    seen: dict[str, dict] = {}
    for meta in results["metadatas"]:
        path = meta.get("source_path", "")
        if path not in seen:
            seen[path] = {
                "source_path": path,
                "file_type": meta.get("file_type", ""),
                "ingested_at": meta.get("ingested_at", ""),
                "chunk_count": 0,
            }
        seen[path]["chunk_count"] += 1
    return list(seen.values())


@app.delete("/files/{file_id:path}")
async def delete_file(file_id: str):
    col = get_collection()
    # file_id is the source_path
    col.delete(where={"source_path": file_id})
    return {"deleted": file_id}


# ── query ─────────────────────────────────────────────────────────────────────
class QueryRequest(BaseModel):
    question: str
    conversation_id: str | None = None
    search_files: bool = True


@app.post("/query")
async def query(req: QueryRequest):
    col = get_collection()

    conv_id = req.conversation_id
    if conv_id:
        # save the user message
        ch.save_message(CHAT_DB_PATH, conv_id, "user", req.question)

    accumulated: list[str] = []
    accumulated_sources: list[dict] = []

    async def _stream():
        async for event in stream_query(req.question, col, search_files=req.search_files):
            yield event
            # parse to accumulate for DB save
            if event.startswith("data: ") and not event.startswith("data: [DONE]"):
                try:
                    data = json.loads(event[6:])
                    if data.get("type") == "token":
                        accumulated.append(data["content"])
                    elif data.get("type") == "sources":
                        accumulated_sources.extend(data["sources"])
                except Exception:
                    pass
        # persist assistant message after stream completes
        if conv_id and accumulated:
            full_content = "".join(accumulated)
            ch.save_message(CHAT_DB_PATH, conv_id, "assistant", full_content, accumulated_sources)

    return StreamingResponse(_stream(), media_type="text/event-stream")


# ── summarize ─────────────────────────────────────────────────────────────────
class SummarizeRequest(BaseModel):
    path: str


@app.post("/summarize")
async def summarize(req: SummarizeRequest):
    col = get_collection()
    target = Path(req.path).expanduser().resolve()

    async def _stream():
        question = f"Please provide a comprehensive summary of the document: {target.name}"
        async for event in stream_query(question, col):
            yield event

    return StreamingResponse(_stream(), media_type="text/event-stream")


# ── transcribe ────────────────────────────────────────────────────────────────
class TranscribeRequest(BaseModel):
    path: str


@app.post("/transcribe")
async def transcribe(req: TranscribeRequest):
    from transcribe import transcribe_file

    target = Path(req.path).expanduser().resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"File not found: {target}")
    text = await transcribe_file(target)
    return {"path": str(target), "transcript": text}


# ── conversations ─────────────────────────────────────────────────────────────
class ConversationCreate(BaseModel):
    title: str = "New Chat"


@app.get("/conversations")
async def list_conversations():
    convs = ch.list_conversations(CHAT_DB_PATH)
    return [{"id": c.id, "title": c.title, "created_at": c.created_at, "message_count": c.message_count} for c in convs]


@app.post("/conversations")
async def create_conversation(req: ConversationCreate):
    cid = ch.create_conversation(CHAT_DB_PATH, req.title)
    return {"id": cid, "title": req.title}


@app.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str):
    messages = ch.get_messages(CHAT_DB_PATH, conversation_id)
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "sources": m.sources,
            "created_at": m.created_at,
        }
        for m in messages
    ]


@app.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str):
    ch.delete_conversation(CHAT_DB_PATH, conversation_id)
    return {"deleted": conversation_id}


class ConversationRename(BaseModel):
    title: str


@app.patch("/conversations/{conversation_id}")
async def rename_conversation(conversation_id: str, req: ConversationRename):
    ch.rename_conversation(CHAT_DB_PATH, conversation_id, req.title)
    return {"id": conversation_id, "title": req.title}


# ── settings ──────────────────────────────────────────────────────────────────
class SettingsUpdate(BaseModel):
    watched_folders: list[str]


@app.get("/settings")
async def get_settings():
    return _load_settings()


@app.post("/settings")
async def update_settings(req: SettingsUpdate):
    data = {"watched_folders": req.watched_folders}
    _save_settings(data)
    folders = [Path(f).expanduser().resolve() for f in req.watched_folders]
    watcher.update_folders(folders)
    return data


# ── entrypoint ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False)
