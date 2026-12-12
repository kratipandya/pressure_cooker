#!/usr/bin/env bash
# Checks that everything the app needs is in place. Changes nothing.
set -uo pipefail
. "$(dirname "$0")/common.sh"
problems=0
ok() { echo "✓ $1"; }
missing() {
  echo "✗ $1"
  problems=$((problems + 1))
}

for tool in uv node npm ollama tesseract; do
  if command -v "$tool" >/dev/null; then ok "$tool"; else missing "$tool isn't installed"; fi
done

if [ -f .env ]; then ok ".env"; else missing ".env is missing: run 'make setup'"; fi
for path in data/raw/books data/raw/tracker data/profile/profile.yaml; do
  if [ -e "$path" ]; then ok "$path"; else missing "$path is missing"; fi
done

if responds "$OLLAMA_BASE_URL/api/version"; then
  ok "Ollama is running"
  for model in "$CHAT_MODEL" "$EMBED_MODEL"; do
    if OLLAMA_HOST="$OLLAMA_BASE_URL" ollama show "$model" >/dev/null 2>&1; then
      ok "model $model"
    else
      missing "model $model: run 'ollama pull $model'"
    fi
  done
else
  echo "- Ollama isn't running, so models weren't checked. Run 'make start' first."
fi

echo
if [ "$problems" -eq 0 ]; then echo "All good."; else
  echo "$problems thing(s) to fix."
  exit 1
fi
