import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { GlobalFonts } from '@napi-rs/canvas';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BUNDLED_FONTS_DIR = path.resolve(__dirname, '..', 'fonts');

let registered = false;
let resolvedFamilies = {
  sans: '"Noto Sans SC", "Microsoft YaHei", sans-serif',
  serif: '"Noto Serif SC", "Noto Sans SC", serif',
  mono: '"JetBrains Mono", "Noto Sans SC", "Consolas", monospace',
};

function tryRegister(filePath, alias) {
  try {
    if (filePath && fs.existsSync(filePath)) {
      GlobalFonts.registerFromPath(filePath, alias);
      return true;
    }
  } catch {
    // Ignore unsupported TTC/font errors and continue fallback chain
  }
  return false;
}

export function ensureFontsRegistered() {
  if (registered) return resolvedFamilies;
  registered = true;

  let hasSans = false;
  let hasSerif = false;
  let hasMono = false;

  // 1. Bundled project fonts first (highest priority, deterministic across OS)
  if (fs.existsSync(BUNDLED_FONTS_DIR)) {
    for (const file of fs.readdirSync(BUNDLED_FONTS_DIR)) {
      const full = path.join(BUNDLED_FONTS_DIR, file);
      const lower = file.toLowerCase();
      if (!/\.(ttf|otf|ttc)$/i.test(lower)) continue;
      if (lower.includes('mono') || lower.includes('jetbrains')) {
        hasMono = tryRegister(full, 'JetBrains Mono') || hasMono;
      } else if (lower.includes('serif')) {
        hasSerif = tryRegister(full, 'Noto Serif SC') || hasSerif;
      } else {
        hasSans = tryRegister(full, 'Noto Sans SC') || hasSans;
      }
    }
  }

  // 2. Linux container standard paths (fonts-noto-cjk + fonts-jetbrains-mono)
  const linuxSans = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
  ];
  const linuxSerif = [
    '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc',
  ];
  const linuxMono = [
    '/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf',
    '/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',
  ];

  // 3. Windows dev paths
  const winSans = [
    'C:\\Windows\\Fonts\\Noto Sans SC (TrueType).otf',
    'C:\\Windows\\Fonts\\Noto Sans SC Bold (TrueType).otf',
    'C:\\Windows\\Fonts\\Noto Sans SC Medium (TrueType).otf',
    'C:\\Windows\\Fonts\\simhei.ttf',
    'C:\\Windows\\Fonts\\msyh.ttc',
  ];
  const winMono = [
    'C:\\Windows\\Fonts\\consola.ttf',
    'C:\\Windows\\Fonts\\consolab.ttf',
  ];

  if (!hasSans) {
    for (const p of [...linuxSans, ...winSans]) {
      hasSans = tryRegister(p, 'Noto Sans SC') || hasSans;
    }
  }
  if (!hasSerif) {
    for (const p of linuxSerif) {
      hasSerif = tryRegister(p, 'Noto Serif SC') || hasSerif;
    }
  }
  if (!hasMono) {
    for (const p of [...linuxMono, ...winMono]) {
      hasMono = tryRegister(p, 'JetBrains Mono') || hasMono;
    }
  }

  resolvedFamilies = {
    sans: hasSans ? '"Noto Sans SC", sans-serif' : 'sans-serif',
    serif: hasSerif ? '"Noto Serif SC", "Noto Sans SC", serif' : (hasSans ? '"Noto Sans SC", serif' : 'serif'),
    mono: hasMono
      ? (hasSans ? '"JetBrains Mono", "Noto Sans SC", monospace' : '"JetBrains Mono", monospace')
      : (hasSans ? '"Noto Sans SC", monospace' : 'monospace'),
  };
  return resolvedFamilies;
}
