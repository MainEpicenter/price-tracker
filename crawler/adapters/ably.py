import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from .base import SiteAdapter
from .product_browser import open_product_page

GOODS_PATH = re.compile(r"^/goods/([0-9]+)/?$")
ALLOWED_HOSTS = {"mobile.a-bly.com", "m.a-bly.com", "a-bly.com", "www.a-bly.com"}
FIRST_BUY_KEYWORDS = ("첫구매", "첫 구매", "신규", "웰컴")


def _parse_won(text: Optional[str]) -> int:
    if not text:
        return 0
    digits = re.sub(r"[^0-9]", "", str(text))
    return int(digits) if digits else 0


def _parse_korean_amount(num_str: str, is_man: bool) -> int:
    base = _parse_won(num_str)
    return base * 10000 if is_man else base


def _is_first_buy_coupon(coupon: Dict[str, Any]) -> bool:
    hay = f"{coupon.get('name') or ''} {coupon.get('description') or ''} {coupon.get('title') or ''}".lower()
    return any(kw in hay for kw in FIRST_BUY_KEYWORDS)


def _extract_min_and_max_from_conditions(coupon: Dict[str, Any]) -> tuple[int, Optional[int]]:
    min_price = coupon.get("minimum_price")
    max_dc = coupon.get("max_discount_price")
    cond = str(coupon.get("conditions") or coupon.get("conditions_with_markup") or "")

    if min_price is None:
        m_min = re.search(r"([0-9][0-9,]*)\s*(만\s*)?원\s*이상", cond)
        min_price = _parse_korean_amount(m_min.group(1), bool(m_min.group(2))) if m_min else 0
    else:
        min_price = int(min_price or 0)

    if max_dc is None:
        m_max = re.search(r"최대\s*([0-9][0-9,]*)\s*(만\s*)?원", cond)
        max_dc = _parse_korean_amount(m_max.group(1), bool(m_max.group(2))) if m_max else None
    else:
        max_dc = int(max_dc or 0) or None

    return min_price, max_dc


def _eval_ably_coupon(coupon: Dict[str, Any], sale_price: int) -> int:
    """Evaluate a single ABLY coupon discount against sale_price (excluding first-purchase coupons)."""
    if sale_price <= 0:
        return 0
    if coupon.get("is_enabled") is False:
        return 0
    if _is_first_buy_coupon(coupon):
        return 0

    min_price, max_dc = _extract_min_and_max_from_conditions(coupon)
    if sale_price < min_price:
        return 0

    dc_type = str(coupon.get("discount_type") or "").upper()
    dc = 0
    if dc_type == "PRICE" or (coupon.get("discount_price") is not None and not coupon.get("discount_percent")):
        dc = int(coupon.get("discount_price") or 0)
    elif dc_type == "PERCENT" or coupon.get("discount_percent") is not None:
        pct = float(coupon.get("discount_percent") or 0)
        if pct > 0:
            raw_dc = int(sale_price * pct // 100)
            dc = (raw_dc // 10) * 10
            if max_dc and max_dc > 0:
                dc = min(dc, max_dc)

    return max(0, min(dc, sale_price))


def _calc_best_single_coupon_discount(coupons: List[Dict[str, Any]], sale_price: int) -> int:
    """Return the maximum single-coupon discount applicable to sale_price."""
    if not coupons or sale_price <= 0:
        return 0
    return max((_eval_ably_coupon(c, sale_price) for c in coupons), default=0)


class AblyAdapter(SiteAdapter):
    site_id = "ably"
    site_name = "에이블리"

    def fetch_product(self, product_id: str, url: str, cached_html_path: Optional[str] = None) -> Dict[str, Any]:
        parts = urlsplit(url.strip())
        match = GOODS_PATH.fullmatch(parts.path)
        if parts.scheme != "https" or parts.netloc.lower() not in ALLOWED_HOSTS or match is None:
            raise ValueError("에이블리 상품 상세 URL을 입력해 주세요.")

        goods_sno = match.group(1)
        canonical_url = f"https://mobile.a-bly.com/goods/{goods_sno}"

        basic_data: Dict[str, Any] = {}
        discounts_data: Dict[str, Any] = {}
        single_coupon: Optional[Dict[str, Any]] = None
        coupons_list: List[Dict[str, Any]] = []
        coupons_api_received = False

        def _on_response(resp) -> None:
            nonlocal basic_data, discounts_data, single_coupon, coupons_list, coupons_api_received
            if resp.status != 200 or "api.a-bly.com" not in resp.url:
                return
            try:
                if f"/goods/{goods_sno}/basic/" in resp.url:
                    payload = resp.json()
                    if isinstance(payload.get("goods"), dict):
                        basic_data = payload["goods"]
                elif f"/goods/{goods_sno}/discounts/" in resp.url:
                    payload = resp.json()
                    if isinstance(payload, dict):
                        discounts_data = payload
                elif f"/goods/{goods_sno}/coupon/" in resp.url:
                    payload = resp.json()
                    if isinstance(payload.get("coupon"), dict):
                        single_coupon = payload["coupon"]
                elif f"/goods/{goods_sno}/coupons/" in resp.url:
                    payload = resp.json()
                    if isinstance(payload, list):
                        coupons_list = payload
                        coupons_api_received = True
            except Exception:
                pass

        with open_product_page(stealth=True, rotate_user_agent=True) as page:
            page.on("response", _on_response)
            response = page.goto(canonical_url, wait_until="domcontentloaded")
            if response is None or not response.ok:
                status = response.status if response else "no response"
                raise RuntimeError(f"에이블리 상품 페이지를 열 수 없습니다 ({status}).")

            # Wait briefly for basic & discounts APIs to hydrate
            for _ in range(20):
                if basic_data and discounts_data:
                    break
                page.wait_for_timeout(300)

            page_title = page.title() or ""
            og_image = ""
            og_loc = page.locator('meta[property="og:image"]')
            if og_loc.count():
                og_image = (og_loc.first.get_attribute("content") or "").strip()

            # Click coupon download button to trigger /goods/{sno}/coupons/ API (read-only list)
            coupon_btn = page.get_by_text("할인 쿠폰 받기").first
            if not coupon_btn.count():
                coupon_btn = page.get_by_text("쿠폰 받기").first
            if not coupon_btn.count():
                coupon_btn = page.get_by_text("쿠폰받기").first
            if coupon_btn.count():
                try:
                    with page.expect_response(
                        lambda r: f"/goods/{goods_sno}/coupons/" in r.url and r.status == 200,
                        timeout=6_000,
                    ) as resp_info:
                        coupon_btn.click(timeout=4_000)
                    if not coupons_api_received:
                        _on_response(resp_info.value)
                except Exception:
                    pass

        if not basic_data and not discounts_data:
            raise RuntimeError(f"에이블리 상품 정보를 불러오지 못했습니다 ({goods_sno}).")

        name = str(basic_data.get("name") or "").strip()
        if not name and page_title:
            name = re.sub(r"\s*-\s*에이블리.*$", "", page_title).strip()

        # Market / brand name
        market_obj = basic_data.get("market") or {}
        brand = str(market_obj.get("name") or "").strip()
        if not brand and page_title and name and name in page_title:
            prefix = page_title.split(name, 1)[0].strip()
            if prefix:
                brand = prefix
        if not brand:
            brand = "에이블리"

        # Image
        cover_images = basic_data.get("cover_images") or []
        thumb = str(cover_images[0]).strip() if cover_images else og_image

        # Prices: normalPrice = display_consumer, salePrice = normalPrice - immediate SALE_PRICE discount
        normal_price = int(discounts_data.get("display_consumer") or 0)
        immediate_dc = 0
        for group in discounts_data.get("discount_groups") or []:
            if str(group.get("group_type") or "").upper() == "SALE_PRICE":
                for it in group.get("items") or []:
                    immediate_dc += int(it.get("amount") or 0)

        if normal_price > 0:
            sale_price = max(0, normal_price - immediate_dc)
        else:
            sale_price = int(discounts_data.get("sale_price") or 0)
            normal_price = sale_price

        if sale_price <= 0:
            raise RuntimeError(f"에이블리 상품 가격을 찾지 못했습니다 ({goods_sno}).")

        discount_rate = (
            round(((normal_price - sale_price) / normal_price) * 100)
            if normal_price > sale_price
            else 0
        )

        # Best single usable coupon (excluding first-purchase coupons), falling back to single /coupon/ API
        candidate_coupons = coupons_list if coupons_list else ([single_coupon] if single_coupon else [])
        coupon_dc_price = _calc_best_single_coupon_discount(candidate_coupons, sale_price)
        coupon_price = max(0, sale_price - coupon_dc_price)

        sale_type = str(basic_data.get("sale_type") or "").upper()
        is_sold_out = sale_type in {"SOLDOUT", "SOLD_OUT", "STOP_SALE", "ENDED", "DISCONTINUED"}

        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        today_str = datetime.now().strftime("%Y-%m-%d")

        return {
            "id": f"ably_{goods_sno}",
            "site": self.site_id,
            "siteName": self.site_name,
            "productId": goods_sno,
            "url": canonical_url,
            "brand": brand,
            "name": name,
            "image": thumb,
            "category": "FASHION",
            "isSoldOut": is_sold_out,
            "soldOutLabel": "품절" if is_sold_out else "",
            "updatedAt": now_iso,
            "pricing": {
                "normalPrice": normal_price,
                "salePrice": sale_price,
                "discountRate": discount_rate,
                "couponDiscount": coupon_dc_price > 0,
                "couponDcPrice": coupon_dc_price,
                "couponPrice": coupon_price,
                "isLimitedDc": True,
                "isLimitedCoupon": coupon_dc_price == 0,
                "isRestictedUsePoint": True,
                "isPrePoint": False,
                "maxUsePointRate": 0.0,
            },
            "paymentPromotions": [],
            "snapshotDate": today_str,
        }
