#!/usr/bin/env bash
# Starts Ollama (if it isn't already running), the API and the frontend.
set -euo pipefail
. "$(dirname "$0")/common.sh"
set -m # give each background job its own process group, so stop.sh can stop all of it

if compgen -G "$RUN_DIR/*.pid" >/dev/null; then
  echo "Already started. Run 'make stop' first."
  exit 1
fi
if [ ! -x .venv/bin/uvicorn ] || [ ! -x frontend/node_modules/.bin/vite ]; then
  echo "Dependencies are missing. Run 'make setup' first."
  exit 1
fi
for port in "$API_PORT" "$FRONTEND_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is used by another program. Change it in .env or close that program."
    exit 1
  fi
done
mkdir -p "$RUN_DIR"

if ! .venv/bin/alembic upgrade head >"$RUN_DIR/migrate.log" 2>&1; then
  echo "Couldn't update the database, see $RUN_DIR/migrate.log"
  exit 1
fi
echo "✓ Database"

trap 'echo "Startup failed, see $RUN_DIR/*.log"; scripts/stop.sh' ERR
trap 'scripts/stop.sh; exit 130' INT TERM

# launch <name> <command...>: run in the background, remember the pid and its start time
launch() {
  local name="$1"
  shift
  "$@" >"$RUN_DIR/$name.log" 2>&1 </dev/null &
  local pid=$!
  printf '%s\n%s\n' "$pid" "$(ps -o lstart= -p "$pid")" >"$RUN_DIR/$name.pid"
}

# wait_for <name> <url>: give it up to 30 seconds to answer
wait_for() {
  for _ in $(seq 60); do
    if responds "$2"; then
      echo "✓ $1"
      return 0
    fi
    sleep 0.5
  done
  echo "✗ $1 didn't start"
  return 1
}

if responds "$OLLAMA_BASE_URL/api/version"; then
  echo "✓ Ollama (was already running, so 'make stop' will leave it alone)"
elif command -v ollama >/dev/null; then
  launch ollama env OLLAMA_HOST="$OLLAMA_BASE_URL" ollama serve
  wait_for "Ollama" "$OLLAMA_BASE_URL/api/version"
else
  echo "- Ollama isn't installed. The app will run without it."
fi

launch api .venv/bin/uvicorn pressure_cooker.api.main:app \
  --host 127.0.0.1 --port "$API_PORT" --reload --reload-dir src
wait_for "API" "http://127.0.0.1:$API_PORT/api/health"

launch frontend frontend/node_modules/.bin/vite frontend --config frontend/vite.config.ts
wait_for "Frontend" "http://127.0.0.1:$FRONTEND_PORT/"

echo
echo "Open http://127.0.0.1:$FRONTEND_PORT   (stop with 'make stop')"
