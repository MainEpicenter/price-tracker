"""
라즈베리파이 / 로컬에서 Google Apps Script의 pending 상품 추가 요청을 가져와
crawler/tracked_products.json에 자동 반영하는 스크립트 (모드 A: 완전 자동).

사용 예시:
  python crawler/sync_requests.py --run-update
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
TRACKED_PATH = BASE_DIR / "crawler" / "tracked_products.json"
ENV_PATH = BASE_DIR / ".env"


def load_env_file() -> Dict[str, str]:
    env = dict(os.environ)
    if ENV_PATH.exists():
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def call_apps_script(base_url: str, params: Dict[str, str]) -> dict:
    # Prefer POST JSON body so APPS_SCRIPT_SECRET is never exposed in URL query logs
    body = json.dumps(params).encode("utf-8")
    post_req = urllib.request.Request(
        base_url,
        data=body,
        headers={
            "User-Agent": "price-tracker-sync/1.0",
            "Content-Type": "text/plain;charset=utf-8",
        },
        method="POST",
    )
    with urllib.request.urlopen(post_req, timeout=20) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    # Graceful fallback to legacy GET if Apps Script web app has not been redeployed yet
    if not result.get("ok") and "지원하는 상품 URL이 아닙니다" in str(result.get("error") or ""):
        qs = urllib.parse.urlencode(params)
        get_req = urllib.request.Request(f"{base_url}?{qs}", headers={"User-Agent": "price-tracker-sync/1.0"})
        with urllib.request.urlopen(get_req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    return result


def main():
    parser = argparse.ArgumentParser(description="Sync pending product requests from Google Sheets.")
    parser.add_argument("--max-add", type=int, default=10, help="Max new products to add per run (default: 10)")
    parser.add_argument("--run-update", action="store_true", help="Run crawler/update.py after syncing")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Read-only check: exit 0 if pending requests exist, exit 2 if none (no file or sheet changes)",
    )
    args = parser.parse_args()

    env = load_env_file()
    script_url = env.get("APPS_SCRIPT_URL", "").strip()
    secret = env.get("APPS_SCRIPT_SECRET", "").strip()

    if not script_url or not secret:
        print("Error: APPS_SCRIPT_URL and APPS_SCRIPT_SECRET must be set in .env or environment.")
        sys.exit(1)

    print("Fetching pending requests from Google Sheets...")
    res = call_apps_script(script_url, {"action": "list", "key": secret})
    if not res.get("ok"):
        print(f"Apps Script error: {res.get('error')}")
        sys.exit(1)

    pending: List[dict] = res.get("items") or []
    print(f"Found {len(pending)} pending request(s).")

    if args.check_only:
        sys.exit(0 if pending else 2)

    with open(TRACKED_PATH, encoding="utf-8") as f:
        tracked: List[dict] = json.load(f)

    existing_keys = {(item["site"], str(item["productId"])) for item in tracked}
    added_rows: List[str] = []
    duplicate_rows: List[str] = []

    for item in pending[: args.max_add]:
        site = item["site"]
        pid = str(item["productId"])
        url = item["url"]
        row = str(item["row"])

        if (site, pid) in existing_keys:
            print(f"  [skip duplicate] {site}:{pid} (row {row})")
            duplicate_rows.append(row)
            continue

        tracked.append({"site": site, "productId": pid, "url": url})
        existing_keys.add((site, pid))
        added_rows.append(row)
        print(f"  [added] {site}:{pid} -> {url}")

    # Persist tracked_products.json FIRST (atomically) before marking rows done in Google Sheets
    if added_rows:
        tmp_path = TRACKED_PATH.with_suffix(".json.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(tracked, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, TRACKED_PATH)
        print(f"\nAdded {len(added_rows)} new product(s) to {TRACKED_PATH}")
    else:
        print("\nNo new products added.")

    for row in duplicate_rows:
        call_apps_script(
            script_url,
            {"action": "mark", "key": secret, "row": row, "status": "duplicate", "note": "already tracked"},
        )
    for row in added_rows:
        call_apps_script(
            script_url,
            {"action": "mark", "key": secret, "row": row, "status": "done", "note": "added to tracked_products.json"},
        )

    if args.run_update:
        print("\nRunning crawler/update.py...")
        subprocess.run([sys.executable, str(BASE_DIR / "crawler" / "update.py")], check=True)


if __name__ == "__main__":
    main()
