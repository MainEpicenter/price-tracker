import re
import time
from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Page, TimeoutError

from .base import SiteAdapter
from .product_browser import open_product_page

QA_TITLE = '[data-qa-name="text-product-title"]'
QA_ORIGINAL_PRICE = '[data-qa-name="text-product-original-price"]'
QA_DISPLAY_PRICE = '[data-qa-name="text-product-discount-price"]'
PRODUCT_PATH = "/store/goods/getGoodsDetail.do"


def _parse_won(text: Optional[str]) -> int:
    if not text:
        return 0
    digits = re.sub(r"[^0-9]", "", str(text))
    return int(digits) if digits else 0


def _get_meta(page: Page, prop: str) -> str:
    loc = page.locator(f'meta[property="{prop}"], meta[name="{prop}"]')
    if loc.count():
        val = loc.first.get_attribute("content")
        if val:
            return val.strip()
    return ""


class OliveYoungAdapter(SiteAdapter):
    site_id = "oliveyoung"
    site_name = "올리브영"

    def fetch_product(self, product_id: str, url: str, cached_html_path: Optional[str] = None) -> Dict[str, Any]:
        parts = urlsplit(url.strip())
        goods_no_list = parse_qs(parts.query).get("goodsNo", [])
        goods_no = goods_no_list[0] if goods_no_list else str(product_id)

        if (
            parts.scheme != "https"
            or parts.netloc.lower() not in {"www.oliveyoung.co.kr", "oliveyoung.co.kr"}
            or parts.path != PRODUCT_PATH
            or not re.fullmatch(r"A[0-9]+", goods_no)
        ):
            raise ValueError("올리브영 상품 상세 URL을 입력해 주세요.")

        with open_product_page() as page:
            last_xhr_ts = time.monotonic()

            def _track_xhr(resp) -> None:
                nonlocal last_xhr_ts
                if "oliveyoung.co.kr" in resp.url:
                    last_xhr_ts = time.monotonic()

            page.on("response", _track_xhr)
            response = page.goto(parts.geturl(), wait_until="domcontentloaded")
            if response is None or not response.ok:
                status = response.status if response else "응답 없음"
                raise RuntimeError(f"올리브영 상품 페이지를 열 수 없습니다 ({status}).")

            # Wait for stable QA title attribute (zero CSS class dependency)
            name = ""
            try:
                page.locator(QA_TITLE).first.wait_for(timeout=20_000)
                name = page.locator(QA_TITLE).first.inner_text().strip()
            except TimeoutError:
                name = _get_meta(page, "eg:itemName")
                if not name:
                    og_title = _get_meta(page, "og:title")
                    name = re.sub(r"\s*\|\s*올리브영\s*$", "", og_title).strip()
            if not name:
                raise RuntimeError("올리브영 상품 상세 화면에서 상품명을 찾지 못했습니다.")

            # Wait briefly for eg:* metadata injection (populated asynchronously on CSR)
            try:
                page.locator('meta[property="eg:brandName"]').first.wait_for(state="attached", timeout=5_000)
            except TimeoutError:
                pass

            # Brand from official meta tag (zero CSS class dependency)
            brand = _get_meta(page, "eg:brandName")
            if not brand and name:
                cleaned = re.sub(r"^(?:\[[^\]]*\]\s*)+", "", name).strip()
                brand = cleaned.split()[0] if cleaned else name.split()[0]

            # Prices from official QA attributes first, falling back to eg:* meta tags
            original = page.locator(QA_ORIGINAL_PRICE).filter(visible=True)
            original_text = original.first.inner_text().strip() if original.count() else ""
            displayed = page.locator(QA_DISPLAY_PRICE).filter(visible=True)
            price_text = displayed.first.inner_text().strip() if displayed.count() else ""

            sale_price = _parse_won(price_text) or _parse_won(_get_meta(page, "eg:salePrice"))
            normal_price = _parse_won(original_text) or _parse_won(_get_meta(page, "eg:originalPrice")) or sale_price
            if not sale_price:
                sale_price = normal_price
            if not sale_price:
                raise RuntimeError("올리브영 상품 상세 화면에서 표시 가격을 찾지 못했습니다.")

            discount_rate = (
                round(((normal_price - sale_price) / normal_price) * 100)
                if normal_price > sale_price
                else 0
            )

            # Thumbnail from og:image meta first, falling back to thumbnail img src pattern
            thumb = _get_meta(page, "og:image")
            if not thumb:
                images = page.locator(
                    f'img[src*="/cf-goods/uploads/images/thumbnails/"][src*="/{goods_no}"]'
                ).evaluate_all("images => [...new Set(images.map(image => image.src))]")
                thumb = images[0] if images else ""

            # Poll up to 8s for Olive Young's real-time stock API to swap initial '장바구니/바로구매' into '일시품절/품절'
            # Exit early once at least 2s have passed and Olive Young XHR activity has settled for 1.2s
            is_sold_out = False
            sold_out_label = ""
            poll_start = time.monotonic()
            for _ in range(16):
                btn_texts = [t.strip() for t in page.locator("button").all_inner_texts() if t and t.strip()]
                if any("일시품절" in t for t in btn_texts) or any("재입고 알림" in t for t in btn_texts):
                    is_sold_out = True
                    sold_out_label = "일시품절"
                    break
                if any(t == "품절" or "품절된 상품" in t for t in btn_texts):
                    is_sold_out = True
                    sold_out_label = "품절"
                    break
                now_mono = time.monotonic()
                if (now_mono - poll_start) >= 2.0 and (now_mono - last_xhr_ts) >= 1.2:
                    break
                page.wait_for_timeout(500)

        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        today_str = datetime.now().strftime("%Y-%m-%d")

        return {
            "id": f"oliveyoung_{goods_no}",
            "site": self.site_id,
            "siteName": self.site_name,
            "productId": goods_no,
            "url": parts.geturl(),
            "brand": brand,
            "name": name,
            "image": thumb,
            "category": "BEAUTY",
            "isSoldOut": is_sold_out,
            "soldOutLabel": sold_out_label,
            "updatedAt": now_iso,
            "pricing": {
                "normalPrice": normal_price,
                "salePrice": sale_price,
                "discountRate": discount_rate,
                "couponDiscount": False,
                "couponDcPrice": 0,
                "couponPrice": sale_price,
                "isLimitedDc": True,
                "isLimitedCoupon": True,
                "isRestictedUsePoint": True,
                "isPrePoint": False,
                "maxUsePointRate": 0.0,
            },
            "paymentPromotions": [],
            "snapshotDate": today_str,
        }
