#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG_DIR="$REPO_DIR/logs"
LOG_FILE="$LOG_DIR/update.log"
LOCK_FILE="/tmp/price-tracker-update.lock"
mkdir -p "$LOG_DIR"

# Wait up to 300s if fast-sync is currently processing newly requested products
exec 200>"$LOCK_FILE"
if ! flock -w 300 200; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] Another update held the lock for >300s; exiting." >> "$LOG_FILE"
  exit 0
fi

# Keep only the latest 2000 lines of update.log to prevent unbounded disk growth
if [ -f "$LOG_FILE" ] && [ "$(wc -l < "$LOG_FILE")" -gt 2000 ]; then
  tail -n 2000 "$LOG_FILE" > "${LOG_FILE}.tmp" && mv "${LOG_FILE}.tmp" "$LOG_FILE"
fi

timestamp() {
  date '+%Y-%m-%d %H:%M:%S'
}

{
  echo "========================================"
  echo "[$(timestamp)] Starting price-tracker sync & update"
  cd "$REPO_DIR"

  git pull --rebase --autostash origin main
  if ! "$REPO_DIR/.venv/bin/python" crawler/sync_requests.py; then
    echo "[$(timestamp)] Warning: sync_requests.py failed; continuing with price update."
  fi
  "$REPO_DIR/.venv/bin/python" crawler/update.py

  if ! git diff --quiet -- crawler/tracked_products.json docs/data/products.json; then
    git add crawler/tracked_products.json docs/data/products.json
    git commit -m "chore: auto update prices ($(date '+%Y-%m-%d %H:%M'))"
    git push origin main
    echo "[$(timestamp)] Pushed updates to GitHub."
  else
    echo "[$(timestamp)] No changes detected; skipping push."
  fi
} >> "$LOG_FILE" 2>&1
