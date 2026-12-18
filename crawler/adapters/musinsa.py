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
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"  ! Warning: failed to load Musinsa storage state ({exc}); falling back to guest mode")
            return None
        return {
            "cookies": [
                c
                for c in data.get("cookies", [])
                if c.get("name") not in WAF_COOKIE_NAMES
                and str(c.get("domain") or "").lstrip(".").endswith("musinsa.com")
            ],
            "origins": [
                o
                for o in data.get("origins", [])
                if "musinsa.com" in str(o.get("origin") or "")
            ],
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
        html, _, _, _ = self._fetch_page_via_browser(url)
        return html

    def _fetch_page_via_browser(self, url: str) -> tuple[str, int, str, Dict[str, Any]]:
        storage_state = self._load_filtered_storage_state()
        auth_status = "none"
        usable_coupon_dc = 0
        coupon_api_received = False
        xhr_promo_data: Dict[str, Any] = {}

        def _on_response(resp) -> None:
            nonlocal usable_coupon_dc, coupon_api_received, xhr_promo_data
            if resp.status != 200:
                return
            if "getUsableCouponsByGoodsNo" in resp.url:
                coupon_api_received = True
                try:
                    payload = resp.json()
                    items = (payload.get("data") or {}).get("list") or []
                    for item in items:
                        dc = int(item.get("salePrice") or 0)
                        if dc > usable_coupon_dc:
                            usable_coupon_dc = dc
                except Exception:
                    pass
            elif "/card-promotion" in resp.url and "musinsa.com" in resp.url:
                try:
                    payload = resp.json()
                    data = payload.get("data")
                    if isinstance(data, dict) and data.get("promotions"):
                        xhr_promo_data = data
                except Exception:
                    pass

        with open_product_page(storage_state=storage_state, stealth=True, rotate_user_agent=True) as page:
            page.on("response", _on_response)

            response = page.goto(url, wait_until="domcontentloaded")
            if response is None or not response.ok:
                status = response.status if response else "no response"
                raise RuntimeError(f"Musinsa returned HTTP {status} for {url}")
            page.locator('script#__NEXT_DATA__').wait_for(state="attached", timeout=20_000)

            if storage_state:
                try:
                    page.locator("text=나의 할인가").first.wait_for(state="visible", timeout=8_000)
                    auth_status = "valid"
                    if not coupon_api_received:
                        try:
                            with page.expect_response(
                                lambda r: "getUsableCouponsByGoodsNo" in r.url and r.status == 200,
                                timeout=5_000,
                            ) as resp_info:
                                pass
                            if not coupon_api_received:
                                _on_response(resp_info.value)
                        except Exception:
                            pass
                except Exception:
                    auth_status = "valid" if coupon_api_received else "expired"

            if not xhr_promo_data:
                try:
                    with page.expect_response(
                        lambda r: "/card-promotion" in r.url and "musinsa.com" in r.url and r.status == 200,
                        timeout=3_000,
                    ) as promo_resp:
                        pass
                    if not xhr_promo_data:
                        _on_response(promo_resp.value)
                except Exception:
                    pass

            return page.content(), usable_coupon_dc, auth_status, xhr_promo_data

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
        usable_coupon_dc = 0
        auth_status = "none"
        xhr_promo_data: Dict[str, Any] = {}
        if cached_html_path:
            with open(cached_html_path, encoding="utf-8", errors="ignore") as f:
                html = f.read()
        elif self._get_storage_state_path():
            html, usable_coupon_dc, auth_status, xhr_promo_data = self._fetch_page_via_browser(url)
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

        if not (promo_data.get("promotions")) and xhr_promo_data:
            promo_data = xhr_promo_data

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
        if usable_coupon_dc > coupon_dc_price and usable_coupon_dc < sale_price:
            coupon_dc_price = usable_coupon_dc
            coupon_price = max(0, sale_price - coupon_dc_price)

        now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        today_str = datetime.now().strftime("%Y-%m-%d")

        is_sold_out = bool(detail_data.get("isOutOfStock")) or str(
            detail_data.get("goodsSaleType") or ""
        ).upper() in {"SOLDOUT", "SOLD_OUT", "STOP_SALE"}
        if is_sold_out and auth_status == "expired":
            auth_status = "unknown"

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
            "authStatus": auth_status,
            "updatedAt": now_iso,
            "pricing": {
                "normalPrice": normal_price,
                "salePrice": sale_price,
                "discountRate": int(gp.get("discountRate") or 0),
                "couponDiscount": bool(gp.get("couponDiscount", False)) or coupon_dc_price > 0,
                "couponDcPrice": coupon_dc_price,
                "couponPrice": coupon_price,
                "isLimitedDc": bool(detail_data.get("isLimitedDc", False)),
                "isLimitedCoupon": bool(detail_data.get("isLimitedCoupon", False)),
                "isRestictedUsePoint": bool(detail_data.get("isRestictedUsePoint", False)),
                "isPrePoint": bool(detail_data.get("isPrePoint", False)),
                "baseSavePoint": int(gp.get("savePoint") or 0),
                "maxUsePointRate": float(detail_data.get("maxUsePointRate") or 0.0),
            },
            "paymentPromotions": promotions,
            "snapshotDate": today_str,
        }
