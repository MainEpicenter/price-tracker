# 멀티 쇼핑몰 가격 추적 (무신사 · 올리브영 · 지그재그)

GitHub Pages(`docs/`) 정적 웹앱 + 라즈베리파이/로컬 크롤러(`crawler/`) 기반의 멀티 쇼핑몰 가격 추적 프로젝트입니다.

## 주요 기능
- **무신사**: 비로그인 HTML(`__NEXT_DATA__`)에서 정가·판매가·쿠폰가·등급할인 가능 여부·적립금 최대 사용 한도(`maxUsePointRate`)·적립금 선할인·결제수단 즉시할인 조건(`Card_Promotion`) 자동 추출
- **올리브영 / 지그재그**: Playwright 기반 상품 상세 가격 및 이미지 추출
- **모바일 퍼스트 UI**: 원-터치 혜택 퀵 필, 바텀 시트 설정, 상품별 3단 탭(가격 추이 · 할인 상세 · 결제할인), 과거 날짜 클릭 시 당시 할인 조건 스냅샷 확인
- **유저 상품 추가 요청**: GitHub Issues 연동

## 로컬 / 라즈베리파이 가격 업데이트 방법

```bash
# 의존성 설치 (최초 1회)
pip install -r requirements.txt
playwright install chromium

# 가상환경 활성화 후 실행
python crawler/update.py

# 변경된 docs/data/products.json 커밋 & 푸시 -> GitHub Pages 자동 반영
git add docs/data/products.json
git commit -m "chore: update product prices"
git push origin main
```

## 추적 상품 추가
`crawler/tracked_products.json`에 쇼핑몰(`musinsa`, `oliveyoung`, `zigzag`)과 URL을 추가한 뒤 `crawler/update.py`를 실행하면 됩니다.
