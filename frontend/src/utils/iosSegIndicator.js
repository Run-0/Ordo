/**
 * Pure iOS sliding segmented control indicator directive (`v-ios-slide`).
 * Measures the active child (.active / .on / [aria-selected="true"]) and glides
 * a smooth spring-eased thumb behind it with zero external dependencies.
 */
const stateMap = new WeakMap();

function findActiveChild(el) {
  const children = Array.from(el.children).filter(
    (node) => !node.classList.contains('ios-seg-thumb'),
  );
  return (
    children.find((node) => node.classList.contains('active') || node.classList.contains('on'))
    || children.find((node) => node.getAttribute('aria-selected') === 'true')
    || null
  );
}

function syncThumb(el, instant = false) {
  const ctx = stateMap.get(el);
  if (!ctx || !el.isConnected) return;
  const { thumb } = ctx;
  const active = findActiveChild(el);
  if (!active || active.offsetWidth <= 0 || active.offsetHeight <= 0) {
    thumb.style.opacity = '0';
    el.classList.remove('has-ios-thumb');
    return;
  }
  const shouldSnap = instant || !ctx.initialized;
  if (shouldSnap) thumb.classList.add('is-instant');
  else thumb.classList.remove('is-instant');

  const x = active.offsetLeft;
  const y = active.offsetTop;
  const w = active.offsetWidth;
  const h = active.offsetHeight;
  thumb.style.width = `${w}px`;
  thumb.style.height = `${h}px`;
  thumb.style.transform = `translate3d(${x}px, ${y}px, 0)`;
  thumb.style.opacity = '1';
  el.classList.add('has-ios-thumb');

  if (shouldSnap) {
    // Force layout flush before re-enabling transitions on next frame
    void thumb.offsetWidth;
    ctx.initialized = true;
    ctx.rafId = window.requestAnimationFrame(() => {
      ctx.rafId = 0;
      thumb.classList.remove('is-instant');
    });
  }
}

export const iosSlideDirective = {
  mounted(el, binding) {
    el.classList.add('ios-slide-host');
    if (binding?.arg === 'pill' || binding?.value === 'pill') {
      el.classList.add('is-pill-radius');
    }
    const thumb = document.createElement('span');
    thumb.className = 'ios-seg-thumb is-instant';
    thumb.setAttribute('aria-hidden', 'true');
    el.insertBefore(thumb, el.firstChild);

    const ctx = { thumb, initialized: false, rafId: 0, ro: null };
    stateMap.set(el, ctx);

    if (typeof ResizeObserver !== 'undefined') {
      ctx.ro = new ResizeObserver(() => {
        syncThumb(el, !ctx.initialized);
      });
      ctx.ro.observe(el);
    }
    syncThumb(el, true);
  },

  updated(el) {
    syncThumb(el, false);
  },

  unmounted(el) {
    const ctx = stateMap.get(el);
    if (!ctx) return;
    if (ctx.rafId) window.cancelAnimationFrame(ctx.rafId);
    ctx.ro?.disconnect();
    ctx.thumb?.remove();
    stateMap.delete(el);
  },
};
