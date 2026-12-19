/**
 * Multi-site lowest-price calculation engine (Musinsa, Olive Young, extensible)
 */

export function formatKRW(n) {
  return `${Math.round(n || 0).toLocaleString("ko-KR")}원`;
}

export function formatShortDate(isoStr) {
  if (!isoStr) return "";
  const m = isoStr.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return isoStr;
  return `${m[2]}.${m[3]}`;
}

/**
 * Evaluate a single product snapshot under the user's benefit settings.
 *
 * @param {object} product - normalized product object from products.json
 * @param {object} settings - { grade, usePoints, maxPointsLimit, usePrePoint, usePaymentPromo, selectedPromoCodeByProduct }
 * @param {object} [overrideSnapshot] - optional historical snapshot entry from product.history[]
 */
export function calculateEffectivePrice(product, settings, overrideSnapshot = null) {
  const p = product.pricing;
  const salePrice = overrideSnapshot ? overrideSnapshot.salePrice : p.salePrice;
  const isLimitedDc =
    overrideSnapshot && typeof overrideSnapshot.isLimitedDc === "boolean"
      ? overrideSnapshot.isLimitedDc
      : p.isLimitedDc;
  const isLimitedCoupon =
    overrideSnapshot && typeof overrideSnapshot.isLimitedCoupon === "boolean"
      ? overrideSnapshot.isLimitedCoupon
      : p.isLimitedCoupon;
  const isPrePoint =
    overrideSnapshot && typeof overrideSnapshot.isPrePoint === "boolean"
      ? overrideSnapshot.isPrePoint
      : p.isPrePoint;
  const maxUsePointRate =
    overrideSnapshot && typeof overrideSnapshot.maxUsePointRate === "number"
      ? overrideSnapshot.maxUsePointRate
      : p.maxUsePointRate;

  const floor10 = (n) => Math.floor(Math.max(0, n) / 10) * 10;

  // 1. Coupon discount
  let couponDiscount = 0;
  if (overrideSnapshot) {
    couponDiscount =
      typeof overrideSnapshot.couponDcPrice === "number"
        ? overrideSnapshot.couponDcPrice
        : Math.max(0, overrideSnapshot.salePrice - overrideSnapshot.couponPrice);
  } else if (p.couponDiscount && p.couponDcPrice > 0) {
    couponDiscount = p.couponDcPrice;
  }
  const afterCoupon = Math.max(0, salePrice - couponDiscount);

  // 2. Member grade discount (Musinsa: applied on coupon-discounted price, floored to 10원)
  const grade = settings.grade || { level: 0, name: "비회원", discountRate: 0, saveRate: 0 };
  const gradeDiscountEligible = product.site === "musinsa" && !isLimitedDc && grade.discountRate > 0;
  const gradeDiscount = gradeDiscountEligible ? floor10(afterCoupon * grade.discountRate) : 0;
  const afterGrade = Math.max(0, afterCoupon - gradeDiscount);

  // 3. Reward points / mileage usage
  // - Musinsa: applied after grade discount, floored to 10원
  // - Zigzag: applied on salePrice (before coupon), floored to 10원 (e.g. 29,900 * 3% = 897 -> 890원)
  const isRestictedUsePoint = overrideSnapshot
    ? typeof overrideSnapshot.isRestictedUsePoint === "boolean"
      ? overrideSnapshot.isRestictedUsePoint
      : maxUsePointRate <= 0
    : Boolean(p.isRestictedUsePoint);
  const pointsEligible = !isRestictedUsePoint && maxUsePointRate > 0;
  const maxUsablePoints = pointsEligible
    ? product.site === "musinsa"
      ? floor10(afterGrade * maxUsePointRate)
      : product.site === "zigzag"
        ? floor10(salePrice * maxUsePointRate)
        : Math.floor(afterGrade * maxUsePointRate)
    : 0;

  let usedPoints = 0;
  if (settings.usePoints && pointsEligible) {
    if (
      settings.maxPointsLimit !== null &&
      settings.maxPointsLimit !== "" &&
      !Number.isNaN(Number(settings.maxPointsLimit))
    ) {
      const cap = Math.max(0, Number(settings.maxPointsLimit));
      const needsFloor10 = product.site === "musinsa" || product.site === "zigzag";
      usedPoints = Math.min(maxUsablePoints, needsFloor10 ? floor10(cap) : cap);
    } else {
      usedPoints = maxUsablePoints;
    }
  }
  const afterPoints = Math.max(0, afterGrade - usedPoints);

  // 4. Pre-point discount (Musinsa: applied after points usage, floored to 10원 + product base savePoint)
  const baseSavePoint =
    overrideSnapshot && typeof overrideSnapshot.baseSavePoint === "number"
      ? overrideSnapshot.baseSavePoint
      : Number(p.baseSavePoint || 0);
  const prePointEligible = product.site === "musinsa" && isPrePoint && (grade.saveRate > 0 || baseSavePoint > 0);
  const prePointDiscount =
    settings.usePrePoint && prePointEligible
      ? floor10(afterPoints * grade.saveRate) + baseSavePoint
      : 0;

  const amountBeforePayPromo = Math.max(0, afterPoints - prePointDiscount);

  // Evaluate payment promotions (from snapshot if inspecting history)
  const rawPromos =
    overrideSnapshot && Array.isArray(overrideSnapshot.paymentPromotions)
      ? overrideSnapshot.paymentPromotions
      : product.paymentPromotions || [];

  const promos = rawPromos.map((promo) => {
    const eligible = amountBeforePayPromo >= promo.minAmount;
    const shortfall = eligible ? 0 : promo.minAmount - amountBeforePayPromo;
    return {
      ...promo,
      eligible,
      shortfall,
    };
  });

  let appliedPromo = null;
  if (settings.usePaymentPromo) {
    const manualCode = settings.selectedPromoCodeByProduct?.[product.id];
    if (manualCode && manualCode !== "AUTO" && manualCode !== "NONE") {
      const found = promos.find((pr) => pr.code === manualCode && pr.eligible);
      if (found) appliedPromo = found;
    } else if (manualCode !== "NONE") {
      const eligiblePromos = promos.filter((pr) => pr.eligible);
      if (eligiblePromos.length > 0) {
        eligiblePromos.sort((a, b) => b.discountAmount - a.discountAmount || a.minAmount - b.minAmount);
        appliedPromo = eligiblePromos[0];
      }
    }
  }

  const paymentDiscount = appliedPromo ? appliedPromo.discountAmount : 0;
  const finalPrice = Math.max(0, amountBeforePayPromo - paymentDiscount);

  const baseNormal = p.normalPrice || salePrice;
  const totalDiscountRate = baseNormal > 0 ? Math.round(((baseNormal - finalPrice) / baseNormal) * 100) : 0;

  const estimatedEarnPoints =
    product.site === "musinsa" &&
    !p.isLimitedPoint &&
    (grade.saveRate > 0 || baseSavePoint > 0) &&
    !(settings.usePrePoint && prePointEligible)
      ? floor10(afterPoints * grade.saveRate) + baseSavePoint
      : 0;

  return {
    normalPrice: baseNormal,
    salePrice,
    couponDiscount,
    isLimitedDc,
    isLimitedCoupon,
    gradeDiscountEligible,
    gradeDiscount,
    isPrePoint,
    baseSavePoint,
    prePointEligible,
    prePointDiscount,
    pointsEligible,
    maxUsePointRate,
    maxUsablePoints,
    usedPoints,
    amountBeforePayPromo,
    promos,
    appliedPromo,
    paymentDiscount,
    finalPrice,
    totalDiscountRate,
    estimatedEarnPoints,
  };
}
