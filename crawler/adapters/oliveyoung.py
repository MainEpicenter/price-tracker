import re
from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import TimeoutError

from .base import SiteAdapter
from .product_browser import open_product_page

TITLE = 'h3[class*="GoodsDetailInfo_title__"]'
BRAND = (
    'button[class*="TopUtils_btn-brand__"], '
    'a[class*="TopUtils_btn-brand__"], '
    'a[class*="GoodsDetailInfo_brand__"], '
    'span[class*="GoodsDetailInfo_brand__"]'
)
ORIGINAL_PRICE = '[data-qa-name="text-product-original-price"]'
DISPLAY_PRICE = (
    '[data-qa-name="text-product-discount-price"], '
    'span[class*="GoodsDetailInfo_price__"]'
)
PRODUCT_PATH = "/store/goods/getGoodsDetail.do"


def _parse_won(text: Optional[str]) -> int:
    if not text:
        return 0
    digits = re.sub(r"[^0-9]", "", str(text))
    return int(digits) if digits else 0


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
            response = page.goto(parts.geturl(), wait_until="domcontentloaded")
            if response is None or not response.ok:
                status = response.status if response else "응답 없음"
                raise RuntimeError(f"올리브영 상품 페이지를 열 수 없습니다 ({status}).")

            try:
                name = page.locator(TITLE).inner_text().strip()
            except TimeoutError as exc:
                raise RuntimeError("올리브영 상품 상세 화면에서 상품명을 찾지 못했습니다.") from exc

            brand_loc = page.locator(BRAND).filter(visible=True)
            brand = brand_loc.first.inner_text().strip() if brand_loc.count() else ""
            if not brand and name:
                brand = name.split()[0]

            original = page.locator(ORIGINAL_PRICE).filter(visible=True)
            original_text = original.first.inner_text().strip() if original.count() else None
            displayed = page.locator(DISPLAY_PRICE).filter(visible=True)
            price_text = displayed.first.inner_text().strip() if displayed.count() else original_text

            sale_price = _parse_won(price_text)
            normal_price = _parse_won(original_text) or sale_price
            if not sale_price:
                raise RuntimeError("올리브영 상품 상세 화면에서 표시 가격을 찾지 못했습니다.")

            discount_rate = (
                round(((normal_price - sale_price) / normal_price) * 100)
                if normal_price > sale_price
                else 0
            )

            images = page.locator(
                f'img[src*="/cf-goods/uploads/images/thumbnails/"][src*="/{goods_no}"]'
            ).evaluate_all("images => [...new Set(images.map(image => image.src))]")
            thumb = images[0] if images else ""

            # Poll up to 8s for Olive Young's real-time stock API to swap initial '장바구니/바로구매' into '일시품절/품절'
            # (Raspberry Pi ARM64 takes longer than desktop PC to finish stock API hydration)
            is_sold_out = False
            sold_out_label = ""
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
