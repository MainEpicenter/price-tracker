#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG_DIR="$REPO_DIR/logs"
LOG_FILE="$LOG_DIR/fast_sync.log"
LOCK_FILE="/tmp/price-tracker-update.lock"
mkdir -p "$LOG_DIR"

# Share the exact same lock as run_pi_update.sh; skip immediately if full update is running
exec 200>"$LOCK_FILE"
if ! flock -n 200; then
  exit 0
fi

# Keep fast_sync.log compact (latest 500 lines)
if [ -f "$LOG_FILE" ] && [ "$(wc -l < "$LOG_FILE")" -gt 500 ]; then
  tail -n 500 "$LOG_FILE" > "${LOG_FILE}.tmp" && mv "${LOG_FILE}.tmp" "$LOG_FILE"
fi

timestamp() {
  date '+%Y-%m-%d %H:%M:%S'
}

cd "$REPO_DIR"

# Read-only check for pending user requests (exits in <1s without touching git or files)
CHECK_RC=0
CHECK_OUT=$("$REPO_DIR/.venv/bin/python" crawler/sync_requests.py --check-only 2>&1) || CHECK_RC=$?
if [ "$CHECK_RC" -eq 2 ]; then
  exit 0
elif [ "$CHECK_RC" -ne 0 ]; then
  echo "[$(timestamp)] sync_requests.py --check-only failed (rc=$CHECK_RC): $CHECK_OUT" >> "$LOG_FILE"
  exit 0
fi

{
  echo "========================================"
  echo "[$(timestamp)] Pending product request(s) detected; pulling latest main before syncing"
  git pull --rebase --autostash origin main
  "$REPO_DIR/.venv/bin/python" crawler/sync_requests.py

  if ! git diff --quiet -- crawler/tracked_products.json; then
    "$REPO_DIR/.venv/bin/python" crawler/update.py --only-new
  fi

  if ! git diff --quiet -- crawler/tracked_products.json docs/data/products.json; then
    git add crawler/tracked_products.json docs/data/products.json
    git commit -m "feat: fast-add requested products ($(date '+%Y-%m-%d %H:%M'))"
    git push origin main
    echo "[$(timestamp)] Fast-sync pushed new product(s) to GitHub."
  fi
} >> "$LOG_FILE" 2>&1
