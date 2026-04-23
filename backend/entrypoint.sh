#!/bin/sh
set -e

OLLAMA_URL="${OLLAMA_BASE_URL:-http://ollama:11434}"

# ── Wait for Ollama ────────────────────────────────────────────────────────────
echo "[entrypoint] Waiting for Ollama at ${OLLAMA_URL}..."
until curl -sf "${OLLAMA_URL}/api/tags" > /dev/null 2>&1; do
  echo "[entrypoint]   not ready yet, retrying in 3s..."
  sleep 3
done
echo "[entrypoint] Ollama is ready."

# ── Pull model pool ────────────────────────────────────────────────────────────
# MODEL_POOL is a comma-separated list, e.g. "llama3.2:3b,gemma3:1b,phi3.5:3.8b"
# Already-downloaded models are skipped by Ollama automatically.
if [ -n "${MODEL_POOL}" ]; then
  echo "[entrypoint] Pulling model pool: ${MODEL_POOL}"
  echo "${MODEL_POOL}" | tr ',' '\n' | while IFS= read -r model; do
    model=$(echo "$model" | tr -d ' \r')
    [ -z "$model" ] && continue
    echo "[entrypoint] >>> ${model}"
    if curl -sf --max-time 600 \
        -H "Content-Type: application/json" \
        -d "{\"name\": \"${model}\", \"stream\": false}" \
        "${OLLAMA_URL}/api/pull" > /dev/null; then
      echo "[entrypoint]     ${model}: OK"
    else
      echo "[entrypoint]     ${model}: pull failed (non-fatal, continuing)"
    fi
  done
  echo "[entrypoint] Model pool ready."
fi

# ── Start backend ──────────────────────────────────────────────────────────────
echo "[entrypoint] Starting uvicorn on 0.0.0.0:8000..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
