import { calculateEffectivePrice, formatKRW, formatShortDate } from "./calculator.js?v=20261217d";

const SITE_LOGOS = {
  musinsa: `<svg viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="무신사">
    <rect width="36" height="36" rx="9" fill="#111111"/>
    <path d="M8 25V11H12.2L18 19.2L23.8 11H28V25H24.3V16.6L18.9 24.2H17.1L11.7 16.6V25H8Z" fill="#FFFFFF"/>
  </svg>`,
  oliveyoung: `<img src="assets/logos/oliveyoung.png" alt="올리브영" style="width:100%;height:100%;object-fit:contain;display:block;" />`,
  zigzag: `<img src="assets/logos/zigzag.png" alt="지그재그" style="width:100%;height:100%;object-fit:cover;border-radius:inherit;display:block;" />`,
  all: `<svg viewBox="0 0 36 36" fill="none" xmlns="http://www.w3.org/2000/svg" aria-label="전체">
    <rect width="36" height="36" rx="9" fill="#3182F6"/>
    <rect x="8.5" y="8.5" width="8" height="8" rx="2.2" fill="#FFFFFF"/>
    <rect x="19.5" y="8.5" width="8" height="8" rx="2.2" fill="#FFFFFF" fill-opacity="0.8"/>
    <rect x="8.5" y="19.5" width="8" height="8" rx="2.2" fill="#FFFFFF" fill-opacity="0.8"/>
    <rect x="19.5" y="19.5" width="8" height="8" rx="2.2" fill="#FFFFFF"/>
  </svg>`,
};

const SITE_FAVICONS = {
  musinsa: { href: "assets/logos/favicon-musinsa.svg", type: "image/svg+xml" },
  oliveyoung: { href: "assets/logos/oliveyoung.png", type: "image/png" },
  zigzag: { href: "assets/logos/zigzag.png", type: "image/png" },
  all: { href: "assets/logos/favicon-all.svg", type: "image/svg+xml" },
};

function updateFavicon(siteId) {
  const info = SITE_FAVICONS[siteId] || SITE_FAVICONS.musinsa;
  const link = document.getElementById("dynamic-favicon");
  if (link) {
    link.type = info.type;
    link.href = info.href;
  }
}

function escapeHTML(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatPct(rate) {
  return `${Number(((rate || 0) * 100).toFixed(1))}%`;
}

function parseSupportedUrl(raw) {
  const u = String(raw || "").trim();
  let m = u.match(/^https?:\/\/(?:www\.|m\.)?musinsa\.com\/products\/(\d+)/i);
  if (m) return { site: "musinsa", productId: m[1], label: "무신사 상품 링크 인식됨" };
  m = u.match(/^https?:\/\/(?:www\.|m\.)?oliveyoung\.co\.kr\/(?:store|m)\/goods\/getGoodsDetail\.do\?.*goodsNo=(A\d+)/i);
  if (m) return { site: "oliveyoung", productId: m[1].toUpperCase(), label: "올리브영 상품 링크 인식됨" };
  m = u.match(/^https?:\/\/(?:www\.|store\.)?zigzag\.kr\/(?:app\/)?(?:catalog\/products|p)\/(\d+)/i);
  if (m) return { site: "zigzag", productId: m[1], label: "지그재그 상품 링크 인식됨" };
  return null;
}

function isShortShareUrl(raw) {
  const u = String(raw || "").trim();
  return /^https?:\/\/(musinsa\.onelink\.me|oy\.run|s\.zigzag\.kr|abr\.ge|bit\.ly|vo\.la|me2\.do|han\.gl|t\.ly|tinyurl\.com)\/\S+/i.test(u);
}

function normalizeUrlKey(raw) {
  return String(raw || "")
    .trim()
    .replace(/^https?:\/\//i, "")
    .replace(/\/+$/, "")
    .toLowerCase();
}

function getSiteLogoSVG(siteId) {
  return SITE_LOGOS[siteId] || SITE_LOGOS.all;
}

const state = {
  products: [],
  sites: [],
  siteAlerts: {},
  grades: [],
  appConfig: { requestEndpointUrl: "" },
  generatedAt: "",
  activeSite: "musinsa",
  selectedBrands: null, // null = all selected; Set = multi-select (empty = none)
  searchQuery: "",
  searchOpen: false,
  lowestOnly: false,
  hideSoldOut: false,
  minDiscountPct: 0,
  sortBy: "default",
  viewMode: "grid", // 'list' | 'grid'
  activeDetailProductId: null,
  settings: {
    gradeLevel: 4,
    usePoints: true,
    maxPointsLimit: "",
    usePrePoint: true,
    usePaymentPromo: true,
    selectedPromoCodeByProduct: {},
  },
  selectedHistoryDateByProduct: {},
  activeCardTabByProduct: {}, // productId -> 'chart' | 'breakdown' | 'payment'
  detailChart: null,
};

const PREFS_KEY = "price_tracker_prefs_v1";

function loadSavedPrefs() {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (typeof saved.gradeLevel === "number") state.settings.gradeLevel = saved.gradeLevel;
    if (typeof saved.usePoints === "boolean") state.settings.usePoints = saved.usePoints;
    if (typeof saved.maxPointsLimit === "string") state.settings.maxPointsLimit = saved.maxPointsLimit;
    if (typeof saved.usePrePoint === "boolean") state.settings.usePrePoint = saved.usePrePoint;
    if (typeof saved.usePaymentPromo === "boolean") state.settings.usePaymentPromo = saved.usePaymentPromo;
    if (typeof saved.hideSoldOut === "boolean") state.hideSoldOut = saved.hideSoldOut;
    if (saved.viewMode === "list" || saved.viewMode === "grid") state.viewMode = saved.viewMode;
    if (typeof saved.sortBy === "string") state.sortBy = saved.sortBy;
  } catch (_err) {
    // Ignore storage errors (private mode etc.)
  }
}

function savePrefs() {
  try {
    localStorage.setItem(
      PREFS_KEY,
      JSON.stringify({
        gradeLevel: state.settings.gradeLevel,
        usePoints: state.settings.usePoints,
        maxPointsLimit: state.settings.maxPointsLimit,
        usePrePoint: state.settings.usePrePoint,
        usePaymentPromo: state.settings.usePaymentPromo,
        hideSoldOut: state.hideSoldOut,
        viewMode: state.viewMode,
        sortBy: state.sortBy,
      })
    );
  } catch (_err) {
    // Ignore storage errors
  }
}

async function init() {
  loadSavedPrefs();
  const [productsRes, gradesRes, configRes] = await Promise.all([
    fetch("data/products.json", { cache: "no-store" }),
    fetch("data/config/musinsa_grades.json", { cache: "no-store" }),
    fetch("data/config/app_config.json", { cache: "no-store" }).catch(() => null),
  ]);

  const productsData = await productsRes.json();
  const gradesData = await gradesRes.json();
  if (configRes && configRes.ok) {
    state.appConfig = await configRes.json();
  }

  state.products = productsData.products || [];
  state.siteAlerts = productsData.siteAlerts || {};
  state.generatedAt = productsData.generatedAt || "";
  state.sites = productsData.sites || [
    { id: "musinsa", name: "무신사", title: "무신사 가격 추적" },
    { id: "oliveyoung", name: "올리브영", title: "올리브영 가격 추적" },
    { id: "zigzag", name: "지그재그", title: "지그재그 가격 추적" },
    { id: "all", name: "전체", title: "멀티 쇼핑몰 가격 추적" },
  ];
  state.grades = gradesData.grades || [];

  renderSiteTabs();
  renderBrandFilterBar();
  renderGradeGrid();
  syncControlsUI();
  bindControls();
  renderProducts();
}

function getCurrentGrade() {
  return state.grades.find((g) => g.level === Number(state.settings.gradeLevel)) || state.grades[0];
}

function getCalcSettings() {
  return { ...state.settings, grade: getCurrentGrade() };
}

function getSiteProducts() {
  return state.activeSite === "all"
    ? state.products
    : state.products.filter((p) => p.site === state.activeSite);
}

function getSiteBrandCounts() {
  const counts = new Map();
  getSiteProducts().forEach((p) => {
    const b = (p.brand || "").trim();
    if (!b) return;
    counts.set(b, (counts.get(b) || 0) + 1);
  });
  return counts;
}

function isBrandSelected(brand) {
  if (state.selectedBrands === null) return true;
  return state.selectedBrands.has(brand);
}

function toggleBrandSelection(brand) {
  const allBrands = Array.from(getSiteBrandCounts().keys());
  if (state.selectedBrands === null) {
    // From "All selected" state -> deselect ONLY this brand (keep all others selected!)
    const next = new Set(allBrands);
    next.delete(brand);
    state.selectedBrands = next;
  } else if (state.selectedBrands.has(brand)) {
    state.selectedBrands.delete(brand);
  } else {
    state.selectedBrands.add(brand);
    if (allBrands.length > 0 && state.selectedBrands.size === allBrands.length) {
      state.selectedBrands = null;
    }
  }
}

function computeProductMetrics(product, calcSettings) {
  const calc = calculateEffectivePrice(product, calcSettings);
  const history = (product.history || []).filter((h) => !h.isDemo);
  const series = history.map((h) => calculateEffectivePrice(product, calcSettings, h).finalPrice);
  const minEff = series.length ? Math.min(...series) : calc.finalPrice;
  const maxEff = series.length ? Math.max(...series) : calc.finalPrice;
  const ratioToMin = minEff > 0 ? (calc.finalPrice - minEff) / minEff : 0;

  // Check if at least 14 days (2 weeks) of real history span exists
  let trackedDays = 1;
  if (history.length >= 2) {
    const firstMs = Date.parse(history[0].date);
    const lastMs = Date.parse(history[history.length - 1].date);
    if (!Number.isNaN(firstMs) && !Number.isNaN(lastMs) && lastMs >= firstMs) {
      trackedDays = Math.floor((lastMs - firstMs) / 86400000) + 1;
    }
  }
  const hasTwoWeeks = trackedDays >= 14;
  const isAllTimeLow = !product.isSoldOut && hasTwoWeeks && calc.finalPrice <= minEff;
  const priceDiff = series.length >= 2 ? series[series.length - 1] - series[series.length - 2] : 0;

  let signal;
  if (product.isSoldOut) {
    signal = { label: product.soldOutLabel || "품절", cls: "signal-normal" };
  } else if (hasTwoWeeks) {
    if (calc.finalPrice <= minEff) {
      signal = { label: "🔥 역대 최저", cls: "signal-best" };
    } else if (ratioToMin <= 0.05) {
      signal = { label: "📉 최저 근접", cls: "signal-near" };
    } else {
      signal = { label: "보통", cls: "signal-normal" };
    }
  } else {
    // Under 2 weeks: show real discount-rate indicator instead of premature all-time-low
    if (calc.totalDiscountRate >= 30) {
      signal = { label: `⚡ ${calc.totalDiscountRate}% 특가`, cls: "signal-deal" };
    } else if (calc.totalDiscountRate >= 15) {
      signal = { label: "✨ 할인 중", cls: "signal-near" };
    } else {
      signal = { label: `📊 수집 ${trackedDays}일차`, cls: "signal-normal" };
    }
  }

  return { calc, minEff, maxEff, ratioToMin, trackedDays, hasTwoWeeks, isAllTimeLow, priceDiff, signal };
}

function getFilteredProducts() {
  let list = getSiteProducts();
  if (state.hideSoldOut) {
    list = list.filter((p) => !p.isSoldOut);
  }
  if (state.selectedBrands !== null) {
    list = list.filter((p) => state.selectedBrands.has((p.brand || "").trim()));
  }
  const rawQuery = state.searchQuery.trim();
  if (rawQuery) {
    if (/^https?:\/\//i.test(rawQuery)) {
      // Exact product URL match (protocol-agnostic http/https, mobile domain & trailing slash normalized)
      const parsedQuery = parseSupportedUrl(rawQuery);
      if (parsedQuery) {
        list = list.filter(
          (p) => p.site === parsedQuery.site && String(p.productId) === parsedQuery.productId
        );
      } else {
        const normQ = normalizeUrlKey(rawQuery);
        list = list.filter((p) => normalizeUrlKey(p.url) === normQ);
      }
    } else {
      const q = rawQuery.toLowerCase();
      list = list.filter((p) => {
        const hay = `${p.brand || ""} ${p.name || ""} ${p.siteName || ""} ${p.productId || ""}`.toLowerCase();
        return hay.includes(q);
      });
    }
  }

  const calcSettings = getCalcSettings();
  let enriched = list.map((p) => ({ product: p, metrics: computeProductMetrics(p, calcSettings) }));

  // Apply minimum discount rate filter (based on user's effective totalDiscountRate)
  if (state.minDiscountPct > 0) {
    enriched = enriched.filter((item) => item.metrics.calc.totalDiscountRate >= state.minDiscountPct);
  }

  // Update lowest-only count badge (only counts products with >= 14 days real history)
  const lowestCount = enriched.filter((item) => item.metrics.isAllTimeLow).length;
  const lowestCntEl = document.getElementById("lowest-only-cnt");
  if (lowestCntEl) lowestCntEl.textContent = String(lowestCount);

  const finalItems = state.lowestOnly
    ? enriched.filter((item) => item.metrics.isAllTimeLow)
    : enriched;

  if (state.sortBy === "lowest_near") {
    finalItems.sort((a, b) => {
      if (a.metrics.hasTwoWeeks !== b.metrics.hasTwoWeeks) return a.metrics.hasTwoWeeks ? -1 : 1;
      return a.metrics.ratioToMin - b.metrics.ratioToMin || b.metrics.calc.totalDiscountRate - a.metrics.calc.totalDiscountRate;
    });
  } else if (state.sortBy === "discount_desc") {
    finalItems.sort((a, b) => b.metrics.calc.totalDiscountRate - a.metrics.calc.totalDiscountRate);
  } else if (state.sortBy === "price_asc") {
    finalItems.sort((a, b) => a.metrics.calc.finalPrice - b.metrics.calc.finalPrice);
  }
  return finalItems;
}

function syncControlsUI() {
  const currentSiteObj = state.sites.find((s) => s.id === state.activeSite);
  const title = currentSiteObj?.title || "무신사 가격 추적";
  document.getElementById("brand-title").textContent = title;
  document.title = title;

  const dateStr = state.generatedAt ? state.generatedAt.replace("T", " ").slice(5, 16) : "";
  document.getElementById("last-updated-text").textContent = `${dateStr} 수집`;

  const logoEl = document.getElementById("brand-logo");
  logoEl.innerHTML = getSiteLogoSVG(state.activeSite);
  updateFavicon(state.activeSite);

  const isMusinsaAvailable = state.activeSite === "musinsa" || state.activeSite === "all";
  const grade = getCurrentGrade();

  // Quick pills
  const qGrade = document.getElementById("qpill-grade");
  qGrade.style.display = isMusinsaAvailable ? "inline-flex" : "none";
  document.getElementById("qpill-grade-text").textContent = grade ? grade.name : "등급 선택";
  qGrade.classList.toggle("active", state.settings.gradeLevel > 0);

  const qPoints = document.getElementById("qpill-points");
  const showPointsPill = state.activeSite !== "oliveyoung";
  qPoints.style.display = showPointsPill ? "inline-flex" : "none";
  const ptsName = state.activeSite === "zigzag" ? "마일리지" : "적립금";
  const limitSuffix =
    state.settings.usePoints && state.settings.maxPointsLimit
      ? ` (${Number(state.settings.maxPointsLimit).toLocaleString()}원)`
      : "";
  document.getElementById("qpill-points-text").textContent = `${ptsName} ${state.settings.usePoints ? "ON" : "OFF"}${limitSuffix}`;
  qPoints.classList.toggle("active", state.settings.usePoints);

  const qPre = document.getElementById("qpill-prepoint");
  qPre.style.display = isMusinsaAvailable ? "inline-flex" : "none";
  qPre.querySelector("span").textContent = `선할인 ${state.settings.usePrePoint ? "ON" : "OFF"}`;
  qPre.classList.toggle("active", state.settings.usePrePoint);

  const qPay = document.getElementById("qpill-payment");
  qPay.querySelector("span").textContent = `결제할인 ${state.settings.usePaymentPromo ? "ON" : "OFF"}`;
  qPay.classList.toggle("active", state.settings.usePaymentPromo);

  // Sheet controls
  document.getElementById("sheet-grade-section").style.display = isMusinsaAvailable ? "block" : "none";
  document.getElementById("sheet-prepoint-row").style.display = isMusinsaAvailable ? "flex" : "none";
  document.getElementById("sheet-points-title").textContent =
    state.activeSite === "oliveyoung"
      ? "CJ ONE 포인트 사용"
      : state.activeSite === "zigzag"
        ? "보유 마일리지 사용"
        : "보유 적립금 사용";
  document.getElementById("toggle-points").checked = state.settings.usePoints;
  document.getElementById("toggle-prepoint").checked = state.settings.usePrePoint;
  document.getElementById("toggle-payment").checked = state.settings.usePaymentPromo;
  document.getElementById("points-limit-input").value = state.settings.maxPointsLimit;

  document.querySelectorAll(".grade-btn").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.level) === Number(state.settings.gradeLevel));
  });

  // Search button & box
  const searchOpen = state.searchOpen || Boolean(state.searchQuery);
  document.getElementById("search-collapsible").classList.toggle("open", searchOpen);
  document.getElementById("toggle-search-btn").classList.toggle("active", searchOpen);

  // Persist preferences whenever controls sync
  savePrefs();
  const sortEl = document.getElementById("sort-select");
  if (sortEl) sortEl.value = state.sortBy;

  // View toggle, lowest-only, hide-soldout & discount pills
  document.getElementById("view-list-btn").classList.toggle("active", state.viewMode === "list");
  document.getElementById("view-grid-btn").classList.toggle("active", state.viewMode === "grid");
  document.getElementById("toggle-lowest-only-btn")?.classList.toggle("active", state.lowestOnly);
  document.getElementById("toggle-hide-soldout-btn")?.classList.toggle("active", state.hideSoldOut);
  document.querySelectorAll(".discount-pill").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.minDc) === Number(state.minDiscountPct));
  });
}

function renderSiteTabs() {
  const tabsEl = document.getElementById("site-tabs");
  tabsEl.innerHTML = state.sites
    .map(
      (s) =>
        `<button class="site-tab ${s.id === state.activeSite ? "active" : ""}" data-site="${s.id}" type="button">
          <span class="site-tab-icon">${getSiteLogoSVG(s.id)}</span>
          <span>${s.name}</span>
        </button>`
    )
    .join("");

  tabsEl.querySelectorAll(".site-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeSite = btn.dataset.site;
      state.selectedBrands = null;
      renderSiteTabs();
      renderBrandFilterBar();
      syncControlsUI();
      renderProducts();
    });
  });
}

function renderBrandFilterBar() {
  const bar = document.getElementById("brand-filter-bar");
  if (!bar) return;

  const siteProducts = getSiteProducts();
  const counts = getSiteBrandCounts();

  if (state.selectedBrands !== null) {
    state.selectedBrands = new Set(Array.from(state.selectedBrands).filter((b) => counts.has(b)));
  }

  const isAll = state.selectedBrands === null;
  const brands = Array.from(counts.entries()).sort((a, b) => a[0].localeCompare(b[0], "ko"));

  const pills = [
    `<button class="brand-pill brand-toggle-all" data-brand="__ALL__" type="button" title="${isAll ? "모든 브랜드 선택 해제" : "모든 브랜드 선택"}">
      ${isAll ? "전체 해제" : "전체 선택"} <span class="brand-pill-cnt">${isAll ? brands.length : state.selectedBrands.size}/${brands.length}</span>
    </button>`,
    ...brands.map(([brand, cnt]) => {
      const active = isBrandSelected(brand);
      const safeBrand = escapeHTML(brand);
      return `<button class="brand-pill ${active ? "active" : ""}" data-brand="${safeBrand}" type="button">
          ${safeBrand} <span class="brand-pill-cnt">${cnt}</span>
        </button>`;
    }),
  ];
  bar.innerHTML = pills.join("");

  bar.querySelectorAll(".brand-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.brand;
      if (target === "__ALL__") {
        state.selectedBrands = state.selectedBrands === null ? new Set() : null;
      } else {
        toggleBrandSelection(target);
      }
      renderBrandFilterBar();
      syncControlsUI();
      renderProducts();
    });
  });
}

function renderGradeGrid() {
  const grid = document.getElementById("grade-grid");
  grid.innerHTML = state.grades
    .map(
      (g) => `
        <button class="grade-btn ${g.level === state.settings.gradeLevel ? "active" : ""}" data-level="${g.level}" type="button">
          <div class="grade-btn-name">${g.name}</div>
          <div class="grade-btn-meta">할인 ${formatPct(g.discountRate)} · 적립 ${formatPct(g.saveRate)}</div>
        </button>
      `
    )
    .join("");

  grid.querySelectorAll(".grade-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.settings.gradeLevel = Number(btn.dataset.level);
      syncControlsUI();
      renderProducts();
      if (state.activeDetailProductId) renderDetailSheet();
    });
  });
}

function bindControls() {
  // Toggle search bar
  const searchInput = document.getElementById("search-input");
  const searchClear = document.getElementById("search-clear-btn");
  const syncSearchClear = () => searchClear.classList.toggle("visible", Boolean(state.searchQuery));

  document.getElementById("toggle-search-btn").addEventListener("click", () => {
    state.searchOpen = !state.searchOpen;
    syncControlsUI();
    if (state.searchOpen) searchInput.focus();
  });

  searchInput.addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    syncSearchClear();
    syncControlsUI();
    renderProducts();
  });

  searchClear.addEventListener("click", () => {
    state.searchQuery = "";
    searchInput.value = "";
    syncSearchClear();
    syncControlsUI();
    renderProducts();
    searchInput.focus();
  });

  // Lowest-only & hide-soldout filter toggles
  document.getElementById("toggle-lowest-only-btn").addEventListener("click", () => {
    state.lowestOnly = !state.lowestOnly;
    syncControlsUI();
    renderProducts();
  });

  document.getElementById("toggle-hide-soldout-btn").addEventListener("click", () => {
    state.hideSoldOut = !state.hideSoldOut;
    syncControlsUI();
    renderProducts();
  });

  // One-touch minimum discount rate pills
  document.querySelectorAll(".discount-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      const val = Number(btn.dataset.minDc) || 0;
      state.minDiscountPct = state.minDiscountPct === val && val !== 0 ? 0 : val;
      syncControlsUI();
      renderProducts();
    });
  });

  // Sort & View mode
  document.getElementById("sort-select").addEventListener("change", (e) => {
    state.sortBy = e.target.value;
    savePrefs();
    renderProducts();
  });

  document.getElementById("view-list-btn").addEventListener("click", () => {
    state.viewMode = "list";
    syncControlsUI();
    renderProducts();
  });

  document.getElementById("view-grid-btn").addEventListener("click", () => {
    state.viewMode = "grid";
    syncControlsUI();
    renderProducts();
  });

  // Swipe-down to close on mobile bottom sheets (handle + header drag area)
  const bindSheetSwipeToClose = (backdropEl, onClose) => {
    if (!backdropEl) return;
    const sheetEl = backdropEl.querySelector(".sheet");
    if (!sheetEl) return;
    const dragZones = sheetEl.querySelectorAll(".sheet-handle, .sheet-header");

    let startY = 0;
    let startTime = 0;
    let deltaY = 0;
    let isTracking = false;

    const onTouchStart = (e) => {
      if (!backdropEl.classList.contains("open")) return;
      if (e.touches.length !== 1) return;
      if (e.target.closest("button, a, input, select, textarea")) return;
      const isHandle = Boolean(e.target.closest(".sheet-handle"));
      if (!isHandle && sheetEl.scrollTop > 0) return;
      startY = e.touches[0].clientY;
      startTime = Date.now();
      deltaY = 0;
      isTracking = true;
    };

    const onTouchMove = (e) => {
      if (!isTracking || e.touches.length !== 1) return;
      const diff = e.touches[0].clientY - startY;
      if (diff <= 0) {
        deltaY = 0;
        sheetEl.style.transform = "";
        return;
      }
      e.preventDefault();
      deltaY = diff;
      sheetEl.classList.add("dragging");
      sheetEl.style.transform = `translateY(${deltaY}px)`;
    };

    const onTouchEnd = () => {
      if (!isTracking) return;
      isTracking = false;
      sheetEl.classList.remove("dragging");
      const elapsed = Math.max(1, Date.now() - startTime);
      const velocity = deltaY / elapsed;
      const shouldClose = deltaY >= 90 || (deltaY >= 40 && velocity >= 0.45);
      deltaY = 0;
      if (shouldClose) {
        onClose();
        sheetEl.style.transform = "";
      } else {
        sheetEl.style.transform = "";
      }
    };

    dragZones.forEach((zone) => {
      zone.addEventListener("touchstart", onTouchStart, { passive: true });
      zone.addEventListener("touchmove", onTouchMove, { passive: false });
      zone.addEventListener("touchend", onTouchEnd);
      zone.addEventListener("touchcancel", onTouchEnd);
    });
  };

  // Settings Sheet
  const settingsSheet = document.getElementById("settings-sheet");
  const openSettings = () => {
    settingsSheet.classList.add("open");
    document.body.classList.add("sheet-open");
  };
  const closeSettings = () => {
    settingsSheet.classList.remove("open");
    if (!state.activeDetailProductId) document.body.classList.remove("sheet-open");
  };
  bindSheetSwipeToClose(settingsSheet, closeSettings);

  document.getElementById("qpill-grade").addEventListener("click", openSettings);
  document.getElementById("open-settings-sheet-btn").addEventListener("click", openSettings);
  document.getElementById("close-settings-sheet-btn").addEventListener("click", closeSettings);
  document.getElementById("apply-settings-btn").addEventListener("click", closeSettings);
  settingsSheet.addEventListener("click", (e) => {
    if (e.target === settingsSheet) closeSettings();
  });

  // Quick benefit toggles
  const refreshAll = () => {
    syncControlsUI();
    renderProducts();
    if (state.activeDetailProductId) renderDetailSheet();
  };

  document.getElementById("qpill-points").addEventListener("click", () => {
    state.settings.usePoints = !state.settings.usePoints;
    refreshAll();
  });
  document.getElementById("qpill-prepoint").addEventListener("click", () => {
    state.settings.usePrePoint = !state.settings.usePrePoint;
    refreshAll();
  });
  document.getElementById("qpill-payment").addEventListener("click", () => {
    state.settings.usePaymentPromo = !state.settings.usePaymentPromo;
    refreshAll();
  });

  document.getElementById("toggle-points").addEventListener("change", (e) => {
    state.settings.usePoints = e.target.checked;
    refreshAll();
  });
  document.getElementById("points-limit-input").addEventListener("input", (e) => {
    state.settings.maxPointsLimit = e.target.value.trim();
    refreshAll();
  });
  document.getElementById("toggle-prepoint").addEventListener("change", (e) => {
    state.settings.usePrePoint = e.target.checked;
    refreshAll();
  });
  document.getElementById("toggle-payment").addEventListener("change", (e) => {
    state.settings.usePaymentPromo = e.target.checked;
    refreshAll();
  });

  // Detail Sheet Close
  const detailSheet = document.getElementById("detail-sheet");
  document.getElementById("close-detail-sheet-btn").addEventListener("click", closeDetailSheet);
  detailSheet.addEventListener("click", (e) => {
    if (e.target === detailSheet) closeDetailSheet();
  });
  bindSheetSwipeToClose(detailSheet, closeDetailSheet);

  // Add Product Sheet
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
      feedback.textContent = "무신사 · 올리브영 · 지그재그 상품 링크 또는 공유 링크를 입력해 주세요.";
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

  // ESC key closes open sheets
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeDetailSheet();
      closeSettings();
      closeAdd();
    }
  });
}

function renderSiteAlerts() {
  const el = document.getElementById("site-alert-container");
  if (!el) return;
  const banners = [];
  Object.entries(state.siteAlerts || {}).forEach(([siteId, info]) => {
    if (state.activeSite !== "all" && state.activeSite !== siteId) return;
    if (info && info.expired) {
      banners.push(
        `<div class="site-alert-banner expired"><span>⚠️</span><div><strong>세션 만료 경고:</strong> ${escapeHTML(info.message)}</div></div>`
      );
    }
  });
  el.innerHTML = banners.join("");
}

function renderProducts() {
  renderSiteAlerts();
  const container = document.getElementById("products-container");
  container.className = `products-feed ${state.viewMode === "grid" ? "grid-mode" : "list-mode"}`;

  const items = getFilteredProducts();
  document.getElementById("toolbar-count").textContent = `상품 ${items.length}개`;

  if (items.length === 0) {
    const isNoneBrand = state.selectedBrands !== null && state.selectedBrands.size === 0;
    const emptyTitle = isNoneBrand
      ? "선택된 브랜드가 없습니다"
      : state.lowestOnly
        ? "현재 역대 최저가인 상품이 없습니다"
        : "조건에 맞는 상품이 없습니다";
    const emptySub = isNoneBrand
      ? "상단에서 보고 싶은 브랜드를 선택하거나 전체 선택을 눌러주세요."
      : state.lowestOnly
        ? "역대 최저가 판정은 2주(14일) 이상 실측 데이터가 축적된 상품부터 활성화됩니다."
        : "다른 검색어나 브랜드, 할인율 필터를 조정해 보세요.";
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-title">${emptyTitle}</div>
        <div class="empty-sub">${emptySub}</div>
        <button class="icon-pill-btn primary" id="reset-filters-btn" type="button">필터 초기화</button>
      </div>
    `;
    document.getElementById("reset-filters-btn")?.addEventListener("click", () => {
      state.searchQuery = "";
      state.selectedBrands = null;
      state.lowestOnly = false;
      state.hideSoldOut = false;
      state.minDiscountPct = 0;
      const si = document.getElementById("search-input");
      if (si) si.value = "";
      document.getElementById("search-clear-btn")?.classList.remove("visible");
      renderBrandFilterBar();
      syncControlsUI();
      renderProducts();
    });
    return;
  }

  container.innerHTML = items.map(({ product, metrics }) => buildCompactCardHTML(product, metrics)).join("");

  container.querySelectorAll("[data-open-detail]").forEach((card) => {
    card.addEventListener("click", () => {
      openDetailSheet(card.dataset.openDetail);
    });
  });
}

function buildCompactCardHTML(product, metrics) {
  const { calc, signal, priceDiff } = metrics;
  const isMusinsa = product.site === "musinsa";
  const hints = [];
  const ptsShortLabel = product.site === "musinsa" ? "적립금" : product.site === "zigzag" ? "마일리지" : "포인트";
  if (calc.usedPoints > 0) hints.push(`${ptsShortLabel} ${formatKRW(calc.usedPoints)}`);
  if (calc.appliedPromo) hints.push(`${calc.appliedPromo.label} -${formatKRW(calc.paymentDiscount)}`);
  if (calc.couponDiscount > 0) hints.push(`쿠폰 -${formatKRW(calc.couponDiscount)}`);

  const safeBrand = escapeHTML(product.brand);
  const safeName = escapeHTML(product.name);
  const safeSoldOut = escapeHTML(product.soldOutLabel || "품절");

  const imgHTML = product.image
    ? `<img src="${escapeHTML(product.image)}" alt="${safeName}" loading="lazy" />`
    : `<div style="width:100%;height:100%;display:grid;place-items:center;font-size:11px;color:var(--text-muted);">${safeBrand}</div>`;

  const soldOutOverlay = product.isSoldOut
    ? `<div class="soldout-overlay"><span class="soldout-pill">${safeSoldOut}</span></div>`
    : "";

  let diffHTML = "";
  if (priceDiff < 0) {
    diffHTML = `<span class="price-diff price-diff-down">▼ -${formatKRW(Math.abs(priceDiff))}</span>`;
  } else if (priceDiff > 0) {
    diffHTML = `<span class="price-diff price-diff-up">▲ +${formatKRW(priceDiff)}</span>`;
  }

  return `
    <article class="compact-card ${product.isSoldOut ? "sold-out" : ""}" data-open-detail="${escapeHTML(product.id)}">
      <div class="cc-thumb">
        <span class="cc-site-dot">${getSiteLogoSVG(product.site)}</span>
        ${imgHTML}
        ${soldOutOverlay}
      </div>
      <div class="cc-body">
        <div class="cc-top-row">
          <span class="cc-brand">${safeBrand}</span>
          <span class="signal-badge ${signal.cls}">${escapeHTML(signal.label)}</span>
        </div>
        <div class="cc-name">${safeName}</div>
        <div class="cc-price-row">
          ${calc.totalDiscountRate > 0 ? `<span class="cc-pct">${calc.totalDiscountRate}%</span>` : ""}
          <span class="cc-price">${formatKRW(calc.finalPrice)}</span>
          ${calc.normalPrice > calc.finalPrice ? `<span class="cc-strike">${formatKRW(calc.normalPrice)}</span>` : ""}
          ${diffHTML}
        </div>
        ${hints.length ? `<div class="cc-meta">${escapeHTML(hints.join(" · "))}</div>` : ""}
      </div>
      <div class="cc-chevron" aria-hidden="true">›</div>
    </article>
  `;
}

/* ===== Detail Bottom Sheet (방식 A) ===== */
function openDetailSheet(productId) {
  state.activeDetailProductId = productId;
  renderDetailSheet();
  const detailSheet = document.getElementById("detail-sheet");
  const sheetBox = detailSheet?.querySelector(".sheet");
  if (sheetBox) sheetBox.scrollTop = 0;
  detailSheet.classList.add("open");
  document.body.classList.add("sheet-open");
}

function closeDetailSheet() {
  state.activeDetailProductId = null;
  document.getElementById("detail-sheet").classList.remove("open");
  document.body.classList.remove("sheet-open");
  if (state.detailChart) {
    state.detailChart.destroy();
    state.detailChart = null;
  }
}

function getDailyLowestHistory(product, calcSettings) {
  const history = product.history || [];
  const byDate = new Map();
  history.forEach((h) => {
    const dateKey = h.date;
    if (!dateKey) return;
    const eff = calculateEffectivePrice(product, calcSettings, h).finalPrice;
    const existing = byDate.get(dateKey);
    if (!existing || eff <= existing.finalPrice) {
      byDate.set(dateKey, { snapshot: h, finalPrice: eff });
    }
  });
  return Array.from(byDate.values());
}

function getSelectedSnapshot(product, dailyHistory) {
  const selectedIdx = state.selectedHistoryDateByProduct[product.id];
  if (selectedIdx === null || selectedIdx === undefined) return null;
  if (selectedIdx < 0 || selectedIdx >= dailyHistory.length) return null;
  return dailyHistory[selectedIdx]?.snapshot || null;
}

function renderDetailSheet() {
  const product = state.products.find((p) => p.id === state.activeDetailProductId);
  if (!product) return;

  if (state.detailChart) {
    state.detailChart.destroy();
    state.detailChart = null;
  }

  document.getElementById("detail-site-chip").innerHTML = getSiteLogoSVG(product.site);
  document.getElementById("detail-sheet-title").textContent = `${product.brand} · ${product.siteName}`;
  document.getElementById("detail-ext-link").href = product.url;

  const calcSettings = getCalcSettings();
  const dailyHistory = getDailyLowestHistory(product, calcSettings);
  const currCalc = calculateEffectivePrice(product, calcSettings, null);
  const currEff = currCalc.finalPrice;
  const activeSnapshot = getSelectedSnapshot(product, dailyHistory);
  const calc = activeSnapshot ? calculateEffectivePrice(product, calcSettings, activeSnapshot) : currCalc;
  const grade = calcSettings.grade;
  const isMusinsa = product.site === "musinsa";
  const selectedIdx = state.selectedHistoryDateByProduct[product.id];
  const hasExplicitSelection =
    selectedIdx !== undefined && selectedIdx !== null && selectedIdx >= 0 && selectedIdx < dailyHistory.length;
  const latestIdx = Math.max(0, dailyHistory.length - 1);
  const activeIdx = hasExplicitSelection ? selectedIdx : latestIdx;
  const activeTab = state.activeCardTabByProduct[product.id] || "chart";

  const effectiveSeries = dailyHistory.map((item) => item.finalPrice);
  const allPrices = effectiveSeries.length ? [...effectiveSeries, currEff] : [currEff];
  const minEff = Math.min(...allPrices);
  const maxEff = Math.max(...allPrices);

  const chips = [];
  const ptsChipLabel = product.site === "musinsa" ? "적립금" : product.site === "zigzag" ? "마일리지" : "포인트";
  if (calc.usedPoints > 0) {
    chips.push(`<span class="chip chip-blue">${ptsChipLabel} ${formatKRW(calc.usedPoints)} 필요</span>`);
  }
  if (calc.appliedPromo) {
    chips.push(`<span class="chip chip-green">${calc.appliedPromo.label} -${formatKRW(calc.paymentDiscount)}</span>`);
  }
  if (calc.estimatedEarnPoints > 0) {
    chips.push(`<span class="chip chip-amber">적립 약 +${formatKRW(calc.estimatedEarnPoints)}</span>`);
  }
  if (isMusinsa && calc.isLimitedDc) {
    chips.push(`<span class="chip chip-gray">등급할인 제외</span>`);
  }

  const eligiblePromoCount = calc.promos.filter((p) => p.eligible).length;
  const promosHTML =
    calc.promos.length === 0
      ? `<div style="font-size:12px;color:var(--text-muted);padding:10px 4px;">현재 등록된 결제수단 즉시할인이 없습니다.</div>`
      : calc.promos
          .map((promo) => {
            const isSelected = calc.appliedPromo && calc.appliedPromo.code === promo.code;
            const dateRange = promo.endDate ? `~${formatShortDate(promo.endDate)}` : "";
            return `
              <div class="promo-item ${isSelected ? "selected" : ""} ${promo.eligible ? "" : "ineligible"}" data-detail-promo="${escapeHTML(promo.code)}">
                <div class="promo-left">
                  ${promo.logoUrl ? `<img class="promo-logo" src="${escapeHTML(promo.logoUrl)}" alt="${escapeHTML(promo.payKindName || promo.label)}" />` : ""}
                  <div>
                    <div class="promo-name">${escapeHTML(promo.label)}</div>
                    <div class="promo-cond">${escapeHTML(promo.conditionText)} ${dateRange ? `· ${dateRange}` : ""}</div>
                  </div>
                </div>
                <div class="promo-right">
                  ${
                    promo.eligible
                      ? `<div class="promo-dc">-${formatKRW(promo.discountAmount)}</div>
                         <div class="promo-tag">${isSelected ? "적용 중" : "선택 가능"}</div>`
                      : `<div class="promo-shortfall">${formatKRW(promo.shortfall)} 부족</div>
                         <div style="font-size:10px;color:var(--text-muted);">조건 미달</div>`
                  }
                </div>
              </div>
            `;
          })
          .join("");

  const latestDailyItem = dailyHistory[dailyHistory.length - 1];
  const latestDiffersFromCurrent = Boolean(latestDailyItem && latestDailyItem.finalPrice !== currEff);
  const dateChipsHTML =
    dailyHistory
      .map((item, idx) => {
        const isLatest = idx === dailyHistory.length - 1;
        const isSelected = hasExplicitSelection ? idx === activeIdx : isLatest && !latestDiffersFromCurrent;
        const label = `${formatShortDate(item.snapshot.date)}${isLatest && !latestDiffersFromCurrent ? " 현재" : ""}`;
        const dataIdx = isLatest && !latestDiffersFromCurrent ? "LATEST" : idx;
        return `<button class="date-chip ${isSelected ? "active" : ""}" data-detail-idx="${dataIdx}" type="button">${label}</button>`;
      })
      .join("") +
    (latestDiffersFromCurrent
      ? `<button class="date-chip ${!hasExplicitSelection ? "active" : ""}" data-detail-idx="LATEST" type="button">현재</button>`
      : "");

  const soldOutBannerHTML = product.isSoldOut
    ? `<div class="soldout-banner">🚫 현재 <strong>${escapeHTML(product.soldOutLabel || "품절")}</strong> 상태인 상품입니다.</div>`
    : "";

  const historyBannerHTML = activeSnapshot
    ? `
      <div class="history-banner">
        <div class="history-banner-text">
          <strong>📅 ${escapeHTML(activeSnapshot.date)}${activeSnapshot.slot ? ` (${escapeHTML(activeSnapshot.slot)})` : ""} 당시 할인 조건</strong>
          ${activeSnapshot.note ? `<span>${escapeHTML(activeSnapshot.note)}</span>` : ""}
        </div>
        <button class="reset-pill" id="detail-reset-history" type="button">현재로</button>
      </div>
    `
    : "";

  const body = document.getElementById("detail-sheet-body");
  body.innerHTML = `
    ${soldOutBannerHTML}
    ${historyBannerHTML}

    <div class="detail-hero">
      <div class="detail-thumb">
        ${product.image ? `<img src="${escapeHTML(product.image)}" alt="${escapeHTML(product.name)}" />` : ""}
      </div>
      <div class="detail-summary">
        <div class="detail-brand-row">
          <span class="brand-tag-pill">${escapeHTML(product.brand)}</span>
          ${product.updatedAt ? `<span style="font-size:11px;color:var(--text-muted);">확인 ${escapeHTML(product.updatedAt.replace("T", " ").slice(5, 16))}</span>` : ""}
        </div>
        <div class="detail-name">${escapeHTML(product.name)}</div>
        <div class="price-caption">${activeSnapshot ? `${formatShortDate(activeSnapshot.date)} 당시 체감 최저가` : "내 조건 기준 체감 최저가"}</div>
        <div class="price-row">
          ${calc.totalDiscountRate > 0 ? `<span class="price-pct">${calc.totalDiscountRate}%</span>` : ""}
          <span class="price-final">${formatKRW(calc.finalPrice)}</span>
          ${calc.normalPrice > calc.finalPrice ? `<span class="price-strike">${formatKRW(calc.normalPrice)}</span>` : ""}
        </div>
      </div>
    </div>

    ${chips.length ? `<div class="badge-strip">${chips.join("")}</div>` : ""}

    <div class="card-tabs">
      <button class="card-tab-btn ${activeTab === "chart" ? "active" : ""}" data-detail-tab="chart" type="button">가격 추이</button>
      <button class="card-tab-btn ${activeTab === "breakdown" ? "active" : ""}" data-detail-tab="breakdown" type="button">할인 상세</button>
      <button class="card-tab-btn ${activeTab === "payment" ? "active" : ""}" data-detail-tab="payment" type="button">결제할인 (${eligiblePromoCount}/${calc.promos.length})</button>
    </div>

    <div class="tab-panel ${activeTab === "chart" ? "active" : ""}">
      <div class="kpi-row">
        <div class="kpi-box"><div class="kpi-label">역대 최저</div><div class="kpi-val low">${formatKRW(minEff)}</div></div>
        <div class="kpi-box"><div class="kpi-label">현재 체감가</div><div class="kpi-val curr">${formatKRW(currEff)}</div></div>
        <div class="kpi-box"><div class="kpi-label">최고</div><div class="kpi-val">${formatKRW(maxEff)}</div></div>
      </div>
      <div class="date-chips">${dateChipsHTML}</div>
      <div class="chart-wrap"><canvas id="detail-chart-canvas"></canvas></div>
    </div>

    <div class="tab-panel ${activeTab === "breakdown" ? "active" : ""}">
      <div class="breakdown-card">
        <ul class="breakdown-list">
          <li>
            <span>정가 / 판매가</span>
            <span>${calc.normalPrice > calc.salePrice ? `<s style="color:var(--text-muted);margin-right:6px;">${formatKRW(calc.normalPrice)}</s>` : ""}<strong>${formatKRW(calc.salePrice)}</strong></span>
          </li>
          ${
            isMusinsa
              ? `<li class="${calc.gradeDiscountEligible ? "" : "disabled"}">
                  <span>등급 할인 (${grade.name} ${calc.gradeDiscountEligible ? formatPct(grade.discountRate) : "불가"})</span>
                  <span class="${calc.gradeDiscount > 0 ? "val-minus" : ""}">${calc.gradeDiscount > 0 ? `-${formatKRW(calc.gradeDiscount)}` : "0원"}</span>
                </li>`
              : ""
          }
          <li class="${calc.couponDiscount > 0 ? "" : "disabled"}">
            <span>상품 쿠폰 ${calc.isLimitedCoupon && calc.couponDiscount === 0 ? "(불가)" : ""}</span>
            <span class="${calc.couponDiscount > 0 ? "val-minus" : ""}">${calc.couponDiscount > 0 ? `-${formatKRW(calc.couponDiscount)}` : "0원"}</span>
          </li>
          ${
            isMusinsa
              ? `<li class="${calc.prePointEligible && calcSettings.usePrePoint ? "" : "disabled"}">
                  <span>적립금 선할인 ${calc.isPrePoint ? `(${formatPct(grade.saveRate)})` : "(불가)"}</span>
                  <span class="${calc.prePointDiscount > 0 ? "val-minus" : ""}">${calc.prePointDiscount > 0 ? `-${formatKRW(calc.prePointDiscount)}` : "0원"}</span>
                </li>`
              : ""
          }
          <li class="${calc.pointsEligible && calcSettings.usePoints ? "" : "disabled"}">
            <span>${product.site === "musinsa" ? "보유 적립금" : product.site === "oliveyoung" ? "CJ ONE 포인트" : "보유 마일리지"} ${calc.pointsEligible ? `(최대 ${formatPct(calc.maxUsePointRate)})` : "(불가)"}</span>
            <span class="${calc.usedPoints > 0 ? "val-minus" : ""}">${calc.usedPoints > 0 ? `-${formatKRW(calc.usedPoints)}` : calc.pointsEligible ? `0원 (한도 ${formatKRW(calc.maxUsablePoints)})` : "0원"}</span>
          </li>
          <li class="breakdown-divider"></li>
          <li>
            <span>결제수단 적용 전</span>
            <span class="val-info">${formatKRW(calc.amountBeforePayPromo)}</span>
          </li>
          <li class="${calc.appliedPromo ? "" : "disabled"}">
            <span>결제수단 할인 ${calc.appliedPromo ? `(${calc.appliedPromo.label})` : ""}</span>
            <span class="${calc.paymentDiscount > 0 ? "val-minus" : ""}">${calc.paymentDiscount > 0 ? `-${formatKRW(calc.paymentDiscount)}` : "0원"}</span>
          </li>
        </ul>
      </div>
    </div>

    <div class="tab-panel ${activeTab === "payment" ? "active" : ""}">
      <div class="promo-list">${promosHTML}</div>
    </div>
  `;

  // Bind Detail Sheet events
  body.querySelectorAll("[data-detail-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeCardTabByProduct[product.id] = btn.dataset.detailTab;
      renderDetailSheet();
    });
  });

  body.querySelectorAll("[data-detail-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const val = btn.dataset.detailIdx;
      state.selectedHistoryDateByProduct[product.id] = val === "LATEST" ? null : Number(val);
      renderDetailSheet();
    });
  });

  document.getElementById("detail-reset-history")?.addEventListener("click", () => {
    state.selectedHistoryDateByProduct[product.id] = null;
    renderDetailSheet();
  });

  body.querySelectorAll("[data-detail-promo]").forEach((el) => {
    el.addEventListener("click", () => {
      if (el.classList.contains("ineligible")) return;
      const code = el.dataset.detailPromo;
      const current = state.settings.selectedPromoCodeByProduct[product.id];
      state.settings.selectedPromoCodeByProduct[product.id] = current === code ? "NONE" : code;
      renderProducts();
      renderDetailSheet();
    });
  });

  if (activeTab === "chart") {
    renderDetailChart(product, dailyHistory, hasExplicitSelection ? activeIdx : latestIdx, latestDiffersFromCurrent);
  }
}

function renderDetailChart(product, dailyHistory, activeIdx, latestDiffersFromCurrent) {
  const labels = dailyHistory.map((item) => formatShortDate(item.snapshot.date));
  const saleSeries = dailyHistory.map((item) => item.snapshot.salePrice);
  const effectiveSeries = dailyHistory.map((item) => item.finalPrice);

  const pointRadii = dailyHistory.map((_, idx) => (idx === activeIdx ? 7 : 4));
  const pointColors = dailyHistory.map((_, idx) => (idx === activeIdx ? "#3182f6" : "#f04452"));

  const ctx = document.getElementById("detail-chart-canvas");
  if (!ctx) return;

  state.detailChart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "체감 최저가",
          data: effectiveSeries,
          borderColor: "#f04452",
          backgroundColor: "rgba(240, 68, 82, 0.08)",
          borderWidth: 2.5,
          tension: 0.3,
          fill: true,
          pointRadius: pointRadii,
          pointHoverRadius: 8,
          pointBackgroundColor: pointColors,
        },
        {
          label: "기본 판매가",
          data: saleSeries,
          borderColor: "#b0b8c1",
          borderDash: [4, 4],
          borderWidth: 1.5,
          tension: 0.3,
          fill: false,
          pointRadius: 2.5,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      animations: { colors: false, x: false, y: false },
      transitions: { active: { animation: { duration: 0 } } },
      interaction: { mode: "index", intersect: false },
      onClick: (_evt, elements) => {
        if (!elements || !elements.length) return;
        const idx = elements[0].index;
        if (idx < 0 || idx >= dailyHistory.length) return;
        const isLatest = idx === dailyHistory.length - 1;
        state.selectedHistoryDateByProduct[product.id] = isLatest && !latestDiffersFromCurrent ? null : idx;
        renderDetailSheet();
      },
      plugins: {
        legend: {
          position: "top",
          align: "end",
          labels: { boxWidth: 10, font: { size: 11 }, usePointStyle: true },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${formatKRW(ctx.parsed.y)}`,
            afterBody: (items) => {
              const idx = items[0]?.dataIndex;
              const h = dailyHistory[idx]?.snapshot;
              return h?.note ? `\n${h.note}` : "";
            },
          },
        },
      },
      scales: {
        y: {
          grid: { color: "#f2f4f6" },
          ticks: {
            font: { size: 10 },
            maxTicksLimit: 5,
            callback: (val) => `${Math.round(Number(val) / 1000)}천`,
          },
        },
        x: {
          grid: { display: false },
          ticks: { font: { size: 11 } },
        },
      },
    },
  });
}

init().catch((err) => {
  console.error(err);
  document.getElementById("products-container").innerHTML = `
    <div style="padding:28px;text-align:center;color:#f04452;background:#fff;border-radius:16px;">
      데이터를 불러오지 못했습니다. (${escapeHTML(err.message)})
    </div>
  `;
});
