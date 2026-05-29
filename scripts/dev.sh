#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VENV="$ROOT/.venv"
VENV_PY="$VENV/bin/python"

# verify Ollama
./scripts/check_ollama.sh

# create venv if missing
if [ ! -f "$VENV_PY" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv "$VENV"
fi

# install Python deps if needed
if ! "$VENV_PY" -c "import fastapi" 2>/dev/null; then
  echo "Installing Python dependencies..."
  "$VENV/bin/pip" install -q -r backend/requirements.txt
fi

# start backend with venv python
echo "Starting FastAPI backend on http://localhost:8000 ..."
(cd backend && "$VENV_PY" -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

# wait for backend (max 15s)
echo "Waiting for backend..."
for i in $(seq 1 30); do
  if curl -s http://localhost:8000/status > /dev/null 2>&1; then
    echo "✓ Backend ready."
    break
  fi
  sleep 0.5
done

# start Tauri dev window
echo "Starting Tauri dev window..."
export PATH="$HOME/.cargo/bin:$PATH"
cd frontend && npm run tauri dev

# cleanup on exit
kill $BACKEND_PID 2>/dev/null || true
