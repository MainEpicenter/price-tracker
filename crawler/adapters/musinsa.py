import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import SiteAdapter
from .product_browser import open_product_page

DEFAULT_MUSINSA_STATE_PATH = Path.home() / ".secrets" / "price-tracker" / "musinsa_state.json"
WAF_COOKIE_NAMES = {"cf_clearance", "__cf_bm", "_beacon_bot"}


class MusinsaAdapter(SiteAdapter):
    site_id = "musinsa"
    site_name = "무신사"

    def _get_storage_state_path(self) -> Optional[str]:
        env_path = os.environ.get("MUSINSA_STORAGE_STATE")
        if env_path and os.path.exists(env_path):
            return env_path
        if DEFAULT_MUSINSA_STATE_PATH.exists():
            return str(DEFAULT_MUSINSA_STATE_PATH)
        return None

    def _load_filtered_storage_state(self) -> Optional[Dict[str, Any]]:
        path = self._get_storage_state_path()
        if not path:
            return None
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {
            "cookies": [c for c in data.get("cookies", []) if c.get("name") not in WAF_COOKIE_NAMES],
            "origins": data.get("origins", []),
        }

    def _fetch_html(self, url: str) -> str:
        if self._get_storage_state_path():
            return self._fetch_html_via_browser(url)
        cmd = [
            "curl",
            "-s",
            "-L",
            "--connect-timeout",
            "10",
            "--max-time",
            "25",
            "-w",
            "\n__HTTP_STATUS__:%{http_code}",
            "-H",
            "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            "-H",
            "Accept-Language: ko-KR,ko;q=0.9",
            url,
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=30)
        except subprocess.TimeoutExpired:
            return self._fetch_html_via_browser(url)
        if res.returncode != 0:
            return self._fetch_html_via_browser(url)
        if "__HTTP_STATUS__:" not in res.stdout:
            raise RuntimeError("Unexpected curl response format")
        html, status = res.stdout.rsplit("__HTTP_STATUS__:", 1)
        status = status.strip()
        if status != "200":
            # Fallback to standard Playwright Chromium (e.g. Linux curl TLS fingerprint differences)
            return self._fetch_html_via_browser(url)
        return html

    def _fetch_html_via_browser(self, url: str) -> str:
        html, _ = self._fetch_page_via_browser(url)
        return html

    def _fetch_page_via_browser(self, url: str) -> tuple[str, Optional[int]]:
        storage_state = self._load_filtered_storage_state()
        with open_product_page(storage_state=storage_state, stealth=True, rotate_user_agent=True) as page:
            response = page.goto(url, wait_until="domcontentloaded")
            if response is None or not response.ok:
                status = response.status if response else "no response"
                raise RuntimeError(f"Musinsa returned HTTP {status} for {url}")
            page.locator('script#__NEXT_DATA__').wait_for(state="attached", timeout=20_000)

            my_price: Optional[int] = None
            if storage_state:
                try:
                    page.locator("text=나의 할인가").wait_for(state="visible", timeout=8_000)
                    body_text = page.locator("body").inner_text()
                    m = re.search(r"([\d,]+)\s*원\s*[\r\n\s]*나의 할인가", body_text)
                    if m:
                        my_price = int(m.group(1).replace(",", ""))
                except Exception:
                    my_price = None

            return page.content(), my_price

    def _extract_next_data(self, html: str) -> Dict[str, Any]:
        m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
        if not m:
            raise RuntimeError("Could not find __NEXT_DATA__ in Musinsa HTML")
        return json.loads(m.group(1))

    def _normalize_image_url(self, path: Optional[str]) -> str:
        if not path:
            return ""
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if path.startswith("//"):
            return "https:" + path
        if path.startswith("/"):
            return "https://image.msscdn.net" + path
        return "https://image.msscdn.net/" + path

    def fetch_product(self, product_id: str, url: str, cached_html_path: Optional[str] = None) -> Dict[str, Any]:
        my_price: Optional[int] = None
        if cached_html_path:
            with open(cached_html_path, encoding="utf-8", errors="ignore") as f:
                html = f.read()
        elif self._get_storage_state_path():
            html, my_price = self._fetch_page_via_browser(url)
        else:
            html = self._fetch_html(url)

        next_data = self._extract_next_data(html)
        page_props = next_data.get("props", {}).get("pageProps", {})
        queries = page_props.get("dehydratedState", {}).get("queries", [])

        detail_data: Dict[str, Any] = {}
        promo_data: Dict[str, Any] = {}

        for q in queries:
            qkey = q.get("queryKey") or []
            if len(qkey) >= 2 and qkey[0] == "Detail" and str(qkey[1]) == str(product_id):
                detail_data = q.get("state", {}).get("data", {}).get("data", {}) or {}
            elif len(qkey) >= 1 and qkey[0] == "Card_Promotion":
                promo_data = q.get("state", {}).get("data", {}).get("data", {}) or {}

        if not detail_data:
            raise RuntimeError(f"Detail query not found for Musinsa product {product_id}")

        gp = detail_data.get("goodsPrice") or {}
        brand_info = detail_data.get("brandInfo") or {}
        brand_name = (
            brand_info.get("brandName")
            or brand_info.get("brand")
            or detail_data.get("brand")
            or ""
        )

        # Thumbnail image
        thumb = detail_data.get("thumbnailImageUrl") or ""
        if not thumb:
            imgs = detail_data.get("goodsImages") or []
            if imgs and isinstance(imgs[0], dict):
                thumb = imgs[0].get("imageUrl") or ""
        thumb = self._normalize_image_url(thumb)

        # Payment promotions
        promotions: List[Dict[str, Any]] = []
        for p in promo_data.get("promotions") or []:
            if not p.get("isApplicable", True):
                continue
            pay_name = p.get("applyPayKindName") or ""
            card_name = p.get("applyCardName") or ""
            label = f"{pay_name} × {card_name}".strip(" ×") if card_name else pay_name
            min_amt = int(p.get("minAmount") or 0)
            dc_amt = int(p.get("discountAmount") or 0)
            promotions.append({
                "code": p.get("promotionCode") or "",
                "payKind": p.get("applyPayKind") or "",
                "payKindName": pay_name,
                "cardName": card_name,
                "label": label,
                "discountAmount": dc_amt,
                "minAmount": min_amt,
                "startDate": p.get("startDate") or "",
                "endDate": p.get("endDate") or "",
                "logoUrl": self._normalize_image_url(p.get("payLogoImageUrl")),
                "scopeTitle": p.get("promotionTitle") or "전체 상품",
                "conditionText": f"{min_amt // 10000}만 원 이상 결제 시 {dc_amt:,}원 즉시할인" if min_amt >= 10000 else f"{min_amt:,}원 이상 결제 시 {dc_amt:,}원 즉시할인",
            })

        # Sort promotions by highest discount first
        promotions.sort(key=lambda x: (-x["discountAmount"], x["minAmount"]))

        sale_price = int(gp.get("salePrice") or 0)
        normal_price = int(gp.get("normalPrice") or sale_price)
        coupon_dc_price = int(detail_data.get("couponDcPrice") or 0)
        coupon_price = int(gp.get("couponPrice") or (sale_price - coupon_dc_price))
        if my_price and 0 < my_price < coupon_price:
            coupon_price = my_price
            coupon_dc_price = max(0, sale_price - coupon_price)

        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        today_str = datetime.now().strftime("%Y-%m-%d")

        is_sold_out = bool(detail_data.get("isOutOfStock")) or str(
            detail_data.get("goodsSaleType") or ""
        ).upper() in {"SOLDOUT", "SOLD_OUT", "STOP_SALE"}

        return {
            "id": f"musinsa_{product_id}",
            "site": self.site_id,
            "siteName": self.site_name,
            "productId": str(product_id),
            "url": url,
            "brand": brand_name,
            "name": detail_data.get("goodsNm") or "",
            "image": thumb,
            "category": detail_data.get("optKindCd") or "",
            "isSoldOut": is_sold_out,
            "soldOutLabel": "품절" if is_sold_out else "",
            "updatedAt": now_iso,
            "pricing": {
                "normalPrice": normal_price,
                "salePrice": sale_price,
                "discountRate": int(gp.get("discountRate") or 0),
                "couponDiscount": bool(gp.get("couponDiscount", False)),
                "couponDcPrice": coupon_dc_price,
                "couponPrice": coupon_price,
                "isLimitedDc": bool(detail_data.get("isLimitedDc", False)),
                "isLimitedCoupon": bool(detail_data.get("isLimitedCoupon", False)),
                "isRestictedUsePoint": bool(detail_data.get("isRestictedUsePoint", False)),
                "isPrePoint": bool(detail_data.get("isPrePoint", False)),
                "maxUsePointRate": float(detail_data.get("maxUsePointRate") or 0.0),
            },
            "paymentPromotions": promotions,
            "snapshotDate": today_str,
        }
