# Second Brain — Local AI Assistant

## Project Overview
A fully local, private "second brain" desktop app for macOS.
Indexes files, searches PDFs, summarizes lectures, and answers
questions — all offline, no cloud APIs, no data leaving the machine.

## Hardware
MacBook Pro M5 — use MLX-optimized paths where possible.
Ollama is the LLM runtime (running on localhost:11434).
Unified memory architecture means no VRAM ceiling — models up to ~40GB are viable.

## Project Location
~/Downloads/Projects/second-brain/

## Tech Stack
- Frontend:     Tauri + React (frontend/)
- Backend:      Python 3.11+ + FastAPI (backend/)
- LLM:          Ollama — preferred models: qwen3:35b-a3b or llama3.3:8b
- Embeddings:   nomic-embed-text via Ollama (localhost:11434)
- Vector DB:    ChromaDB — persistent, stored at backend/data/chroma_db/
- PDF parsing:  pymupdf (fitz)
- File watching: watchdog
- Audio transcription: mlx-whisper (Apple Silicon optimized)
- Config:       backend/config.py — all paths and settings live here

## Project Structure
```
second-brain/
├── CLAUDE.md                   # This file — project context for Claude Code
├── README.md
│
├── backend/
│   ├── main.py                 # FastAPI entrypoint, route definitions
│   ├── ingest.py               # Chunking + embedding + ChromaDB storage
│   ├── query.py                # Vector search + Ollama LLM call + streaming
│   ├── watcher.py              # watchdog file system monitor
│   ├── transcribe.py           # mlx-whisper audio → text pipeline
│   ├── config.py               # All paths, model names, settings (no hardcoding elsewhere)
│   ├── requirements.txt
│   └── data/
│       └── chroma_db/          # Persistent vector store — do not delete
│
├── frontend/
│   ├── package.json
│   ├── src/
│   │   ├── App.jsx             # Root component
│   │   ├── Chat.jsx            # Chat interface, streaming response display
│   │   ├── FileManager.jsx     # Watched folders config, indexed file list
│   │   └── components/
│   └── src-tauri/
│       ├── tauri.conf.json
│       └── src/
│           └── main.rs         # Tauri shell — spawns Python backend subprocess
│
└── scripts/
    ├── dev.sh                  # Start backend + frontend in dev mode
    └── check_ollama.sh         # Verify Ollama is running before app launch
```

## API Endpoints (backend/main.py)
```
POST   /ingest          # Ingest a file or folder path into ChromaDB
POST   /query           # Ask a question — returns streaming LLM response
GET    /files           # List all indexed files with metadata
DELETE /files/{id}      # Remove a file from the index
GET    /status          # Health check — confirms Ollama + ChromaDB are reachable
POST   /summarize       # Summarize a specific file or folder
POST   /transcribe      # Transcribe an audio/video file via mlx-whisper
```

## Config (backend/config.py)
All paths must be defined here and imported elsewhere — never hardcode paths in other files.
```python
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR     = PROJECT_ROOT / "backend" / "data"
CHROMA_DIR   = DATA_DIR / "chroma_db"

OLLAMA_BASE_URL   = "http://localhost:11434"
LLM_MODEL         = "qwen3:35b-a3b"       # swap to llama3.3:8b for faster responses
EMBED_MODEL       = "nomic-embed-text"

CHUNK_SIZE        = 512    # tokens
CHUNK_OVERLAP     = 50     # tokens

DEFAULT_WATCHED_FOLDERS = [
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home() / "Desktop",
]
```

## Coding Conventions
- Python: type hints on all functions, async FastAPI routes throughout
- All file paths use pathlib.Path — never os.path or raw strings
- Streaming responses preferred over blocking for all LLM calls
- ChromaDB collection name: "second_brain" (single persistent collection)
- Chunk metadata must include: source_path, page_number, chunk_index, file_type, ingested_at
- Error handling: never silently swallow exceptions — log and surface to API response
- Frontend: functional React components only, no class components

## Key Decisions & Rationale
- Tauri over Electron: lower memory footprint, better macOS native integration, Rust shell
- ChromaDB over LanceDB/Qdrant: simpler local setup, no separate server process needed
- nomic-embed-text over sentence-transformers: runs via Ollama, consistent with LLM runtime
- FastAPI over Flask: async support required for streaming LLM responses
- mlx-whisper over openai-whisper: Apple Silicon optimized, significantly faster on M-series
- pymupdf over pdfplumber: faster, better layout handling for complex PDFs
- Ollama 0.19+: now MLX-backed on Apple Silicon — ensure this version or later is installed

## Runtime Architecture
```
User clicks app icon
  → Tauri shell launches (src-tauri/main.rs)
  → Tauri spawns Python FastAPI backend as subprocess (localhost:8000)
  → Tauri checks Ollama is running (localhost:11434) — prompts user if not
  → React UI loads inside Tauri window
  → UI communicates with backend via fetch() to localhost:8000
  → Backend communicates with Ollama via HTTP to localhost:11434
  → ChromaDB reads/writes from backend/data/chroma_db/ (local files)
  → All traffic is local — no internet required after initial model download
```

## File Ingestion Pipeline (backend/ingest.py)
```
File path received (via API or file watcher)
  → Detect file type (.pdf, .md, .txt, .mp3, .mp4, etc.)
  → If audio/video → transcribe.py → plain text
  → If PDF → pymupdf → extract text + page numbers
  → Split into chunks (512 tokens, 50 overlap)
  → Embed each chunk via nomic-embed-text (Ollama)
  → Store in ChromaDB with metadata
  → Return ingestion summary (chunk count, file size, time taken)
```

## Query Pipeline (backend/query.py)
```
User question received
  → Embed question via nomic-embed-text
  → Similarity search ChromaDB → top 5 chunks
  → Build prompt: system instructions + retrieved chunks + question
  → Stream response from Ollama LLM
  → Include source citations (filename, page) in response metadata
```

## File Watcher (backend/watcher.py)
- Uses watchdog to monitor configured folders
- Triggers ingest pipeline on: file created, file modified
- Skips: hidden files, already-indexed unchanged files (check hash), files under 1KB
- Watched folders are user-configurable via the UI and persisted in a local JSON settings file
- Project folder itself (~/Downloads/Projects/second-brain/) is excluded from watching

## Build & Distribution
```bash
# Dev mode
cd ~/Downloads/Projects/second-brain
./scripts/dev.sh          # starts FastAPI backend + Tauri dev window

# Production build — creates a native .app bundle
cd frontend
npm run tauri build       # outputs to frontend/src-tauri/target/release/bundle/macos/
```
Python backend is bundled into the .app using PyInstaller — end users do not need Python installed.
Ollama must be installed separately (user installs once from ollama.com).

## Current Build Status
- [ ] Project folder scaffolded
- [ ] config.py written
- [ ] Ollama connection verified (GET /status)
- [ ] backend/ingest.py — PDF chunking + ChromaDB storage working
- [ ] backend/query.py — vector search + streaming LLM response working
- [ ] backend/watcher.py — file system watcher running
- [ ] backend/transcribe.py — audio transcription working
- [ ] FastAPI all endpoints live and tested
- [ ] Tauri shell scaffolded
- [ ] Tauri spawning Python backend subprocess on launch
- [ ] React UI — Chat.jsx connected to /query endpoint
- [ ] React UI — FileManager.jsx connected to /files and /ingest endpoints
- [ ] End-to-end test: drop PDF → ask question → get sourced answer
- [ ] Production build (.app bundle)

## Where to Start
Build in this order:
1. backend/config.py — establish all paths and settings first
2. backend/ingest.py — get a single PDF chunked, embedded, stored in ChromaDB
3. backend/query.py — query ChromaDB, get a streamed answer from Ollama
4. backend/main.py — wrap ingest + query in FastAPI endpoints
5. backend/watcher.py — add file watching on top of working ingest
6. frontend Tauri shell — scaffold window, get it launching the Python backend
7. frontend React UI — connect Chat and FileManager to the live API
