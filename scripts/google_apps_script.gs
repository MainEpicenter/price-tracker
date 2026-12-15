/**
 * Google Apps Script (Code.gs) - 모드 A (완전 자동 + 일일 상한/중복/URL 검증)
 *
 * [설치 방법]
 * 1. Google Sheets 새 문서 생성 → 1행 헤더 입력:
 *    A1: timestamp | B1: site | C1: productId | D1: url | E1: status | F1: note
 * 2. 메뉴 [확장 프로그램] → [Apps Script] → 이 코드 전체 붙여넣기
 * 3. 아래 SYNC_SECRET 값을 본인만의 랜덤 문자열로 변경 (라즈베리파이 .env에도 동일하게 입력)
 * 4. [배포] → [새 배포] → 유형: [웹 앱]
 *    - 실행 주체: 나
 *    - 액세스 권한: 모든 사용자
 * 5. 발급된 웹 앱 URL (https://script.google.com/macros/s/.../exec)을
 *    docs/data/config/app_config.json 및 라즈베리파이 .env에 입력
 */

const SHEET_NAME = "시트1"; // 시트 탭 이름이 다르면 수정 (예: "Sheet1")
const SYNC_SECRET = "CHANGE_ME_TO_YOUR_SECRET_KEY"; // 라즈베리파이 동기화용 비밀키
const MAX_DAILY_REQUESTS = 50; // 스팸 방지: 하루 최대 접수 건수

function getSheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(SHEET_NAME) || ss.getSheets()[0];
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(["timestamp", "site", "productId", "url", "status", "note"]);
  }
  return sheet;
}

function jsonResponse_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(
    ContentService.MimeType.JSON
  );
}

/**
 * URL에서 쇼핑몰(site), 상품ID(productId), 정규화된 URL을 추출합니다.
 */
function parseProductUrl_(rawUrl) {
  const url = String(rawUrl || "").trim();

  // 1. 무신사: https://www.musinsa.com/products/6959457
  let m = url.match(/^https?:\/\/(?:www\.|m\.)?musinsa\.com\/products\/(\d+)/i);
  if (m) {
    return {
      site: "musinsa",
      productId: m[1],
      url: "https://www.musinsa.com/products/" + m[1],
    };
  }

  // 2. 올리브영: https://www.oliveyoung.co.kr/store/goods/getGoodsDetail.do?goodsNo=A000000232189...
  m = url.match(
    /^https?:\/\/(?:www\.|m\.)?oliveyoung\.co\.kr\/(?:store|m)\/goods\/getGoodsDetail\.do\?[^\s]*[?&]?goodsNo=(A\d+)/i
  );
  if (m) {
    return {
      site: "oliveyoung",
      productId: m[1].toUpperCase(),
      url:
        "https://www.oliveyoung.co.kr/store/goods/getGoodsDetail.do?goodsNo=" +
        m[1].toUpperCase(),
    };
  }

  // 3. 지그재그: https://zigzag.kr/catalog/products/156401940
  m = url.match(/^https?:\/\/(?:www\.)?zigzag\.kr\/catalog\/products\/(\d+)/i);
  if (m) {
    return {
      site: "zigzag",
      productId: m[1],
      url: "https://zigzag.kr/catalog/products/" + m[1],
    };
  }

  return null;
}

/**
 * 프론트엔드(+ 추가 모달)에서 비로그인 유저가 호출하는 POST 엔드포인트
 */
function doPost(e) {
  try {
    const bodyText = (e && e.postData && e.postData.contents) || "{}";
    const payload = JSON.parse(bodyText);
    const parsed = parseProductUrl_(payload.url);

    if (!parsed) {
      return jsonResponse_({
        ok: false,
        error: "지원하는 상품 URL이 아닙니다. (무신사 · 올리브영 · 지그재그 상품 상세 링크만 가능)",
      });
    }

    const sheet = getSheet_();
    const rows = sheet.getDataRange().getValues();
    const todayPrefix = Utilities.formatDate(new Date(), "Asia/Seoul", "yyyy-MM-dd");
    let todayCount = 0;

    for (let i = 1; i < rows.length; i++) {
      const [ts, site, pid] = rows[i];
      if (String(ts).startsWith(todayPrefix)) {
        todayCount++;
      }
      if (String(site) === parsed.site && String(pid) === parsed.productId) {
        return jsonResponse_({
          ok: false,
          duplicate: true,
          error: "이미 요청되었거나 추적 목록에 있는 상품입니다.",
        });
      }
    }

    if (todayCount >= MAX_DAILY_REQUESTS) {
      return jsonResponse_({
        ok: false,
        error: "오늘 접수 가능한 요청 한도에 도달했습니다. 내일 다시 시도해 주세요.",
      });
    }

    const nowStr = Utilities.formatDate(new Date(), "Asia/Seoul", "yyyy-MM-dd HH:mm:ss");
    sheet.appendRow([nowStr, parsed.site, parsed.productId, parsed.url, "pending", ""]);

    return jsonResponse_({
      ok: true,
      site: parsed.site,
      productId: parsed.productId,
      message: "요청이 접수되었습니다! 다음 업데이트 주기에 자동 반영됩니다.",
    });
  } catch (err) {
    return jsonResponse_({
      ok: false,
      error: "요청 처리 중 오류가 발생했습니다: " + err.message,
    });
  }
}

/**
 * 라즈베리파이(crawler/sync_requests.py) 전용 GET 엔드포인트 (비밀키 검증)
 * - ?action=list&key=SYNC_SECRET
 * - ?action=mark&key=SYNC_SECRET&row=2&status=done&note=added
 */
function doGet(e) {
  const params = (e && e.parameter) || {};
  if (!params.key || params.key !== SYNC_SECRET) {
    return jsonResponse_({ ok: false, error: "Unauthorized" });
  }

  const sheet = getSheet_();
  const action = params.action || "list";

  if (action === "list") {
    const rows = sheet.getDataRange().getValues();
    const pending = [];
    for (let i = 1; i < rows.length; i++) {
      const [ts, site, pid, url, status] = rows[i];
      if (String(status).trim().toLowerCase() === "pending" && site && pid && url) {
        pending.push({
          row: i + 1,
          timestamp: String(ts),
          site: String(site).trim(),
          productId: String(pid).trim(),
          url: String(url).trim(),
        });
      }
    }
    return jsonResponse_({ ok: true, items: pending });
  }

  if (action === "mark") {
    const rowNum = Number(params.row);
    const newStatus = String(params.status || "done").trim();
    const note = String(params.note || "").trim();
    if (!rowNum || rowNum < 2 || rowNum > sheet.getLastRow()) {
      return jsonResponse_({ ok: false, error: "Invalid row number" });
    }
    sheet.getRange(rowNum, 5).setValue(newStatus);
    if (note) {
      sheet.getRange(rowNum, 6).setValue(note);
    }
    return jsonResponse_({ ok: true, row: rowNum, status: newStatus });
  }

  return jsonResponse_({ ok: false, error: "Unknown action" });
}
