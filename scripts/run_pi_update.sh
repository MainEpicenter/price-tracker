#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$HOME/project/price-tracker"
LOG_DIR="$REPO_DIR/logs"
LOG_FILE="$LOG_DIR/update.log"
mkdir -p "$LOG_DIR"

timestamp() {
  date '+%Y-%m-%d %H:%M:%S'
}

{
  echo "========================================"
  echo "[$(timestamp)] Starting price-tracker sync & update"
  cd "$REPO_DIR"

  git pull --rebase --autostash origin main
  "$REPO_DIR/.venv/bin/python" crawler/sync_requests.py --run-update

  if ! git diff --quiet -- crawler/tracked_products.json docs/data/products.json; then
    git add crawler/tracked_products.json docs/data/products.json
    git commit -m "chore: auto update prices ($(date '+%Y-%m-%d %H:%M'))"
    git push origin main
    echo "[$(timestamp)] Pushed updates to GitHub."
  else
    echo "[$(timestamp)] No changes detected; skipping push."
  fi
} >> "$LOG_FILE" 2>&1
