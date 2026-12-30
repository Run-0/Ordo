import { reactive, ref, watch, nextTick, onMounted, onBeforeUnmount } from 'vue';

/**
 * 双层分离式液态玻璃导航胶囊（Dual-Layer Liquid Glass Nav Pill）：
 * 1. `pill`（激活稳态胶囊）：始终稳稳停靠在当前选中项上，仅在点击切换菜单时带弹簧惯性滑行过去；
 *    指针停在当前选中项内时实时响应光标扫光与微磁吸弹性。
 * 2. `hoverPill`（独立液态悬浮胶囊）：指针划过任意未选中项（含分组标题）时，带光学折射与镜面高光
 *    在选项间丝滑追随滑行；指针离开导航区或落到空隙时原地柔和淡出消失，绝不倒飞回激活项。
 */
export function useLiquidNavPill(
  containerRef,
  itemSelector,
  enabledGetter,
  activeDeps = [],
  { hoverSelector = itemSelector } = {},
) {
  const pill = reactive({
    visible: false,
    x: 0,
    y: 0,
    w: 0,
    h: 0,
    tx: 0,
    ty: 0,
    sx: 1,
    sy: 1,
    mx: 50,
    my: 30,
    angle: 135,
    pressed: false,
    hovering: false,
  });

  const hoverPill = reactive({
    visible: false,
    instant: false,
    x: 0,
    y: 0,
    w: 0,
    h: 0,
    tx: 0,
    ty: 0,
    sx: 1,
    sy: 1,
    mx: 50,
    my: 30,
    angle: 135,
    pressed: false,
  });

  const currentTarget = ref(null);
  let rafId = 0;
  let instantRafId = 0;
  let resizeRafId = 0;
  let syncTimer = 0;
  let ro = null;

  function cancelPendingFrame() {
    if (rafId) {
      window.cancelAnimationFrame(rafId);
      rafId = 0;
    }
    if (instantRafId) {
      window.cancelAnimationFrame(instantRafId);
      instantRafId = 0;
    }
    if (resizeRafId) {
      window.cancelAnimationFrame(resizeRafId);
      resizeRafId = 0;
    }
  }

  function findActiveEl() {
    const root = containerRef.value;
    if (!root) return null;
    return Array.from(root.querySelectorAll(itemSelector)).find(el => el.classList.contains('active')) || null;
  }

  function measureBox(el) {
    const root = containerRef.value;
    if (!root || !el || !el.isConnected) return null;
    const rootRect = root.getBoundingClientRect();
    const elRect = el.getBoundingClientRect();
    if (!elRect.width || !elRect.height) return null;
    return {
      x: elRect.left - rootRect.left + root.scrollLeft,
      y: elRect.top - rootRect.top + root.scrollTop,
      w: elRect.width,
      h: elRect.height,
      rect: elRect,
    };
  }

  function resetActiveMotion() {
    pill.tx = 0;
    pill.ty = 0;
    pill.sx = 1;
    pill.sy = 1;
    pill.mx = 50;
    pill.my = 30;
    pill.angle = 135;
    pill.hovering = false;
  }

  function hideHoverPill() {
    // 保留最后一次 x/y/w/h，只把 opacity 淡出，彻底避免移出边缘时胶囊往回倒飞
    hoverPill.visible = false;
    hoverPill.pressed = false;
    hoverPill.tx = 0;
    hoverPill.ty = 0;
    hoverPill.sx = 1;
    hoverPill.sy = 1;
  }

  function applyPointerOptics(targetState, elRect, clientX, clientY, ampX = 2.6, ampY = 1.5) {
    const nx = Math.max(-1, Math.min(1, ((clientX - elRect.left) / elRect.width) * 2 - 1));
    const ny = Math.max(-1, Math.min(1, ((clientY - elRect.top) / elRect.height) * 2 - 1));
    targetState.mx = Number((((nx + 1) / 2) * 100).toFixed(1));
    targetState.my = Number((((ny + 1) / 2) * 100).toFixed(1));
    targetState.angle = Number((135 + nx * 38).toFixed(1));
    targetState.tx = Number((nx * ampX).toFixed(2));
    targetState.ty = Number((ny * ampY).toFixed(2));
    targetState.sx = Number((1 + Math.abs(nx) * 0.02).toFixed(3));
    targetState.sy = Number((1 + Math.abs(ny) * 0.016).toFixed(3));
  }

  function syncToActive() {
    cancelPendingFrame();
    if (!enabledGetter()) {
      pill.visible = false;
      pill.pressed = false;
      resetActiveMotion();
      hideHoverPill();
      currentTarget.value = null;
      return;
    }
    const activeEl = findActiveEl();
    const box = activeEl ? measureBox(activeEl) : null;
    if (activeEl && box) {
      currentTarget.value = activeEl;
      pill.x = box.x;
      pill.y = box.y;
      pill.w = box.w;
      pill.h = box.h;
      pill.visible = true;
      pill.pressed = false;
      resetActiveMotion();
      hideHoverPill();
    } else {
      pill.visible = false;
      pill.pressed = false;
      resetActiveMotion();
      hideHoverPill();
      currentTarget.value = null;
    }
  }

  function onPointerMove(event) {
    if (!enabledGetter()) return;
    const root = containerRef.value;
    if (!root) return;
    const hit = event.target?.closest?.(hoverSelector);
    if (!hit || !root.contains(hit)) {
      cancelPendingFrame();
      if (pill.hovering) resetActiveMotion();
      if (hoverPill.visible) hideHoverPill();
      return;
    }
    if (rafId) return;
    const clientX = event.clientX;
    const clientY = event.clientY;
    rafId = window.requestAnimationFrame(() => {
      rafId = 0;
      if (!enabledGetter() || !hit.isConnected || !root.contains(hit)) return;
      const box = measureBox(hit);
      if (!box) return;
      const activeEl = findActiveEl();

      if (activeEl && hit === activeEl) {
        // 指针停在当前激活项：隐藏独立悬浮层，由激活主胶囊呈现高光追踪与微磁吸
        if (hoverPill.visible) hideHoverPill();
        currentTarget.value = activeEl;
        pill.x = box.x;
        pill.y = box.y;
        pill.w = box.w;
        pill.h = box.h;
        pill.visible = true;
        pill.hovering = true;
        applyPointerOptics(pill, box.rect, clientX, clientY, 2.4, 1.4);
        return;
      }

      // 指针停在其他未选中项：激活胶囊纹丝不动，独立液态玻璃悬浮胶囊丝滑追随
      if (pill.hovering) resetActiveMotion();
      const wasHidden = !hoverPill.visible;
      if (wasHidden) {
        // 首次从外部进入时先无过渡落位到指针所在按钮，避免从 (0,0) 或旧位置飞越屏幕
        hoverPill.instant = true;
      }
      hoverPill.x = box.x;
      hoverPill.y = box.y;
      hoverPill.w = box.w;
      hoverPill.h = box.h;
      applyPointerOptics(hoverPill, box.rect, clientX, clientY, 3.0, 1.8);
      hoverPill.visible = true;
      if (wasHidden) {
        if (instantRafId) window.cancelAnimationFrame(instantRafId);
        instantRafId = window.requestAnimationFrame(() => {
          instantRafId = 0;
          hoverPill.instant = false;
        });
      }
    });
  }

  function onPointerDown(event) {
    if (!enabledGetter()) return;
    const root = containerRef.value;
    const hit = event.target?.closest?.(hoverSelector);
    if (!root || !hit || !root.contains(hit)) return;
    const activeEl = findActiveEl();
    if (activeEl && hit === activeEl) {
      pill.pressed = true;
    } else {
      hoverPill.pressed = true;
    }
  }

  function onPointerUp() {
    pill.pressed = false;
    hoverPill.pressed = false;
  }

  function onPointerLeave() {
    cancelPendingFrame();
    pill.pressed = false;
    resetActiveMotion();
    hideHoverPill();
  }

  watch([enabledGetter, ...activeDeps], () => {
    if (syncTimer) window.clearTimeout(syncTimer);
    void nextTick(() => {
      syncToActive();
      syncTimer = window.setTimeout(() => {
        syncTimer = 0;
        syncToActive();
      }, 240);
    });
  });

  onMounted(() => {
    void nextTick(syncToActive);
    if (typeof ResizeObserver !== 'undefined' && containerRef.value) {
      ro = new ResizeObserver(() => {
        if (!enabledGetter()) return;
        if (resizeRafId) window.cancelAnimationFrame(resizeRafId);
        resizeRafId = window.requestAnimationFrame(() => {
          resizeRafId = 0;
          if (!enabledGetter()) return;
          syncToActive();
        });
      });
      ro.observe(containerRef.value);
    }
    window.addEventListener('pointerup', onPointerUp, { passive: true });
  });

  onBeforeUnmount(() => {
    cancelPendingFrame();
    if (syncTimer) window.clearTimeout(syncTimer);
    ro?.disconnect();
    window.removeEventListener('pointerup', onPointerUp);
  });

  function pillStyle() {
    const scaleX = pill.pressed ? 0.97 : pill.sx;
    const scaleY = pill.pressed ? 0.93 : pill.sy;
    return {
      opacity: pill.visible ? 1 : 0,
      width: `${pill.w}px`,
      height: `${pill.h}px`,
      transform: `translate3d(${pill.x + pill.tx}px, ${pill.y + pill.ty}px, 0) scale(${scaleX}, ${scaleY})`,
      '--pill-mx': `${pill.mx}%`,
      '--pill-my': `${pill.my}%`,
      '--pill-angle': `${pill.angle}deg`,
    };
  }

  function hoverPillStyle() {
    const scaleX = hoverPill.pressed ? 0.965 : (hoverPill.visible ? hoverPill.sx : 0.96);
    const scaleY = hoverPill.pressed ? 0.925 : (hoverPill.visible ? hoverPill.sy : 0.94);
    return {
      opacity: hoverPill.visible ? 1 : 0,
      width: `${hoverPill.w}px`,
      height: `${hoverPill.h}px`,
      transform: `translate3d(${hoverPill.x + hoverPill.tx}px, ${hoverPill.y + hoverPill.ty}px, 0) scale(${scaleX}, ${scaleY})`,
      '--pill-mx': `${hoverPill.mx}%`,
      '--pill-my': `${hoverPill.my}%`,
      '--pill-angle': `${hoverPill.angle}deg`,
    };
  }

  return {
    pill,
    hoverPill,
    pillStyle,
    hoverPillStyle,
    syncToActive,
    onPointerMove,
    onPointerDown,
    onPointerLeave,
  };
}
