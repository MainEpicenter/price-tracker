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
const TRACKED_JSON_URL =
  "https://raw.githubusercontent.com/MainEpicenter/price-tracker/main/crawler/tracked_products.json";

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

  // 3. 지그재그:
  //    - https://zigzag.kr/catalog/products/156401940
  //    - https://zigzag.kr/p/171067680
  //    - https://abr.ge/@zigzag/sharelink?...catalog_product_id=171067680...
  let decoded = url;
  try {
    decoded = decodeURIComponent(url);
  } catch (e) {}

  m = decoded.match(/https?:\/\/(?:www\.|store\.)?zigzag\.kr\/(?:app\/)?(?:catalog\/products|p)\/(\d+)/i);
  if (!m && /zigzag/i.test(decoded)) {
    m = decoded.match(/catalog_product_id=(\d+)/i);
  }
  if (m) {
    return {
      site: "zigzag",
      productId: m[1],
      url: "https://zigzag.kr/catalog/products/" + m[1],
    };
  }

  // 4. 에이블리: https://mobile.a-bly.com/goods/77358923
  m = decoded.match(/https?:\/\/(?:mobile\.|m\.|www\.)?a-bly\.com\/goods\/(\d+)/i);
  if (m) {
    return {
      site: "ably",
      productId: m[1],
      url: "https://mobile.a-bly.com/goods/" + m[1],
    };
  }

  return null;
}

const ALLOWED_SHORT_HOSTS =
  /^(musinsa\.onelink\.me|applink\.a-bly\.com|ably\.onelink\.me|oy\.run|s\.zigzag\.kr|abr\.ge|bit\.ly|vo\.la|me2\.do|han\.gl|t\.ly|tinyurl\.com)$/i;

function extractHost_(url) {
  const m = String(url || "").trim().match(/^https?:\/\/([^\/?#]+)/i);
  return m ? m[1].toLowerCase() : "";
}

/**
 * 단축/공유 URL (허용된 도메인 화이트리스트만)의 HTTP 리다이렉트(Location) 및
 * oy.run targetUrl을 최대 5회 따라가 실제 원본 상품 URL을 얻습니다.
 */
function resolveShortUrl_(rawUrl) {
  let current = String(rawUrl || "").trim();
  for (let hop = 0; hop < 5; hop++) {
    if (parseProductUrl_(current)) {
      return current;
    }
    const host = extractHost_(current);
    if (!ALLOWED_SHORT_HOSTS.test(host)) {
      break;
    }
    try {
      const resp = UrlFetchApp.fetch(current, {
        followRedirects: false,
        muteHttpExceptions: true,
      });
      const code = resp.getResponseCode();
      const headers = resp.getAllHeaders() || {};
      let loc = null;
      for (const k in headers) {
        if (String(k).toLowerCase() === "location") {
          loc = headers[k];
          break;
        }
      }
      if (code >= 300 && code < 400 && loc) {
        current = Array.isArray(loc) ? loc[0] : String(loc);
        continue;
      }
      // Also handle JS/HTML redirectors like oy.run (window.__SERVER_DATA__={"targetUrl":"..."})
      const body = resp.getContentText() || "";
      const targetMatch = body.match(/"targetUrl"\s*:\s*"(https?:[^"]+)"/i);
      if (targetMatch) {
        try {
          current = JSON.parse('"' + targetMatch[1] + '"');
        } catch (_e) {
          current = targetMatch[1].replace(/\\u002f/gi, "/").replace(/\\\//g, "/");
        }
        continue;
      }
      break;
    } catch (e) {
      break;
    }
  }
  return current;
}

/**
 * 현재 GitHub tracked_products.json에 이미 등록된 상품인지 확인합니다.
 */
function isAlreadyTrackedInRepo_(site, productId) {
  try {
    const resp = UrlFetchApp.fetch(TRACKED_JSON_URL, { muteHttpExceptions: true });
    if (resp.getResponseCode() !== 200) return false;
    const list = JSON.parse(resp.getContentText());
    return list.some(
      (item) => String(item.site) === String(site) && String(item.productId) === String(productId)
    );
  } catch (e) {
    return false;
  }
}

/**
 * 프론트엔드(+ 추가 모달) 및 라즈베리파이 동기화(action: list/mark)용 POST 엔드포인트
 */
function doPost(e) {
  try {
    const bodyText = (e && e.postData && e.postData.contents) || "{}";
    const payload = JSON.parse(bodyText);

    // 라즈베리파이(crawler/sync_requests.py) 보안 POST 동기화 처리 (시크릿 키를 URL에 노출하지 않음)
    if (payload && (payload.action === "list" || payload.action === "mark")) {
      return handleSyncAction_(payload);
    }

    const resolvedUrl = resolveShortUrl_(payload.url);
    const parsed = parseProductUrl_(resolvedUrl);

    if (!parsed) {
      return jsonResponse_({
        ok: false,
        error: "지원하는 상품 URL이 아닙니다. (무신사 · 올리브영 · 지그재그 · 에이블리 상품 링크 및 공유 링크만 가능)",
      });
    }

    if (isAlreadyTrackedInRepo_(parsed.site, parsed.productId)) {
      return jsonResponse_({
        ok: false,
        duplicate: true,
        error: "이미 추적 중인 상품입니다. (단축/공유 링크 포함 중복 차단)",
      });
    }

    const lock = LockService.getScriptLock();
    if (!lock.tryLock(5000)) {
      return jsonResponse_({
        ok: false,
        error: "다른 요청을 처리 중입니다. 잠시 후 다시 시도해 주세요.",
      });
    }

    try {
      const sheet = getSheet_();
      const rows = sheet.getDataRange().getValues();
      const todayPrefix = Utilities.formatDate(new Date(), "Asia/Seoul", "yyyy-MM-dd");
      let todayCount = 0;

      for (let i = 1; i < rows.length; i++) {
        const [ts, site, pid] = rows[i];
        const rowDate =
          ts instanceof Date
            ? Utilities.formatDate(ts, "Asia/Seoul", "yyyy-MM-dd")
            : String(ts || "").slice(0, 10);
        if (rowDate === todayPrefix) {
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
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    return jsonResponse_({
      ok: false,
      error: "요청 처리 중 오류가 발생했습니다: " + err.message,
    });
  }
}

/**
 * 라즈베리파이(crawler/sync_requests.py) 동기화 공통 핸들러 (POST 권장, GET 하위호환)
 */
function handleSyncAction_(params) {
  if (!params || !params.key || params.key !== SYNC_SECRET) {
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

/**
 * 하위 호환용 GET 엔드포인트 (새 배포 이후에는 POST 본문 전송 권장)
 */
function doGet(e) {
  const params = (e && e.parameter) || {};
  return handleSyncAction_(params);
}

/**
 * 최초 1회 외부 URL 조회(UrlFetchApp) 권한 승인 및 단축 링크 테스트용 함수
 */
function testShortUrls() {
  Logger.log("musinsa: " + resolveShortUrl_("https://musinsa.onelink.me/PvkC/ofdotywj"));
  Logger.log("oliveyoung: " + resolveShortUrl_("https://oy.run/LJEcINoMbuTdKv"));
  Logger.log("zigzag: " + resolveShortUrl_("https://s.zigzag.kr/kvC4cWg0Nz"));
}
