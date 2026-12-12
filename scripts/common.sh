# Shared by the other scripts. Loads .env and sets defaults.
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
# Homebrew's folder, in case this terminal was opened before it was on the PATH.
export PATH="$PATH:/opt/homebrew/bin"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi
OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
CHAT_MODEL="${CHAT_MODEL:-qwen3.5:9b}"
EMBED_MODEL="${EMBED_MODEL:-nomic-embed-text}"
API_PORT="${API_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
RUN_DIR=".run" # pid files and logs, gitignored

responds() { curl -fsS -m 2 -o /dev/null "$1" 2>/dev/null; }
