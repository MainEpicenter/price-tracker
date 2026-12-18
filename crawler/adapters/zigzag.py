import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

from .base import SiteAdapter
from .product_browser import open_product_page

PRODUCT_PATH = re.compile(r"/catalog/products/([0-9]+)/?")
PRODUCT_NAME = '[data-pdp-slot="product-name"]'
SHOP_INFO = '[data-pdp-slot="shop-info-row"]'
ESTIMATED_LOWEST = '[data-pdp-slot="estimated-lowest-price"]'
DEFAULT_ZIGZAG_STATE = Path.home() / ".secrets" / "price-tracker" / "zigzag_state.json"


def _parse_won(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    match = re.fullmatch(r"([0-9][0-9,]*)(?:\.0+)?\s*원?", str(value).strip())
    if match:
        return int(match[1].replace(",", ""))
    digits = re.sub(r"[^0-9]", "", str(value))
    return int(digits) if digits else 0


def _extract_coupon_box_url(next_data: Dict[str, Any]) -> str:
    apollo = next_data.get("props", {}).get("pageProps", {}).get("apolloState") or {}
    price_group = apollo.get("PdpPriceGroup:price_group") or {}
    landing_url = (((price_group.get("coupon") or {}).get("coupon_button") or {}).get("landing_url") or "").strip()
    if not landing_url:
        return ""
    if landing_url.startswith("http://") or landing_url.startswith("https://"):
        return landing_url
    query = parse_qs(urlsplit(landing_url).query)
    box_url = (query.get("url") or [""])[0].strip()
    return box_url if box_url.startswith("https://zigzag.kr/") else ""


def _eval_zigzag_coupon(item: Dict[str, Any], base_price: int) -> int:
    if base_price <= 0:
        return 0
    min_req = int(item.get("min_required_amount") or 0)
    if base_price < min_req:
        return 0
    amt = item.get("discount_amount")
    bp = item.get("discount_rate_bp")
    dc = 0
    if amt is not None:
        dc = int(amt or 0)
    elif bp is not None:
        raw_dc = int(base_price * int(bp or 0) // 10000)
        dc = (raw_dc // 10) * 10
        max_dc = item.get("max_discount_amount")
        if max_dc is not None and int(max_dc or 0) > 0:
            dc = min(dc, int(max_dc))
    return max(0, min(dc, base_price))


def _calc_coupon_box_discount(box_next_data: Dict[str, Any], sale_price: int, now_ms: Optional[int] = None) -> int:
    """Compute best usable (ISSUABLE or ISSUED) item + order coupon combination from Zigzag coupon box __NEXT_DATA__."""
    if sale_price <= 0:
        return 0
    queries = (
        box_next_data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries", [])
    )
    items: List[Dict[str, Any]] = []
    for qr in queries:
        policy_list = ((qr.get("state") or {}).get("data") or {}).get("downloadable_coupon_policy_list") or {}
        if isinstance(policy_list.get("item_list"), list):
            items.extend(policy_list["item_list"])

    curr_ms = int(time.time() * 1000) if now_ms is None else now_ms
    usable: List[Dict[str, Any]] = []
    for it in items:
        status = it.get("download_status")
        if status not in {"ISSUABLE", "ISSUED"}:
            continue
        issue_end = it.get("date_issue_end")
        if status == "ISSUABLE" and issue_end is not None and int(issue_end or 0) < curr_ms:
            continue
        usable.append(it)

    if not usable:
        return 0

    item_coupons = [it for it in usable if it.get("coupon_target_type") != "ORDER"]
    order_coupons = [it for it in usable if it.get("coupon_target_type") == "ORDER"]

    item_discounts = [0] + [_eval_zigzag_coupon(it, sale_price) for it in item_coupons]
    best_total_dc = 0
    for item_dc in set(item_discounts):
        after_item = max(0, sale_price - item_dc)
        best_order_dc = max((_eval_zigzag_coupon(it, after_item) for it in order_coupons), default=0)
        total_dc = min(sale_price, item_dc + best_order_dc)
        if total_dc > best_total_dc:
            best_total_dc = total_dc

    return best_total_dc


def _extract_prices_from_next_data(next_data: Dict[str, Any], is_guest_view: bool) -> Dict[str, int]:
    """Extract normal/sale/coupon prices cleanly from Zigzag's __NEXT_DATA__ apolloState (zero CSS hash dependency)."""
    apollo = next_data.get("props", {}).get("pageProps", {}).get("apolloState") or {}
    price_group = apollo.get("PdpPriceGroup:price_group") or {}
    price_obj = price_group.get("price") or {}

    normal_price = _parse_won((price_obj.get("max_price") or {}).get("price"))
    display_final = price_obj.get("display_final_price") or {}
    sale_price = _parse_won((display_final.get("final_price") or {}).get("price"))

    coupon_price = 0
    if not is_guest_view:
        # Only use member additional/coupon discount price when logged in (excludes guest-only 첫구매쿠폰)
        add_price = _parse_won((display_final.get("final_price_additional") or {}).get("price"))
        final_dc_price = _parse_won((price_obj.get("final_discount_price") or {}).get("discount_price"))
        candidate = add_price or final_dc_price
        if candidate and sale_price and candidate < sale_price:
            coupon_price = candidate

    return {
        "normal_price": normal_price,
        "sale_price": sale_price,
        "coupon_price": coupon_price,
    }


class ZigzagAdapter(SiteAdapter):
    site_id = "zigzag"
    site_name = "지그재그"

    def fetch_product(self, product_id: str, url: str, cached_html_path: Optional[str] = None) -> Dict[str, Any]:
        parts = urlsplit(url.strip())
        path = PRODUCT_PATH.fullmatch(parts.path)
        if parts.scheme != "https" or parts.netloc.lower() != "zigzag.kr" or path is None:
            raise ValueError("지그재그 상품 상세 URL을 입력해 주세요.")

        goods_no = path[1]

        state_path_str = os.environ.get("ZIGZAG_STORAGE_STATE", "").strip()
        state_path = Path(state_path_str).expanduser() if state_path_str else DEFAULT_ZIGZAG_STATE
        storage_state_data: Optional[Dict[str, Any]] = None
        if state_path.exists():
            try:
                with open(state_path, encoding="utf-8") as f:
                    storage_state_data = json.load(f)
            except (OSError, json.JSONDecodeError) as exc:
                print(f"  ! Warning: failed to load Zigzag storage state ({exc}); falling back to guest mode")
                storage_state_data = None
        has_state_file = storage_state_data is not None

        with open_product_page(storage_state=storage_state_data) as page:
            response = page.goto(parts.geturl(), wait_until="domcontentloaded")
            if response is None or not response.ok:
                status = response.status if response else "응답 없음"
                raise RuntimeError(f"지그재그 상품 페이지를 열 수 없습니다 ({status}).")

            try:
                page.locator(PRODUCT_NAME).first.wait_for(timeout=25_000)
            except Exception:
                page.locator("script#__NEXT_DATA__").wait_for(state="attached", timeout=15_000)

            # Detect whether the loaded page is actually logged in or fell back to guest view
            body_text = page.locator("body").text_content() or ""
            is_guest_view = ("신규가입 시 최대" in body_text) or ("첫구매쿠폰" in body_text)
            if has_state_file:
                auth_status = "expired" if is_guest_view else "valid"
            else:
                auth_status = "none"

            # 1. Parse structured JSON-LD Product metadata (images, availability, fallback offer price)
            product = None
            for script in page.locator('script[type="application/ld+json"]').all_text_contents():
                try:
                    data = json.loads(script)
                except json.JSONDecodeError:
                    continue
                if isinstance(data, dict) and data.get("@type") == "Product" and str(data.get("sku")) == goods_no:
                    product = data
                    break

            if not product or not product.get("name"):
                raise RuntimeError("지그재그 페이지에서 공개 상품 정보를 찾지 못했습니다.")

            # 2. Extract prices from __NEXT_DATA__ apolloState (stable, zero CSS hash dependency)
            original_price = 0
            sale_price = 0
            coupon_price = 0
            coupon_box_url = ""
            next_data_loc = page.locator("script#__NEXT_DATA__")
            if next_data_loc.count():
                try:
                    nd = json.loads(next_data_loc.first.inner_text())
                    extracted = _extract_prices_from_next_data(nd, is_guest_view=is_guest_view)
                    original_price = extracted["normal_price"]
                    sale_price = extracted["sale_price"]
                    coupon_price = extracted["coupon_price"]
                    coupon_box_url = _extract_coupon_box_url(nd)
                except Exception:
                    pass

            offer = product.get("offers") or {}
            offer_price = _parse_won(offer.get("price")) if offer.get("priceCurrency") == "KRW" else 0

            if not sale_price:
                sale_price = offer_price or original_price
            if not original_price:
                original_price = sale_price

            final_coupon_price = coupon_price if (coupon_price and coupon_price < sale_price) else sale_price
            coupon_dc_price = max(0, sale_price - final_coupon_price)

            # 3. Extract real store/brand name from stable [data-pdp-slot="shop-info-row"]
            shop_loc = page.locator(SHOP_INFO)
            brand = ""
            if shop_loc.count():
                raw_shop = (shop_loc.first.text_content() or "").strip()
                first_line = raw_shop.splitlines()[0].strip() if raw_shop else ""
                brand = re.sub(r"\s*\d+%\s*적립.*$", "", first_line).strip()

            if not brand:
                brand_obj = product.get("brand")
                if isinstance(brand_obj, dict):
                    brand = brand_obj.get("name") or ""
                elif isinstance(brand_obj, str):
                    brand = brand_obj
                else:
                    brand = "지그재그"

            name_loc = page.locator(PRODUCT_NAME).filter(visible=True)
            clean_name = name_loc.first.inner_text().strip() if name_loc.count() else product["name"]

            # 4. Expand stable [data-pdp-slot="estimated-lowest-price"] to detect mileage usability & rate
            max_mileage_rate = 0.0
            is_mileage_restricted = True
            page.wait_for_timeout(1200)
            est_slot = page.locator(ESTIMATED_LOWEST).first
            est_btn = est_slot.get_by_text("예상 최저가").first if est_slot.count() else page.get_by_text("예상 최저가").first
            if not est_btn.count():
                est_btn = page.get_by_text("예상 최저가").first
            if est_btn.count():
                try:
                    est_btn.click(timeout=3000)
                    page.wait_for_timeout(600)
                    expanded_text = (est_slot.inner_text() if est_slot.count() else page.locator("body").inner_text()) or ""
                    idx_mileage = expanded_text.find("보유 마일리지")
                    if idx_mileage != -1:
                        mileage_chunk = expanded_text[idx_mileage : idx_mileage + 120]
                        m_rate = re.search(r"사용한도\s*:\s*기본\s*([0-9]+(?:\.[0-9]+)?)%", mileage_chunk)
                        if m_rate:
                            rate_val = round(float(m_rate.group(1)) / 100.0, 4)
                            if 0.0 < rate_val <= 0.5:
                                max_mileage_rate = rate_val
                                is_mileage_restricted = False
                        else:
                            max_mileage_rate = 0.03
                            is_mileage_restricted = False
                except Exception:
                    pass

            # 5. Read-only lookup of Zigzag coupon box (__NEXT_DATA__) for usable (ISSUABLE/ISSUED) coupons
            if not is_guest_view and has_state_file and coupon_box_url and sale_price > 0:
                try:
                    box_resp = page.goto(coupon_box_url, wait_until="domcontentloaded")
                    if "/login" in page.url.lower():
                        auth_status = "expired"
                    elif box_resp and box_resp.ok:
                        page.locator("script#__NEXT_DATA__").wait_for(state="attached", timeout=15_000)
                        box_nd = json.loads(page.locator("script#__NEXT_DATA__").first.inner_text())
                        box_dc = _calc_coupon_box_discount(box_nd, sale_price)
                        if box_dc > 0:
                            box_coupon_price = max(0, sale_price - box_dc)
                            if box_coupon_price < final_coupon_price:
                                final_coupon_price = box_coupon_price
                                coupon_dc_price = max(0, sale_price - final_coupon_price)
                except Exception:
                    pass

            images = product.get("image") or []
            if isinstance(images, str):
                images = [images]
            thumb = images[0] if images else ""

        discount_rate = (
            round(((original_price - sale_price) / original_price) * 100)
            if original_price > sale_price
            else 0
        )

        availability = str(offer.get("availability") or "").lower()
        is_sold_out = "outofstock" in availability or "soldout" in availability

        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        today_str = datetime.now().strftime("%Y-%m-%d")

        return {
            "id": f"zigzag_{goods_no}",
            "site": self.site_id,
            "siteName": self.site_name,
            "productId": goods_no,
            "url": parts.geturl(),
            "brand": brand,
            "name": clean_name,
            "image": thumb,
            "category": "FASHION",
            "isSoldOut": is_sold_out,
            "soldOutLabel": "품절" if is_sold_out else "",
            "authStatus": auth_status,
            "updatedAt": now_iso,
            "pricing": {
                "normalPrice": original_price,
                "salePrice": sale_price,
                "discountRate": discount_rate,
                "couponDiscount": coupon_dc_price > 0,
                "couponDcPrice": coupon_dc_price,
                "couponPrice": final_coupon_price,
                "isLimitedDc": True,
                "isLimitedCoupon": coupon_dc_price == 0,
                "isRestictedUsePoint": is_mileage_restricted,
                "isPrePoint": False,
                "maxUsePointRate": max_mileage_rate,
            },
            "paymentPromotions": [],
            "snapshotDate": today_str,
        }
