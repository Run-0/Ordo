// 本地浏览器 PDF 电子文字解析、页码范围解析与扫描件/公式/乱码自动体检（基于 Mozilla pdfjs-dist，零外部 CDN）

let pdfjsPromise = null;

const EXPLICIT_MATH_FONT_RE = /(?:^|[\s_-])(?:cmmi|cmsy|cmex|msam|msbm|eufm|eusm|eusb|euex|stmary|wasy|txsy|pxsy|mtsy|mtex|mte?xtra|cambria\s*math|latin\s*modern\s*math|stix(?:two)?\s*math|asana\s*math|xits\s*math|tex\s*gyre.*math|computer\s*modern.*math|mathjax|mathitalic|mathsymbol)(?:[\d\s_-]|$)/i;
const SYMBOL_FONT_RE = /(?:^|[\s_-])symbol(?:[\d\s_-]|$)/i;
const BULLET_ONLY_RE = /^[•·●○▪■◦\-–—\uF06C\uF075\uF076\uF0A7\uF0A8\uF0B7\uF0D8\uF0E0\uF0FC]+$/;

const STRONG_MATH_CHAR_RE = /[∀∂∃∅∇∈∉∋∏∑√∛∜∝∞∫∬∭∮∴∵≈≡≢⊂⊃⊄⊆⊇⊕⊗⊥⋅⋯⋮⋱⟨⟩ℝℕℤℚℂ]|[\u{1D400}-\u{1D7FF}]/gu;
const GENERAL_MATH_CHAR_RE = /[αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ≤≥≠±×÷→⇒⇔↔]/g;
const MATH_FUNC_RE = /(?:^|[^a-zA-Z])(?:lim|sin|cos|tan|cot|sec|csc|arcsin|arccos|arctan|sinh|cosh|tanh|ln|log|det)\b\s*(?:\(|\[|_|[xytznαβθφ]\b)/g;
const EQUATION_SYNTAX_RE = /(?:\\(?:frac|int|sum|sqrt|lim|alpha|beta|gamma|theta|infty|partial|cdot|times|leq|geq)|d[xyzuvw]\s*\/\s*d[xyt]|(?:^|\s)[fghpFGH]\([xyztn]\)\s*=)/g;
const COMMON_WORD_BULLET_PUA = new Set([0xF06C, 0xF075, 0xF076, 0xF0A7, 0xF0A8, 0xF0B7, 0xF0D8, 0xF0E0, 0xF0FC]);
const SHORT_MATH_TOKEN_RE = /^[A-Za-z0-9()+\-=/*^.,|{}\[\]']{1,2}$/;

async function loadPdfJs() {
  if (!pdfjsPromise) {
    pdfjsPromise = Promise.all([
      import('pdfjs-dist'),
      import('pdfjs-dist/build/pdf.worker.min.mjs?url'),
    ]).then(([pdfjsLib, workerMod]) => {
      if (pdfjsLib?.GlobalWorkerOptions && workerMod?.default) {
        pdfjsLib.GlobalWorkerOptions.workerSrc = workerMod.default;
      }
      return pdfjsLib;
    });
  }
  return pdfjsPromise;
}

export function parsePageRanges(raw, totalPages, maxPages = 50) {
  if (!Number.isSafeInteger(totalPages) || totalPages < 1) {
    throw new Error('PDF 总页数无效。');
  }
  const clean = String(raw || '')
    .trim()
    .replace(/[，、;；]/g, ',')
    .replace(/[～~—–]/g, '-');
  if (!clean) {
    const end = Math.min(totalPages, maxPages);
    return Array.from({ length: end }, (_, idx) => idx + 1);
  }
  const pages = new Set();
  for (const part of clean.split(',')) {
    const token = part.trim();
    if (!token) continue;
    const rangeMatch = token.match(/^(\d+)\s*-\s*(\d+)$/);
    if (rangeMatch) {
      const start = Number(rangeMatch[1]);
      const end = Number(rangeMatch[2]);
      if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 1 || end < 1 || start > end) {
        throw new Error(`页码范围「${token}」格式无效，请写如 1-5 或 1,3,5。`);
      }
      if (end > totalPages) {
        throw new Error(`页码 ${end} 超出该 PDF 总页数（共 ${totalPages} 页）。`);
      }
      for (let p = start; p <= end; p += 1) {
        pages.add(p);
        if (pages.size > maxPages) {
          throw new Error(`单次最多处理 ${maxPages} 页，请缩小页码范围后分批导入。`);
        }
      }
    } else if (/^\d+$/.test(token)) {
      const p = Number(token);
      if (p < 1 || p > totalPages) {
        throw new Error(`页码 ${p} 超出该 PDF 总页数（共 ${totalPages} 页）。`);
      }
      pages.add(p);
      if (pages.size > maxPages) {
        throw new Error(`单次最多处理 ${maxPages} 页，请缩小页码范围后分批导入。`);
      }
    } else {
      throw new Error(`无法识别的页码「${token}」，请使用如 1-5 或 1,3,5 的格式。`);
    }
  }
  if (!pages.size) {
    throw new Error('请至少指定 1 个有效页码。');
  }
  return [...pages].sort((a, b) => a - b);
}

export function reconstructPageLines(textContent) {
  const items = Array.isArray(textContent?.items) ? textContent.items : [];
  let out = '';
  let lastY = null;
  for (const item of items) {
    if (typeof item?.str !== 'string') continue;
    const str = item.str;
    const y = Array.isArray(item.transform) ? Math.round(item.transform[5]) : null;
    if (lastY !== null && y !== null && Math.abs(y - lastY) > 6) {
      out = out.replace(/[ \t]+$/, '') + '\n';
    }
    out += str;
    if (item.hasEOL) {
      out = out.replace(/[ \t]+$/, '') + '\n';
      lastY = null;
    } else if (y !== null && str.trim()) {
      lastY = y;
    }
  }
  return out
    .replace(/\r\n?/g, '\n')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function analyzePdfPageText(textContent, reconstructedText = null) {
  const text = typeof reconstructedText === 'string' ? reconstructedText : reconstructPageLines(textContent);
  const compact = text.replace(/\s+/g, '');
  const compactLen = [...compact].length;
  const isScanned = compactLen < 20;

  if (isScanned) {
    return {
      compactLen,
      isScanned: true,
      hasMathFont: false,
      hasGarbledChars: false,
      hasMathSymbols: false,
      hasFragmentedMathLayout: false,
      hasFormulaOrGarbled: false,
      reasons: ['无有效电子文字层（疑似扫描件或空白页）'],
    };
  }

  const items = Array.isArray(textContent?.items) ? textContent.items : [];
  const styles = (textContent && typeof textContent.styles === 'object' && textContent.styles) ? textContent.styles : {};

  let explicitMathFontChars = 0;
  let symbolFontNonBulletTokens = 0;
  let nonEmptyItems = 0;
  let jitterMathFragments = 0;
  let prevY = null;
  let prevWasShortMath = false;

  for (const item of items) {
    const raw = typeof item?.str === 'string' ? item.str : '';
    const trimmed = raw.trim();
    if (!trimmed) continue;
    nonEmptyItems += 1;

    const fontName = typeof item.fontName === 'string' ? item.fontName : '';
    const fontFamily = typeof styles[fontName]?.fontFamily === 'string' ? styles[fontName].fontFamily : '';
    const fontDescriptor = `${fontName} ${fontFamily}`.trim();
    if (fontDescriptor) {
      if (EXPLICIT_MATH_FONT_RE.test(fontDescriptor)) {
        explicitMathFontChars += [...trimmed].length;
      } else if (SYMBOL_FONT_RE.test(fontDescriptor) && !BULLET_ONLY_RE.test(trimmed)) {
        symbolFontNonBulletTokens += 1;
      }
    }

    const y = Array.isArray(item.transform) && typeof item.transform[5] === 'number' ? item.transform[5] : null;
    const isShortMath = SHORT_MATH_TOKEN_RE.test(trimmed);
    if (isShortMath && prevWasShortMath && y !== null && prevY !== null) {
      const dy = Math.abs(y - prevY);
      if (dy >= 2 && dy <= 18) {
        jitterMathFragments += 1;
      }
    }
    prevY = y;
    prevWasShortMath = isShortMath;
  }

  const hasMathFont = explicitMathFontChars >= 2 || symbolFontNonBulletTokens >= 3;

  let replacementCount = 0;
  let puaCount = 0;
  for (const ch of compact) {
    const code = ch.codePointAt(0);
    if (code === 0xFFFD) {
      replacementCount += 1;
    } else if (code >= 0xE000 && code <= 0xF8FF && !COMMON_WORD_BULLET_PUA.has(code)) {
      puaCount += 1;
    }
  }
  const garbledTotal = replacementCount + puaCount;
  const hasGarbledChars = replacementCount >= 2 || puaCount >= 3 || (garbledTotal >= 2 && garbledTotal / compactLen >= 0.03);

  const strongMathCount = (text.match(STRONG_MATH_CHAR_RE) || []).length;
  const generalMathCount = (text.match(GENERAL_MATH_CHAR_RE) || []).length;
  const mathFuncCount = (text.match(MATH_FUNC_RE) || []).length;
  const equationSyntaxCount = (text.match(EQUATION_SYNTAX_RE) || []).length;
  const totalMathTokens = strongMathCount + generalMathCount;

  const hasMathSymbols = strongMathCount >= 2
    || (strongMathCount >= 1 && (generalMathCount >= 1 || mathFuncCount >= 1 || equationSyntaxCount >= 1))
    || totalMathTokens >= 6
    || (totalMathTokens >= 3 && totalMathTokens / compactLen >= 0.015)
    || mathFuncCount >= 2
    || equationSyntaxCount >= 2
    || (mathFuncCount >= 1 && equationSyntaxCount >= 1);

  const hasFragmentedMathLayout = jitterMathFragments >= 10 && jitterMathFragments / Math.max(1, nonEmptyItems) >= 0.15;

  const reasons = [];
  if (hasMathFont) reasons.push('检测到数学公式字体');
  if (hasMathSymbols) reasons.push('包含数学公式或特殊符号');
  if (hasFragmentedMathLayout) reasons.push('包含上下标/分式等复杂公式排版');
  if (hasGarbledChars) reasons.push('疑似字体编码乱码');

  return {
    compactLen,
    isScanned: false,
    hasMathFont,
    hasGarbledChars,
    hasMathSymbols,
    hasFragmentedMathLayout,
    hasFormulaOrGarbled: reasons.length > 0,
    reasons,
  };
}

export async function inspectPdfFile(file) {
  const pdfjsLib = await loadPdfJs();
  const data = new Uint8Array(await file.arrayBuffer());
  const loadingTask = pdfjsLib.getDocument({ data, useSystemFonts: true });
  const doc = await loadingTask.promise;
  const totalPages = doc.numPages || 0;
  if (totalPages < 1) {
    try { await loadingTask.destroy(); } catch { /* ignore */ }
    throw new Error('该 PDF 不包含可读取页面。');
  }
  const sampledCount = Math.min(totalPages, 12);
  let totalChars = 0;
  const scannedPages = [];
  const formulaPages = [];
  const reasonSet = new Set();

  for (let p = 1; p <= sampledCount; p += 1) {
    const page = await doc.getPage(p);
    const tc = await page.getTextContent();
    const text = reconstructPageLines(tc);
    const analysis = analyzePdfPageText(tc, text);
    totalChars += analysis.compactLen;
    if (analysis.isScanned) {
      scannedPages.push(p);
    } else if (analysis.hasFormulaOrGarbled) {
      formulaPages.push(p);
      for (const r of analysis.reasons) reasonSet.add(r);
    }
  }

  const avgChars = Math.round(totalChars / sampledCount);
  const allScanned = scannedPages.length === sampledCount;
  const hasFormulaOrGarbled = formulaPages.length > 0;
  const defaultEnd = Math.min(totalPages, 10);

  return {
    doc,
    loadingTask,
    totalPages,
    sampledCount,
    avgChars,
    scannedPages,
    formulaPages,
    warningReasons: [...reasonSet],
    allScanned,
    hasFormulaOrGarbled,
    fileName: file.name || '导入文档.pdf',
    defaultRange: totalPages === 1 ? '1' : `1-${defaultEnd}`,
  };
}

export async function extractPdfTextPages(doc, pageNumbers) {
  const sections = [];
  const emptyPages = [];
  const scannedPages = [];
  const formulaPages = [];
  const reasonSet = new Set();

  for (const p of pageNumbers) {
    const page = await doc.getPage(p);
    const tc = await page.getTextContent();
    const text = reconstructPageLines(tc);
    const analysis = analyzePdfPageText(tc, text);
    if (analysis.isScanned) {
      scannedPages.push(p);
      if (!text) emptyPages.push(p);
      continue;
    }
    if (analysis.hasFormulaOrGarbled) {
      formulaPages.push(p);
      for (const r of analysis.reasons) reasonSet.add(r);
    }
    sections.push(pageNumbers.length > 1 ? `【第 ${p} 页】\n${text}` : text);
  }

  return {
    text: sections.join('\n\n').trim(),
    emptyPages,
    scannedPages,
    formulaPages,
    warningReasons: [...reasonSet],
    allScanned: scannedPages.length === pageNumbers.length,
  };
}
