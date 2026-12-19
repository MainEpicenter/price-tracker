import argparse
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from crawler.adapters import get_adapter
from crawler.adapters.product_browser import browser_session

TRACKED_PATH = BASE_DIR / "crawler" / "tracked_products.json"
OUTPUT_PATH = BASE_DIR / "docs" / "data" / "products.json"


def load_existing() -> Tuple[Dict[str, Dict[str, Any]], str]:
    if not OUTPUT_PATH.exists():
        return {}, ""
    with open(OUTPUT_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return {p["id"]: p for p in data.get("products", [])}, str(data.get("generatedAt") or "")


def _compact_promos(promos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "code": pr.get("code", ""),
            "payKindName": pr.get("payKindName", ""),
            "label": pr.get("label", ""),
            "discountAmount": pr.get("discountAmount", 0),
            "minAmount": pr.get("minAmount", 0),
            "endDate": pr.get("endDate", ""),
            "logoUrl": pr.get("logoUrl", ""),
            "conditionText": pr.get("conditionText", ""),
        }
        for pr in (promos or [])
    ]


def _promos_signature(promos: List[Dict[str, Any]]) -> str:
    return json.dumps(_compact_promos(promos), ensure_ascii=False, sort_keys=True)


def _prune_and_compact_history(
    history: List[Dict[str, Any]],
    today_str: str,
    full_days: int = 30,
) -> List[Dict[str, Any]]:
    """Keep full intraday history for recent `full_days` and compact older entries to 1 lowest entry/day (never drop)."""
    if not history:
        return history
    try:
        today_dt = datetime.strptime(today_str, "%Y-%m-%d")
    except ValueError:
        return history

    cutoff_compact = today_dt - timedelta(days=full_days)

    older_by_date: Dict[str, Dict[str, Any]] = {}
    recent: List[Dict[str, Any]] = []

    for entry in history:
        d_str = str(entry.get("date") or "")
        try:
            d_dt = datetime.strptime(d_str, "%Y-%m-%d")
        except ValueError:
            recent.append(entry)
            continue

        if d_dt >= cutoff_compact:
            recent.append(entry)
            continue

        prev_best = older_by_date.get(d_str)
        curr_key = (int(entry.get("couponPrice") or 0), int(entry.get("salePrice") or 0))
        if prev_best is None:
            older_by_date[d_str] = entry
        else:
            prev_key = (int(prev_best.get("couponPrice") or 0), int(prev_best.get("salePrice") or 0))
            if curr_key <= prev_key:
                older_by_date[d_str] = entry

    compacted_older = [older_by_date[d] for d in sorted(older_by_date.keys())]
    return compacted_older + recent


def build_demo_history(snapshot: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Create sample historical snapshots before today so chart UI & date inspector can be previewed."""
    today = datetime.strptime(snapshot["snapshotDate"], "%Y-%m-%d")
    p = snapshot["pricing"]
    promos = snapshot.get("paymentPromotions", [])
    older_promos = [pr for pr in promos if pr.get("payKind") in ("TOSSPAY", "PAYCO")]

    if snapshot["productId"] == "6959457":
        entries = [
            (-14, 159000, 159000, 0, "정상 판매가 (결제 프로모션 일부 운영)", older_promos),
            (-10, 149000, 149000, 0, "겨울 시즌 특가 10,000원 인하 (역대 최저가)", promos),
            (-6, 159000, 151050, 7950, "브랜드 5% 깜짝 쿠폰 발급", promos),
            (-3, 159000, 159000, 0, "쿠폰 종료 · 기본 판매가 복귀", promos),
        ]
    elif snapshot["productId"] == "2782655":
        entries = [
            (-14, 21000, 17850, 3150, "기본 15% 쿠폰 적용", older_promos),
            (-10, 18900, 14900, 4000, "뷰티 페스타 4,000원 장바구니 쿠폰", promos),
            (-6, 17900, 14320, 3580, "주말 20% 쿠폰 할인", promos),
            (-3, 19500, 15600, 3900, "평일 기본 할인 구간", promos),
        ]
    else:
        # Generic realistic demo past entries around current live price
        sale = p["salePrice"]
        normal = p["normalPrice"] or sale
        coupon_dc = p["couponDcPrice"]
        mid = int(round((normal + sale) / 2 / 100) * 100)
        dip = max(1000, int(round(sale * 0.94 / 100) * 100))
        entries = [
            (-14, normal, normal, 0, "정상 판매가 구간 (예시 이력)", promos),
            (-10, mid, max(0, mid - coupon_dc), coupon_dc, "기획전 할인 적용 (예시 이력)", promos),
            (-6, dip, max(0, dip - coupon_dc), coupon_dc, "기간 한정 특가 (예시 이력)", promos),
        ]

    history = []
    for delta_days, s_price, c_price, c_dc, note, hist_promos in entries:
        dt = (today + timedelta(days=delta_days)).strftime("%Y-%m-%d")
        history.append({
            "date": dt,
            "salePrice": s_price,
            "couponPrice": c_price,
            "couponDcPrice": c_dc,
            "couponDiscount": c_dc > 0,
            "isLimitedDc": p["isLimitedDc"],
            "isLimitedCoupon": c_dc == 0 and p["isLimitedCoupon"],
            "isPrePoint": p["isPrePoint"],
            "maxUsePointRate": p["maxUsePointRate"],
            "note": note,
            "paymentPromotions": hist_promos,
            "isDemo": True,
        })

    history.append({
        "date": snapshot["snapshotDate"],
        "salePrice": p["salePrice"],
        "couponPrice": p["couponPrice"],
        "couponDcPrice": p["couponDcPrice"],
        "couponDiscount": p["couponDiscount"],
        "isLimitedDc": p["isLimitedDc"],
        "isLimitedCoupon": p["isLimitedCoupon"],
        "isPrePoint": p["isPrePoint"],
        "maxUsePointRate": p["maxUsePointRate"],
        "note": "오늘 실측 스냅샷",
        "paymentPromotions": promos,
        "isDemo": False,
    })
    return history


def _fetch_site_group(
    site: str,
    indexed_items: List[Tuple[int, Dict[str, Any]]],
    cached_map: Dict[str, str],
) -> List[Tuple[int, Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]]:
    """Fetch all tracked items for a single site sequentially inside its own browser_session."""
    adapter = get_adapter(site)
    results: List[Tuple[int, Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]] = []

    with browser_session():
        for local_idx, (orig_idx, item) in enumerate(indexed_items):
            pid = str(item["productId"])
            url = item["url"]
            cached_path = cached_map.get(pid)

            if local_idx > 0 and not cached_path:
                time.sleep(1.5)

            print(f"[{site}] Fetching {pid} ({'cached' if cached_path else 'live'})...", flush=True)
            try:
                snapshot = adapter.fetch_product(pid, url, cached_html_path=cached_path)
                results.append((orig_idx, item, snapshot, None))
            except Exception as exc:
                results.append((orig_idx, item, None, str(exc)))

    return results


def main():
    parser = argparse.ArgumentParser(description="Update tracked product prices.")
    parser.add_argument("--cached-map", help="JSON string mapping productId to local HTML file path")
    parser.add_argument("--seed-demo-history", action="store_true", help="Seed sample historical dates for chart preview")
    parser.add_argument(
        "--workers",
        type=int,
        default=2,
        help="Max parallel site workers (default: 2; use 1 for sequential mode)",
    )
    parser.add_argument(
        "--only-new",
        action="store_true",
        help="Only crawl products not yet present in docs/data/products.json and preserve existing snapshots",
    )
    args = parser.parse_args()

    cached_map = json.loads(args.cached_map) if args.cached_map else {}
    with open(TRACKED_PATH, encoding="utf-8") as f:
        tracked = json.load(f)

    existing_map, prev_generated_at = load_existing()
    updated_products = []

    site_groups: Dict[str, List[Tuple[int, Dict[str, Any]]]] = defaultdict(list)
    preserved_results: List[Tuple[int, Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]] = []
    for idx, item in enumerate(tracked):
        item_key = f"{item['site']}_{item['productId']}"
        if args.only_new and item_key in existing_map:
            preserved_results.append((idx, item, existing_map[item_key], "__PRESERVED__"))
            continue
        site_groups[item["site"]].append((idx, item))

    if args.only_new and not site_groups:
        print("No new products to crawl (--only-new); skipping update.")
        return

    # Schedule largest site groups first for optimal load balancing across workers
    ordered_groups = sorted(site_groups.items(), key=lambda kv: -len(kv[1]))
    max_workers = max(1, min(args.workers, len(ordered_groups)))

    fetched_results: List[Tuple[int, Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]] = list(preserved_results)
    if max_workers == 1 or len(ordered_groups) <= 1:
        for site, group_items in ordered_groups:
            fetched_results.extend(_fetch_site_group(site, group_items, cached_map))
    else:
        print(f"Running per-site parallel crawl with {max_workers} workers across {len(ordered_groups)} sites...", flush=True)
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(_fetch_site_group, site, group_items, cached_map): (site, group_items)
                for site, group_items in ordered_groups
            }
            for fut in as_completed(futures):
                site, group_items = futures[fut]
                try:
                    fetched_results.extend(fut.result())
                except Exception as exc:
                    print(f"  ! Worker crashed for site '{site}' ({exc}); preserving previous snapshots", flush=True)
                    for orig_idx, item in group_items:
                        fetched_results.append((orig_idx, item, None, f"worker crash: {exc}"))

    fetched_results.sort(key=lambda row: row[0])

    for _orig_idx, item, snapshot, error_msg in fetched_results:
        if error_msg == "__PRESERVED__" and snapshot is not None:
            updated_products.append(snapshot)
            continue
        site = item["site"]
        pid = str(item["productId"])
        if error_msg is not None or snapshot is None:
            prev = existing_map.get(f"{site}_{pid}")
            if prev:
                print(f"  ! Failed ({error_msg}); keeping previous snapshot for {site}_{pid}")
                updated_products.append(prev)
                continue
            print(f"  ! Failed ({error_msg}); skipping new product {site}_{pid} for now")
            continue

        now_dt = datetime.now()
        time_str = now_dt.strftime("%H:%M")
        slot_str = "오전" if now_dt.hour < 12 else "오후"

        prev = existing_map.get(snapshot["id"])
        if (
            snapshot.get("site") == "musinsa"
            and not snapshot.get("paymentPromotions")
            and prev
            and prev.get("paymentPromotions")
        ):
            snapshot["paymentPromotions"] = prev["paymentPromotions"]
        if args.seed_demo_history:
            history = build_demo_history(snapshot)
        elif prev and prev.get("history"):
            history = list(prev["history"])
            last = history[-1]
            p = snapshot["pricing"]
            curr_promos = snapshot.get("paymentPromotions", [])
            prev_promos = (
                last.get("paymentPromotions")
                if last.get("paymentPromotions") is not None
                else prev.get("paymentPromotions", [])
            )
            date_changed = last.get("date") != snapshot["snapshotDate"]
            price_changed = last["salePrice"] != p["salePrice"] or last["couponPrice"] != p["couponPrice"]
            promos_changed = _promos_signature(prev_promos) != _promos_signature(curr_promos)
            if date_changed or price_changed or promos_changed:
                if price_changed:
                    diff_note = (
                        f"{slot_str} 가격 변동 ({last['couponPrice']:,}원 → {p['couponPrice']:,}원)"
                        if not date_changed
                        else f"가격 변동 ({last['couponPrice']:,}원 → {p['couponPrice']:,}원)"
                    )
                elif promos_changed:
                    diff_note = f"{slot_str} 결제할인 변동" if not date_changed else "결제할인 변동"
                else:
                    diff_note = "가격 유지"
                hist_entry = {
                    "date": snapshot["snapshotDate"],
                    "time": time_str,
                    "slot": slot_str,
                    "salePrice": p["salePrice"],
                    "couponPrice": p["couponPrice"],
                    "couponDcPrice": p["couponDcPrice"],
                    "couponDiscount": p["couponDiscount"],
                    "isLimitedDc": p["isLimitedDc"],
                    "isLimitedCoupon": p["isLimitedCoupon"],
                    "isRestictedUsePoint": p["isRestictedUsePoint"],
                    "isPrePoint": p["isPrePoint"],
                    "baseSavePoint": p.get("baseSavePoint", 0),
                    "maxUsePointRate": p["maxUsePointRate"],
                    "paymentPromotions": _compact_promos(curr_promos),
                    "note": diff_note,
                    "isDemo": False,
                }
                history.append(hist_entry)
            elif last.get("paymentPromotions") is None:
                last["paymentPromotions"] = _compact_promos(curr_promos)
        else:
            p = snapshot["pricing"]
            history = [{
                "date": snapshot["snapshotDate"],
                "time": time_str,
                "slot": slot_str,
                "salePrice": p["salePrice"],
                "couponPrice": p["couponPrice"],
                "couponDcPrice": p["couponDcPrice"],
                "couponDiscount": p["couponDiscount"],
                "isLimitedDc": p["isLimitedDc"],
                "isLimitedCoupon": p["isLimitedCoupon"],
                "isRestictedUsePoint": p["isRestictedUsePoint"],
                "isPrePoint": p["isPrePoint"],
                "baseSavePoint": p.get("baseSavePoint", 0),
                "maxUsePointRate": p["maxUsePointRate"],
                "paymentPromotions": _compact_promos(snapshot.get("paymentPromotions", [])),
                "note": "최초 수집",
                "isDemo": False,
            }]

        history = _prune_and_compact_history(history, snapshot["snapshotDate"])
        snapshot["history"] = history
        updated_products.append(snapshot)
        print(
            f"  -> {snapshot['brand']} | {snapshot['name']} | "
            f"normal={snapshot['pricing']['normalPrice']:,} | "
            f"sale={snapshot['pricing']['salePrice']:,} | "
            f"coupon={snapshot['pricing']['couponPrice']:,} | "
            f"img={'OK' if snapshot['image'] else 'NONE'}"
        )

    # Build site-level auth alerts (e.g. Zigzag / Musinsa session expired)
    site_alerts: Dict[str, Any] = {}
    for site_key, label in (("zigzag", "지그재그"), ("musinsa", "무신사")):
        statuses = [p.get("authStatus") for p in updated_products if p.get("site") == site_key and p.get("authStatus")]
        if statuses:
            if "expired" in statuses:
                site_alerts[site_key] = {
                    "expired": True,
                    "message": f"{label} 로그인 세션이 만료되었습니다. 현재 비로그인 기본 판매가로 표시 중이며, 재로그인 후 회원 쿠폰가가 다시 반영됩니다.",
                }
            elif all(s == "none" for s in statuses):
                site_alerts[site_key] = {
                    "expired": False,
                    "unconfigured": True,
                    "message": f"{label} 로그인 세션이 아직 등록되지 않아 비로그인 기본 판매가로 표시 중입니다.",
                }

    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
    generated_at = prev_generated_at if (args.only_new and prev_generated_at) else now_iso
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generatedAt": generated_at,
        "siteAlerts": site_alerts,
        "sites": [
            {"id": "musinsa", "name": "무신사", "title": "무신사 가격 추적"},
            {"id": "oliveyoung", "name": "올리브영", "title": "올리브영 가격 추적"},
            {"id": "zigzag", "name": "지그재그", "title": "지그재그 가격 추적"},
            {"id": "ably", "name": "에이블리", "title": "에이블리 가격 추적"},
            {"id": "all", "name": "전체", "title": "멀티 쇼핑몰 가격 추적"},
        ],
        "products": updated_products,
    }
    tmp_path = OUTPUT_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, OUTPUT_PATH)
    print(f"\nSaved {len(updated_products)} live products to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
