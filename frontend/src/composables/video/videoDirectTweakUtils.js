const DEFAULT_LAYOUT_VALUES = Object.freeze({ scale: 1, offsetX: 0, offsetY: 0 });
const PLAIN_NUMBER_RE = /^-?\d+(?:\.\d+)?$/;
const SKIP_TAG_NAMES = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TITLE']);

export function cloneLayoutValues(raw) {
  const scaleRaw = Number(raw?.scale);
  const scale = Number.isFinite(scaleRaw) ? Math.round(Math.max(0.75, Math.min(1.25, scaleRaw)) * 100) / 100 : 1;
  const oxRaw = Number(raw?.offsetX);
  const offsetX = Number.isFinite(oxRaw) ? Math.round(Math.max(-160, Math.min(160, oxRaw))) : 0;
  const oyRaw = Number(raw?.offsetY);
  const offsetY = Number.isFinite(oyRaw) ? Math.round(Math.max(-160, Math.min(160, oyRaw))) : 0;
  return { scale, offsetX, offsetY };
}

export function isDefaultLayoutValues(v) {
  if (!v) return true;
  return Math.abs(Number(v.scale ?? 1) - 1) <= 0.001
    && Math.round(Number(v.offsetX ?? 0)) === 0
    && Math.round(Number(v.offsetY ?? 0)) === 0;
}

export function parseExistingLayoutSpec(codeContent) {
  const empty = { global: { ...DEFAULT_LAYOUT_VALUES }, cues: {} };
  const raw = String(codeContent || '');
  if (!raw) return empty;
  const m = raw.match(/<style\s+id=["']ordo-user-layout-tweak["'][^>]*>[\s\S]*?\/\*ORDO_LAYOUT:(\{[\s\S]*?\})\*\//i);
  if (!m) return empty;
  try {
    const parsed = JSON.parse(m[1]);
    const global = cloneLayoutValues(parsed?.global);
    const cues = {};
    if (parsed?.cues && typeof parsed.cues === 'object') {
      Object.entries(parsed.cues).forEach(([k, val]) => {
        if (/^\d+$/.test(String(k))) {
          const lv = cloneLayoutValues(val);
          if (!isDefaultLayoutValues(lv)) cues[String(k)] = lv;
        }
      });
    }
    return { global, cues };
  } catch {
    return empty;
  }
}

export function serializeLayoutSpec(spec) {
  const global = cloneLayoutValues(spec?.global);
  const cues = {};
  if (spec?.cues && typeof spec.cues === 'object') {
    Object.keys(spec.cues)
      .filter((k) => /^\d+$/.test(String(k)))
      .sort((a, b) => Number(a) - Number(b))
      .forEach((k) => {
        const lv = cloneLayoutValues(spec.cues[k]);
        if (!isDefaultLayoutValues(lv)) cues[k] = lv;
      });
  }
  return JSON.stringify({ global, cues });
}

export function extractSceneTextEntries(codeContent) {
  const html = String(codeContent || '').trim();
  if (!html || typeof DOMParser === 'undefined') return [];
  try {
    const doc = new DOMParser().parseFromString(html, 'text/html');
    const root = doc.body;
    if (!root) return [];
    const entries = [];
    const seenByText = new Map();
    const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    let seq = 0;
    while ((node = walker.nextNode())) {
      const parent = node.parentElement;
      if (!parent) continue;
      if (SKIP_TAG_NAMES.has(parent.tagName)) continue;
      if (parent.closest('script, style, noscript, title')) continue;
      const text = String(node.nodeValue || '').trim();
      if (!text) continue;
      const occ = seenByText.get(text) || 0;
      seenByText.set(text, occ + 1);
      // Exclude subtitle nodes from editable list AFTER counting occurrence so indices match raw HTML text scan
      if (parent.closest('[data-ordo-subtitle="true"], [data-ordo-host-subtitle="true"], .subtitle-zone, #subtitlePill')) {
        continue;
      }
      const cueHost = parent.closest('[data-ordo-cue]');
      const rawCue = cueHost ? String(cueHost.getAttribute('data-ordo-cue') ?? '').trim() : '';
      const cueIndex = /^\d+$/.test(rawCue) ? Number(rawCue) : -1;
      entries.push({
        id: `txt_${cueIndex}_${seq++}`,
        cueIndex,
        originalText: text,
        editedText: text,
        occurrence: occ,
      });
    }
    return entries;
  } catch {
    return [];
  }
}

export function countCodeMatches(codeContent, needle) {
  const html = String(codeContent || '');
  const q = String(needle || '');
  if (!html || !q) return 0;
  let total = 0;
  const nonTextRe = /(<script\b[^>]*>[\s\S]*?<\/script>|<style\b[^>]*>[\s\S]*?<\/style>|<title\b[^>]*>[\s\S]*?<\/title>|<noscript\b[^>]*>[\s\S]*?<\/noscript>)/gi;
  const countSub = (str, sub) => {
    let c = 0;
    let idx = 0;
    while ((idx = str.indexOf(sub, idx)) >= 0) {
      c += 1;
      idx += sub.length;
    }
    return c;
  };
  const scanTextChunk = (chunk) => {
    const parts = chunk.split(/<[^>]+>/g);
    for (const part of parts) {
      if (part.includes(q)) total += countSub(part, q);
    }
  };
  let last = 0;
  let m;
  while ((m = nonTextRe.exec(html)) !== null) {
    scanTextChunk(html.slice(last, m.index));
    const block = m[0];
    if (/^<script\b/i.test(block)) {
      const inner = block.replace(/^<script\b[^>]*>/i, '').replace(/<\/script>$/i, '');
      const strRe = /"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|`(?:\\.|[^`\\])*`/g;
      let sm;
      while ((sm = strRe.exec(inner)) !== null) {
        const litInner = sm[0].slice(1, -1);
        if (litInner.includes(q)) total += countSub(litInner, q);
      }
      if (PLAIN_NUMBER_RE.test(q)) {
        const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const numRe = new RegExp(`(?<![\\w.$])${escaped}(?![\\w.$])`, 'g');
        const hits = inner.replace(strRe, '""').match(numRe);
        if (hits) total += hits.length;
      }
    }
    last = m.index + block.length;
  }
  if (last < html.length) scanTextChunk(html.slice(last));
  return total;
}

export function isChecklistFixScene(qcReport, instruction) {
  if (qcReport && qcReport.isChecklistFix === true) return true;
  const raw = String(instruction || '').trim();
  return raw.startsWith('请仅针对以下质检清单精准修复') || raw.startsWith('请根据上一轮质检反馈修复');
}

export function computeQcFixTrend(scene, currentIssueCount) {
  const empty = {
    stalled: false,
    worsened: false,
    unchanged: false,
    consecutiveFixCount: 0,
    counts: [],
    trendText: '',
  };
  if (!scene || currentIssueCount <= 0) return empty;
  const curIsFix = isChecklistFixScene(scene.qcReport, scene.currentInstruction || scene.qcReport?.appliedInstruction);
  if (!curIsFix) return empty;

  const history = Array.isArray(scene.codeHistory) ? scene.codeHistory : [];
  if (!history.length) return empty;

  const revCounts = [currentIssueCount];
  let fixSteps = 1;
  for (let i = 0; i < history.length; i++) {
    const snap = history[i];
    const snapCount = Number(snap?.qcIssueCount ?? 0);
    revCounts.push(Number.isFinite(snapCount) ? snapCount : 0);
    const snapWasFix = Boolean(snap?.isChecklistFix) || isChecklistFixScene(null, snap?.instruction);
    if (!snapWasFix) break;
    fixSteps += 1;
    if (fixSteps >= 6) break;
  }

  const counts = revCounts.reverse();
  const consecutiveFixCount = Math.max(0, counts.length - 1);
  if (consecutiveFixCount < 1) return empty;
  const prevCount = counts[counts.length - 2];
  const worsened = currentIssueCount > prevCount;
  const unchanged = currentIssueCount === prevCount;
  const stalled = currentIssueCount >= prevCount || consecutiveFixCount >= 2;
  return {
    stalled,
    worsened,
    unchanged,
    consecutiveFixCount,
    counts,
    trendText: counts.join(' → '),
  };
}
