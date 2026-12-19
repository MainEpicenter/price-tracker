/**
 * Add-product request modal & supported URL parsing module.
 */
export function parseSupportedUrl(raw) {
  const u = String(raw || "").trim();
  let m = u.match(/^https?:\/\/(?:www\.|m\.)?musinsa\.com\/products\/(\d+)/i);
  if (m) return { site: "musinsa", productId: m[1], label: "무신사 상품 링크 인식됨" };
  m = u.match(/^https?:\/\/(?:www\.|m\.)?oliveyoung\.co\.kr\/(?:store|m)\/goods\/getGoodsDetail\.do\?.*goodsNo=(A\d+)/i);
  if (m) return { site: "oliveyoung", productId: m[1].toUpperCase(), label: "올리브영 상품 링크 인식됨" };
  m = u.match(/^https?:\/\/(?:www\.|store\.)?zigzag\.kr\/(?:app\/)?(?:catalog\/products|p)\/(\d+)/i);
  if (m) return { site: "zigzag", productId: m[1], label: "지그재그 상품 링크 인식됨" };
  m = u.match(/^https?:\/\/(?:mobile\.|m\.|www\.)?a-bly\.com\/goods\/(\d+)/i);
  if (m) return { site: "ably", productId: m[1], label: "에이블리 상품 링크 인식됨" };
  return null;
}

export function isShortShareUrl(raw) {
  const u = String(raw || "").trim();
  return /^https?:\/\/(musinsa\.onelink\.me|applink\.a-bly\.com|ably\.onelink\.me|a-bly\.com\/app|oy\.run|s\.zigzag\.kr|abr\.ge|bit\.ly|vo\.la|me2\.do|han\.gl|t\.ly|tinyurl\.com)\/\S+/i.test(u);
}

export function bindAddProductModal({ state, bindSheetSwipeToClose }) {
  const addModal = document.getElementById("add-modal");
  const feedback = document.getElementById("req-feedback");
  const closeAdd = () => {
    addModal.classList.remove("open");
    feedback.style.display = "none";
    if (!state.activeDetailProductId) document.body.classList.remove("sheet-open");
  };
  bindSheetSwipeToClose(addModal, closeAdd);

  document.getElementById("open-add-modal-btn").addEventListener("click", () => {
    addModal.classList.add("open");
    document.body.classList.add("sheet-open");
  });
  document.getElementById("close-add-modal-btn").addEventListener("click", closeAdd);
  addModal.addEventListener("click", (e) => {
    if (e.target === addModal) closeAdd();
  });

  // Auto-detect mall & productId from pasted URL (also supports shortened share URLs!)
  const reqUrlInput = document.getElementById("req-url");
  const reqDetectedEl = document.getElementById("req-detected-site");

  reqUrlInput.addEventListener("input", () => {
    const val = reqUrlInput.value.trim();
    const parsed = parseSupportedUrl(val);
    if (parsed) {
      const alreadyExists = state.products.some(
        (p) => p.site === parsed.site && String(p.productId) === parsed.productId
      );
      if (alreadyExists) {
        reqDetectedEl.style.color = "var(--accent)";
        reqDetectedEl.textContent = `⚠️ 이미 추적 중인 상품입니다 (${parsed.site} #${parsed.productId})`;
      } else {
        reqDetectedEl.style.color = "var(--blue)";
        reqDetectedEl.textContent = `✓ ${parsed.label}`;
      }
      reqDetectedEl.style.display = "block";
    } else if (isShortShareUrl(val)) {
      reqDetectedEl.style.color = "var(--blue)";
      reqDetectedEl.textContent = "✓ 공유/단축 링크 인식됨 (서버에서 원본 주소 확인 후 중복 검사)";
      reqDetectedEl.style.display = "block";
    } else {
      reqDetectedEl.style.display = "none";
    }
  });

  const submitBtn = document.getElementById("submit-add-modal-btn");
  submitBtn.addEventListener("click", async () => {
    const url = reqUrlInput.value.trim();
    const parsed = parseSupportedUrl(url);
    const isShort = isShortShareUrl(url);
    if (!parsed && !isShort) {
      feedback.style.color = "var(--accent)";
      feedback.textContent = "무신사 · 올리브영 · 지그재그 · 에이블리 상품 링크 또는 공유 링크를 입력해 주세요.";
      feedback.style.display = "block";
      return;
    }

    // 1st-layer instant duplicate prevention on client side (for direct URLs)
    if (parsed) {
      const existing = state.products.find(
        (p) => p.site === parsed.site && String(p.productId) === parsed.productId
      );
      if (existing) {
        feedback.style.color = "var(--accent)";
        feedback.textContent = `이미 추적 중인 상품입니다: [${existing.brand}] ${existing.name}`;
        feedback.style.display = "block";
        return;
      }
    }

    const endpoint = (state.appConfig?.requestEndpointUrl || "").trim();
    if (!endpoint) {
      feedback.style.color = "var(--amber)";
      feedback.textContent = "아직 Google Apps Script 웹앱 URL이 설정되지 않았습니다. (docs/data/config/app_config.json 확인)";
      feedback.style.display = "block";
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = "요청 전송 중...";
    feedback.style.display = "none";

    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "text/plain;charset=utf-8" },
        body: JSON.stringify({ url }),
      });
      const result = await resp.json();
      if (result.ok) {
        feedback.style.color = "var(--green)";
        feedback.textContent = `✅ ${result.message || "요청이 접수되었습니다!"}`;
        reqUrlInput.value = "";
        reqDetectedEl.style.display = "none";
      } else {
        feedback.style.color = "var(--accent)";
        feedback.textContent = result.error || "요청을 처리하지 못했습니다.";
      }
      feedback.style.display = "block";
    } catch (err) {
      feedback.style.color = "var(--accent)";
      feedback.textContent = `전송 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.`;
      feedback.style.display = "block";
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "요청 보내기";
    }
  });

  return { closeAdd };
}
