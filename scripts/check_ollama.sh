#!/usr/bin/env bash
set -euo pipefail

if ! curl -s --max-time 3 http://localhost:11434/ > /dev/null 2>&1; then
  echo "❌ Ollama is not running."
  echo "   Start it with: ollama serve"
  echo "   Or open the Ollama app from your Applications folder."
  exit 1
fi
echo "✓ Ollama is running."
