# 멀티 쇼핑몰 가격 추적 (무신사 · 올리브영 · 지그재그 · 에이블리)

GitHub Pages(`docs/`) 정적 웹앱 + 라즈베리파이/로컬 크롤러(`crawler/`) 기반의 멀티 쇼핑몰 가격 추적 프로젝트입니다.

## 주요 기능
- **무신사**: `playwright-stealth` + 로그인 세션 기반 순수 상품 쿠폰가(`getUsableCouponsByGoodsNo`), 등급할인·적립금(`maxUsePointRate`)·상품 기본 적립금(`baseSavePoint`)·선할인 및 결제수단 즉시할인(`card-promotion`) 추출
- **올리브영**: 공식 QA/메타 속성 기반 정가·할인가·실시간 품절 상태 추출
- **지그재그**: 로그인 세션 + 쿠폰함(`__NEXT_DATA__`) 기반 사용 가능 상품×장바구니 쿠폰 최적 조합 할인가 추출
- **에이블리**: `playwright-stealth` 기반 정가·즉시할인가 및 첫구매 제외 단일 최대 할인 쿠폰가 추출 (`applink.a-bly.com` 공유 링크 지원)
- **사이트별 병렬 크롤링 & 빠른 신규 반영**:
  - `crawler/update.py` (`ProcessPoolExecutor`, 기본 `--workers 2`) 사이트별 병렬 수집
  - `scripts/run_pi_fast_sync.sh` (10분 주기) 신규 추가 요청 감지 시 `--only-new`로 신규 상품만 즉시 수집·배포 (`flock` 공유 락으로 정기 업데이트와 충돌 방지)
- **모바일 퍼스트 UI**: 현재가 vs 역대 최저가 비교 카드, 일별 최저가 가격 추이 그래프, 날짜별 결제할인 스냅샷, 모바일 바텀 시트 쓸어내려 닫기

## 로컬 / 라즈베리파이 실행 방법

```bash
# 의존성 설치 (최초 1회)
pip install -r requirements.txt
playwright install chromium

# 전체 상품 최신 가격 수집 (사이트별 병렬)
python crawler/update.py

# 신규 추가된 상품만 빠르게 수집
python crawler/update.py --only-new
```

## 추적 상품 추가
웹앱 우측 상단 `+ 추가` 버튼(Google Apps Script 연동, 단축/공유 링크 지원)으로 요청하거나 `crawler/tracked_products.json`에 직접 추가할 수 있습니다.
