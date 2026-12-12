#!/usr/bin/env bash
# Stops only what start.sh started.
set -uo pipefail
. "$(dirname "$0")/common.sh"

for name in frontend api ollama; do
  file="$RUN_DIR/$name.pid"
  [ -f "$file" ] || continue
  pid="$(sed -n 1p "$file")"
  started="$(sed -n 2p "$file")"
  # macOS reuses pids, so check the start time before stopping anything.
  if [ -n "$started" ] && [ "$(ps -o lstart= -p "$pid" 2>/dev/null)" = "$started" ]; then
    kill -TERM -- "-$pid" 2>/dev/null
    for _ in $(seq 20); do
      kill -0 -- "-$pid" 2>/dev/null || break
      sleep 0.25
    done
    kill -KILL -- "-$pid" 2>/dev/null
    echo "✓ stopped $name"
  else
    echo "- $name had already stopped"
  fi
  rm -f "$file"
done
