/**
 * Mobile bottom sheet swipe-down to close gesture helper.
 */
export function bindSheetSwipeToClose(backdropEl, onClose) {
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
}
