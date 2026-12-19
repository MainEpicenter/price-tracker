import { calculateEffectivePrice, formatKRW, formatShortDate } from "./calculator.js?v=20261220d";

/**
 * Group product history by date and pick the lowest effective-price snapshot per day.
 */
export function getDailyLowestHistory(product, calcSettings) {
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

/**
 * Render the Chart.js price history line chart inside the detail sheet.
 */
export function createDetailChart({
  canvasEl,
  dailyHistory,
  activeIdx,
  latestDiffersFromCurrent,
  onSelectIdx,
}) {
  if (!canvasEl) return null;

  const labels = dailyHistory.map((item) => formatShortDate(item.snapshot.date));
  const saleSeries = dailyHistory.map((item) => item.snapshot.salePrice);
  const effectiveSeries = dailyHistory.map((item) => item.finalPrice);

  const pointRadii = dailyHistory.map((_, idx) => (idx === activeIdx ? 7 : 4));
  const pointColors = dailyHistory.map((_, idx) => (idx === activeIdx ? "#3182f6" : "#f04452"));

  return new Chart(canvasEl, {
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
        onSelectIdx(isLatest && !latestDiffersFromCurrent ? null : idx);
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
