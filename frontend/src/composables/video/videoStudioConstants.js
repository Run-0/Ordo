export const aspectRatioOptions = [
  { label: '16:9 横屏（B站/深度）', value: '16:9' },
  { label: '9:16 竖屏（抖音/小红书）', value: '9:16' },
];

export const subtitleStyleOptions = [
  { label: '电影宋体', value: 'cinematic_serif' },
  { label: '影院宽幕暗条', value: 'cinema_bar' },
  { label: '逐字扫亮', value: 'karaoke_gold' },
  { label: '爆款粗体描边', value: 'viral_pop' },
  { label: '荧光笔底纹', value: 'marker_highlight' },
  { label: '胶片打字机', value: 'editorial_mono' },
  { label: '极简无衬线', value: 'clean_sans' },
  { label: '经典胶囊', value: 'pill' },
  { label: '隐藏字幕', value: 'none' },
];

export const SUBTITLE_STYLE_META = {
  cinematic_serif: { badge: '宋', badgeClass: 'is-serif', hint: '影院级典雅衬线 · 柔焦淡入' },
  cinema_bar: { badge: '幕', badgeClass: 'is-bar', hint: '底部柔雾黑幕 · 强可读纪录片感' },
  karaoke_gold: { badge: '亮', badgeClass: 'is-karaoke', hint: '随进度逐字点亮主题色' },
  viral_pop: { badge: '爆', badgeClass: 'is-pop', hint: '超粗描边弹跳 · 适配竖屏口播' },
  marker_highlight: { badge: '笔', badgeClass: 'is-marker', hint: '荧光高亮笔触扫过 · 暖纸/手账绝配' },
  editorial_mono: { badge: '>_', badgeClass: 'is-mono', hint: '等宽刊物打字机 · 科技/报刊感' },
  clean_sans: { badge: 'Aa', badgeClass: 'is-sans', hint: '干净现代无衬线阴影' },
  pill: { badge: 'Aa', badgeClass: 'is-pill', hint: '高对比胶囊底条' },
  none: { badge: '无', badgeClass: 'is-none', hint: '纯画面不叠字幕' },
};

export const STYLE_CATEGORY_ORDER = ['custom', 'cinema', 'tech', 'paper', 'creative'];

export const STYLE_CATEGORY_LABELS = {
  custom: '我的自定义风格',
  cinema: '电影与暗调奢感',
  paper: '刊物与东方纸墨',
  creative: '美术馆与建筑美学',
  tech: '深度科技与纪录片',
};

export function inferStyleCategory(st) {
  if (!st) return 'tech';
  if (st.userId != null) return 'custom';
  const cat = String(st?.meta?.category || '').trim().toLowerCase();
  if (STYLE_CATEGORY_LABELS[cat]) return cat;
  const slug = String(st.slug || '').toLowerCase();
  if (slug.includes('midnight') || slug.includes('wong') || slug.includes('film') || slug.includes('leica') || slug.includes('obsidian') || slug.includes('a24')) return 'cinema';
  if (slug.includes('ink') || slug.includes('paper') || slug.includes('press') || slug.includes('kyoto') || slug.includes('monocle')) return 'paper';
  if (slug.includes('editorial') || slug.includes('morandi') || slug.includes('bauhaus')) return 'creative';
  return 'tech';
}

export function buildGroupedRichStyleOptions(styles, getBg, getAccent) {
  const autoOpt = {
    value: '',
    label: 'AI 自动匹配',
    hint: '按主题自动挑选配色、纹理与气质',
    swatch: { auto: true },
  };
  const buckets = new Map(STYLE_CATEGORY_ORDER.map((k) => [k, []]));
  (styles || []).forEach((st) => {
    const cat = inferStyleCategory(st);
    const list = buckets.get(cat) || buckets.get('tech');
    list.push({
      value: st.id,
      label: st.name,
      hint: st.userId != null ? '自定义风格' : (st.description || '').slice(0, 22),
      swatch: {
        auto: false,
        bgStyle: getBg(st),
        accentStyle: getAccent(st),
      },
    });
  });
  const out = [autoOpt];
  STYLE_CATEGORY_ORDER.forEach((cat) => {
    const items = buckets.get(cat) || [];
    if (!items.length) return;
    out.push({ isGroupHeader: true, key: `grp-${cat}`, label: STYLE_CATEGORY_LABELS[cat] || cat });
    items.forEach((item) => out.push(item));
  });
  return out;
}

export const audioModeOptions = [
  { label: 'AI 配音旁白', value: 'narrated' },
  { label: '仅画面音效', value: 'cinema_sfx' },
  { label: '节奏配乐', value: 'beat_sync' },
  { label: '纯静音', value: 'silent' },
];

export const voicePresetOptions = [
  { label: '晓晓 · 知性自然女声', value: 'zh-CN-XiaoxiaoNeural', category: 'mandarin' },
  { label: '晓晓 · 深夜电台女声', value: 'zh-CN-XiaoxiaoNeural:warm', category: 'mandarin' },
  { label: '云希 · 青年质感男声', value: 'zh-CN-YunxiNeural', category: 'mandarin' },
  { label: '云健 · 沉稳商业男声', value: 'zh-CN-YunjianNeural', category: 'mandarin' },
  { label: '云健 · 电影纪录片男声', value: 'zh-CN-YunjianNeural:cinema', category: 'mandarin' },
  { label: '晓臻 · 台湾温润女声', value: 'zh-TW-HsiaoChenNeural', category: 'taiwan' },
  { label: '云哲 · 台湾播客男声', value: 'zh-TW-YunJheNeural', category: 'taiwan' },
  { label: 'Andrew · 科技播客男声', value: 'en-US-AndrewMultilingualNeural', category: 'bilingual' },
  { label: 'Ava · 故事播客女声', value: 'en-US-AvaMultilingualNeural', category: 'bilingual' },
];

export const cameraPresetOptions = [
  { label: '智能电影感（默认）', value: 'auto' },
  { label: '缓推聚焦', value: 'slow_push' },
  { label: '缓拉全景', value: 'slow_pull' },
  { label: '左移视差', value: 'drift_left' },
  { label: '右移视差', value: 'drift_right' },
  { label: '虚实拉焦', value: 'focus_pull' },
  { label: '节拍轻震', value: 'beat_pulse' },
  { label: '呼吸微晃', value: 'handheld_calm' },
  { label: '静止锁定', value: 'static' },
];

export const cueTransitionOptions = [
  { label: '柔焦溶入（默认）', value: 'blur_dissolve' },
  { label: '轻滑切入', value: 'soft_slide' },
  { label: '推镜切入', value: 'zoom_through' },
  { label: '干脆直切', value: 'cut' },
];

export const segmentVisualModeOptions = [
  {
    type: 'group',
    label: '情绪与光影',
    key: 'grp-atmosphere',
    children: [
      { label: '情绪意境微景', value: 'poetic_atmosphere' },
      { label: '光学景深与光场', value: 'optical_light_field' },
    ],
  },
  {
    type: 'group',
    label: '刊物与排印',
    key: 'grp-editorial',
    children: [
      { label: '刊物跨页网格', value: 'editorial_spread' },
      { label: '电影宽幕定场卡', value: 'cinematic_chapter' },
      { label: '全屏大字快剪', value: 'kinetic_typo' },
      { label: '金句聚光引语', value: 'quote_spotlight' },
    ],
  },
  {
    type: 'group',
    label: '叙事与纪实',
    key: 'grp-documentary',
    children: [
      { label: '档案卷宗推镜', value: 'archival_dossier' },
      { label: '等高线与轨迹推演', value: 'spatial_map_trace' },
      { label: '时间长河与路线演进', value: 'timeline_journey' },
    ],
  },
  {
    type: 'group',
    label: '数据与推演',
    key: 'grp-data',
    children: [
      { label: '数据图表信息图', value: 'editorial_infographic' },
      { label: '策略象限与轨迹跃迁', value: 'strategy_matrix' },
      { label: '精密工业剖面蓝图', value: 'precision_blueprint' },
      { label: '数据雕塑与声波谱', value: 'radial_data_sculpt' },
    ],
  },
  {
    type: 'group',
    label: '动态与实操',
    key: 'grp-dynamic',
    children: [
      { label: '动态物理仿真', value: 'simulation_stage' },
      { label: '系统拓扑与数据流', value: 'architecture_flow' },
      { label: '几何与坐标推演', value: 'geometry_proof' },
      { label: '层次拆解透视', value: 'anatomy_exploded' },
      { label: '代码与终端演示', value: 'code_terminal' },
      { label: '产品界面微演示', value: 'ui_mockup' },
    ],
  },
];

const concreteVisualModeSet = new Set(
  segmentVisualModeOptions.flatMap((grp) => (Array.isArray(grp.children) ? grp.children.map((c) => c.value) : [])),
);

export function normalizeSegmentVisualMode(val, fallback = 'simulation_stage') {
  const clean = String(val || '').trim().toLowerCase();
  return concreteVisualModeSet.has(clean) ? clean : fallback;
}

export const visualModeOptions = [
  { label: 'AI 自由导演', value: 'auto' },
  { label: '动态仿真', value: 'simulation_stage' },
  { label: '刊物跨页', value: 'editorial_spread' },
  { label: '大字快剪', value: 'kinetic_typo' },
  { label: '无框信息图', value: 'editorial_infographic' },
];

export const targetDurationOptions = [
  { label: '自动', value: 0 },
  { label: '约 30 秒', value: 30 },
  { label: '约 1 分钟', value: 60 },
  { label: '约 2 分钟', value: 120 },
  { label: '约 3 分钟', value: 180 },
];

export function getStyleSwatchBg(st) {
  const stops = Array.isArray(st?.meta?.bgStops) && st.meta.bgStops.length >= 2
    ? st.meta.bgStops
    : ['#0B1221', '#162238'];
  return {
    background: `linear-gradient(135deg, ${stops[0]} 0%, ${stops[1]} 100%)`,
  };
}

export function getStyleSwatchCard(st) {
  return {
    background: st?.meta?.surface || 'rgba(30, 41, 59, 0.85)',
    borderColor: st?.meta?.surfaceBorder || 'rgba(148, 163, 184, 0.25)',
    borderRadius: st?.meta?.cardRadius === '8px' ? '3px' : '5px',
  };
}

export function getStyleSwatchInk(st) {
  return { background: st?.meta?.textPrimary || '#F8FAFC' };
}

export function getStyleSwatchAccent(st) {
  return { background: st?.meta?.accent || '#F59E0B' };
}

export function formatShortTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

export function isCancelledError(err) {
  return Boolean(err?.cancelled || err?.code === 'USER_CANCELLED');
}

export function formatPlainQcText(issueOrMsg) {
  if (issueOrMsg && typeof issueOrMsg === 'object' && String(issueOrMsg.userMessage || '').trim()) {
    return String(issueOrMsg.userMessage).trim();
  }
  const raw = typeof issueOrMsg === 'string' ? issueOrMsg : String(issueOrMsg?.message || '');
  if (!raw.trim()) return '';
  let text = raw.trim();
  let timePrefix = '';
  const tm = text.match(/^t=(\d+(?:\.\d+)?)s\s*/i);
  if (tm) {
    timePrefix = `第 ${Number(tm[1]).toFixed(1)} 秒：`;
    text = text.slice(tm[0].length);
  }
  text = text
    .replace(/\s*\((?:bottom|box|top|left|right)=[^)]*\)/gi, '')
    .replace(/；检测到[\s\S]*$/g, '')
    .replace(/文字「([^」]+)」侵入底部字幕带/, '文字「$1」位置偏低，可能会被底部字幕挡住')
    .replace(/文字「([^」]+)」超出画面安全区/, '文字「$1」贴近或超出画面边缘，建议往里收一点')
    .replace(/文字「([^」]+)」与「([^」]+)」发生重叠/, '「$1」与「$2」两段文字有重叠')
    .replace(/\s*\b(SUBTITLE_BAND_POLLUTION|SAFE_AREA_OVERFLOW|TEXT_OVERLAP|CSS_SYNTAX_ERROR|SUBTITLE_MISSING|FREEZE_FRAME)\b\s*/g, ' ')
    .trim();
  return `${timePrefix}${text}`;
}

export function buildActiveQcDiagItems(scene) {
  const qc = scene?.qcReport;
  if (!qc || typeof qc !== 'object') return [];
  const items = [];
  const seen = new Set();
  const pushUnique = (id, badge, kind, text, fixInstruction = '') => {
    const clean = String(text || '').trim();
    if (!clean || seen.has(clean)) return;
    seen.add(clean);
    items.push({ id, badge, kind, text: clean, fixInstruction: String(fixInstruction || '').trim() });
  };
  const l1 = qc.level1 || qc;
  if (Array.isArray(l1?.issues)) {
    const groupedSubBand = new Map();
    const pendingOrder = [];
    l1.issues.forEach((it, idx) => {
      const rawMsg = String(it?.message || '').trim();
      const fixMsg = String(it?.fixHint || rawMsg).trim();
      if (!rawMsg && !it?.userMessage) return;
      const isSubBand = it?.code === 'SUBTITLE_BAND_POLLUTION' || rawMsg.includes('侵入底部字幕带');
      const box0 = Array.isArray(it?.boxes) && it.boxes[0] ? it.boxes[0] : null;
      const tMatch = rawMsg.match(/^t=(\d+(?:\.\d+)?)s/i);
      const fragMatch = rawMsg.match(/文字「([^」]+)」/);
      if (isSubBand && !it?.userMessage && box0 && tMatch && fragMatch) {
        const yBucket = Math.round(Number(box0.y || 0) / 14);
        const gKey = `${tMatch[1]}::${yBucket}`;
        if (!groupedSubBand.has(gKey)) {
          const entry = {
            kind: 'sub_group',
            id: `l1-sub-${idx}`,
            timeSec: Number(tMatch[1]),
            fragments: [],
            fixes: [],
          };
          groupedSubBand.set(gKey, entry);
          pendingOrder.push(entry);
        }
        const entry = groupedSubBand.get(gKey);
        entry.fragments.push({ x: Number(box0.x || 0), text: fragMatch[1] });
        if (fixMsg) entry.fixes.push(fixMsg);
      } else {
        pendingOrder.push({ kind: 'single', id: `l1-${idx}`, text: formatPlainQcText(it), fix: fixMsg });
      }
    });
    pendingOrder.forEach((entry) => {
      if (entry.kind === 'sub_group') {
        entry.fragments.sort((a, b) => a.x - b.x);
        const merged = entry.fragments.map((f) => f.text).join('').slice(0, 48);
        pushUnique(
          entry.id,
          '画面质检',
          'l1',
          `第 ${entry.timeSec.toFixed(1)} 秒：文字「${merged}」位置偏低，可能会被底部字幕挡住`,
          entry.fixes.join('\n'),
        );
      } else {
        pushUnique(entry.id, '画面质检', 'l1', entry.text, entry.fix);
      }
    });
  }
  if (Array.isArray(l1?.warnings)) {
    l1.warnings.forEach((w, idx) => {
      const rawMsg = String(w?.message || '').trim();
      const fixMsg = String(w?.fixHint || rawMsg).trim();
      if (!rawMsg && !w?.userMessage) return;
      pushUnique(`l1-warn-${idx}`, '构图建议', 'l1', formatPlainQcText(w), fixMsg);
    });
  }
  const vlm = qc.level2Vlm;
  if (vlm && typeof vlm === 'object' && !vlm.skipped && vlm.passed === false) {
    const defects = Array.isArray(vlm.defects) ? vlm.defects.filter((d) => d && (d.issue || d.fixInstruction)) : [];
    if (defects.length > 0) {
      defects.slice(0, 5).forEach((d, idx) => {
        const frameTag = d.frame ? `帧${String(d.frame).replace(/^帧/, '')}` : `建议${idx + 1}`;
        const summary = formatPlainQcText(String(d.issue || d.fixInstruction || '').trim());
        const fix = String(d.fixInstruction || d.issue || '').trim();
        pushUnique(`vlm-${idx}`, frameTag, 'vlm', summary, `[${frameTag}] ${summary}${fix && fix !== summary ? ` -> ${fix}` : ''}`);
      });
    } else if (vlm.feedback) {
      pushUnique('vlm-fb', '视觉审片', 'vlm', formatPlainQcText(vlm.feedback), vlm.feedback);
    }
  }
  return items;
}

export function formatShotType(st) {
  const map = {
    hook_title: '开场引入',
    hero_demo: '核心演示',
    split_compare: '对照实验',
    data_reveal: '规律揭示',
    finale_punch: '定格收尾',
  };
  return map[st] || '';
}

export function formatDrawMode(sub) {
  if (!sub) return '动作';
  if (sub.drawMode === 'blank' || sub.mode === 'center_blank') return '留白';
  const map = {
    concrete_action: '动作',
    camera_zoom: '运镜',
    mass_simulation: '群聚',
    diagram: '示意',
    schematic: '示意',
    transition: '转场',
    hero_reveal: '揭示',
    compare: '对照',
  };
  return map[sub.drawMode] || '动作';
}

export function formatCueRange(sub) {
  const s = Number(sub?.startSec || 0).toFixed(1);
  const e = Number(sub?.endSec || 0).toFixed(1);
  return `${s}s–${e}s`;
}

export function formatCueTag(sub) {
  const s = Number(sub?.startSec || 0).toFixed(1);
  const e = Number(sub?.endSec || 0).toFixed(1);
  return `[${s}s-${e}s]`;
}

export function formatSceneStatus(st) {
  const map = {
    DRAFT: '草稿',
    TIMING_READY: '待预览',
    CODE_READY: '预览就绪',
    QC_WARN: '质检告警',
    QC_FAILED: '失败',
    RENDERED: '已渲染',
  };
  return map[st] || st || '草稿';
}

export function extractStartSecFromInstruction(text) {
  const m = String(text || '').match(/(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–~至到]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?/i);
  if (!m) return null;
  const start = Number(m[1]);
  return Number.isFinite(start) && start >= 0 ? start : null;
}

export function buildDownloadUrl(url, filename) {
  if (!url) return '';
  if (!String(url).includes('/api/video/media/')) return url;
  const sep = String(url).includes('?') ? '&' : '?';
  const params = ['download=1'];
  if (filename) params.push(`filename=${encodeURIComponent(filename)}`);
  return `${url}${sep}${params.join('&')}`;
}

export function triggerFileDownload(url, filename) {
  if (!url) return;
  const a = document.createElement('a');
  a.href = buildDownloadUrl(url, filename);
  if (filename) a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}
