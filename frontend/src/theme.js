// 动态主题系统：浅色 / 深色 / 跟随系统 + 6 组强调色 + 三档字号布局缩放 + 液态玻璃通透覆写
export const ACCENT_PRESETS = {
  coral: {
    id: 'coral',
    label: '珊瑚红',
    labelEn: 'Coral Red',
    swatch: '#ff2442',
    primary: '#ff2442',
    hover: '#e61e3a',
    pressed: '#cc1832',
    suppl: '#ff4d67',
    soft: 'rgba(255, 36, 66, 0.11)',
    ring: 'rgba(255, 36, 66, 0.16)',
    border: 'rgba(255, 36, 66, 0.30)',
    darkText: '#ff6b81',
  },
  blue: {
    id: 'blue',
    label: '苹果蓝',
    labelEn: 'Apple Blue',
    swatch: '#007aff',
    primary: '#007aff',
    hover: '#0066d6',
    pressed: '#0055b3',
    suppl: '#3395ff',
    soft: 'rgba(0, 122, 255, 0.11)',
    ring: 'rgba(0, 122, 255, 0.16)',
    border: 'rgba(0, 122, 255, 0.30)',
    darkText: '#60a5fa',
  },
  teal: {
    id: 'teal',
    label: '翡翠青',
    labelEn: 'Jade Teal',
    swatch: '#0f766e',
    primary: '#0f766e',
    hover: '#0d655e',
    pressed: '#0a524c',
    suppl: '#14b8a6',
    soft: 'rgba(15, 118, 110, 0.12)',
    ring: 'rgba(20, 184, 166, 0.18)',
    border: 'rgba(20, 184, 166, 0.32)',
    darkText: '#5eead4',
  },
  violet: {
    id: 'violet',
    label: '极光紫',
    labelEn: 'Aurora Violet',
    swatch: '#7c3aed',
    primary: '#7c3aed',
    hover: '#6d28d9',
    pressed: '#5b21b6',
    suppl: '#9333ea',
    soft: 'rgba(124, 58, 237, 0.12)',
    ring: 'rgba(124, 58, 237, 0.18)',
    border: 'rgba(124, 58, 237, 0.32)',
    darkText: '#c4b5fd',
  },
  amber: {
    id: 'amber',
    label: '琥珀橙',
    labelEn: 'Warm Amber',
    swatch: '#d97706',
    primary: '#d97706',
    hover: '#b45309',
    pressed: '#92400e',
    suppl: '#f59e0b',
    soft: 'rgba(217, 119, 6, 0.12)',
    ring: 'rgba(245, 158, 11, 0.20)',
    border: 'rgba(217, 119, 6, 0.34)',
    darkText: '#fcd34d',
  },
  graphite: {
    id: 'graphite',
    label: '墨曜石',
    labelEn: 'Graphite',
    swatch: '#475569',
    primary: '#475569',
    hover: '#334155',
    pressed: '#1e293b',
    suppl: '#64748b',
    soft: 'rgba(100, 116, 139, 0.14)',
    ring: 'rgba(100, 116, 139, 0.22)',
    border: 'rgba(100, 116, 139, 0.36)',
    darkText: '#cbd5e1',
  },
};

export const BG_PRESETS = {
  clean: {
    id: 'clean',
    label: '纯净留白',
    labelEn: 'Clean Paper',
    swatchLight: '#f6f6f8',
    swatchDark: '#16181e',
  },
  mist: {
    id: 'mist',
    label: '极淡晨雾',
    labelEn: 'Soft Mist',
    swatchLight: 'radial-gradient(circle at 25% 25%, #dbeafe 0%, #f5f3ff 55%, #f8fafc 100%)',
    swatchDark: 'radial-gradient(circle at 25% 25%, #1e3a5f 0%, #1e1b4b 55%, #0f1118 100%)',
  },
  aurora: {
    id: 'aurora',
    label: '柔彩薄纱',
    labelEn: 'Gentle Aurora',
    swatchLight: 'linear-gradient(135deg, #e0f2fe 0%, #f3e8ff 52%, #ffedd5 100%)',
    swatchDark: 'linear-gradient(135deg, #0c2b3d 0%, #271a3e 52%, #2c1d19 100%)',
  },
  dots: {
    id: 'dots',
    label: '微点纸纹',
    labelEn: 'Subtle Dots',
    swatchLight: 'radial-gradient(#94a3b8 1px, #f7f6f3 1px)',
    swatchDark: 'radial-gradient(#64748b 1px, #12141a 1px)',
  },
  grid: {
    id: 'grid',
    label: '极细格栅',
    labelEn: 'Fine Grid',
    swatchLight: 'linear-gradient(90deg, rgba(100,116,139,0.28) 1px, transparent 1px), linear-gradient(rgba(100,116,139,0.28) 1px, #f5f7fa 1px)',
    swatchDark: 'linear-gradient(90deg, rgba(148,163,184,0.25) 1px, transparent 1px), linear-gradient(rgba(148,163,184,0.25) 1px, #111319 1px)',
  },
};

export function resolveBgPreset(id) {
  return BG_PRESETS[id] || BG_PRESETS.clean;
}

export const FONT_SCALE_PRESETS = {
  s: {
    base: '12.5px',
    mini: '11px',
    tiny: '11.5px',
    small: '12px',
    medium: '12.5px',
    large: '14px',
    btnHMed: '32px',
    btnHSmall: '26px',
    btnHTiny: '22px',
    btnPadMed: '0 13px',
    btnPadSmall: '0 10px',
    inputHMed: '32px',
    inputHSmall: '26px',
    cardPad: '16px 18px',
  },
  m: {
    base: '14px',
    mini: '12px',
    tiny: '12px',
    small: '13px',
    medium: '14px',
    large: '15px',
    btnHMed: '36px',
    btnHSmall: '30px',
    btnHTiny: '24px',
    btnPadMed: '0 16px',
    btnPadSmall: '0 12px',
    inputHMed: '36px',
    inputHSmall: '30px',
    cardPad: '22px 24px',
  },
  l: {
    base: '16px',
    mini: '13px',
    tiny: '13.5px',
    small: '14.5px',
    medium: '16px',
    large: '17.5px',
    btnHMed: '42px',
    btnHSmall: '35px',
    btnHTiny: '28px',
    btnPadMed: '0 20px',
    btnPadSmall: '0 15px',
    inputHMed: '42px',
    inputHSmall: '35px',
    cardPad: '26px 30px',
  },
};

export function resolveAccentPreset(id) {
  return ACCENT_PRESETS[id] || ACCENT_PRESETS.coral;
}

export function buildThemeOverrides({ dark = false, accent = 'coral', liquidGlass = false, fontSize = 'm' } = {}) {
  const ac = resolveAccentPreset(accent);
  const fs = FONT_SCALE_PRESETS[fontSize] || FONT_SCALE_PRESETS.m;
  const borderBase = dark ? 'rgba(255, 255, 255, 0.12)' : 'rgba(0, 0, 0, 0.10)';
  const borderHover = dark ? 'rgba(255, 255, 255, 0.26)' : 'rgba(0, 0, 0, 0.20)';
  const surfaceColor = dark ? '#191c24' : '#ffffff';
  const popoverColor = dark ? '#181c26' : '#ffffff';
  const inputBg = dark ? '#14161c' : '#ffffff';

  return {
    common: {
      primaryColor: ac.primary,
      primaryColorHover: ac.hover,
      primaryColorPressed: ac.pressed,
      primaryColorSuppl: ac.suppl,
      infoColor: dark ? '#60a5fa' : '#007aff',
      infoColorHover: dark ? '#93c5fd' : '#0066d6',
      infoColorPressed: dark ? '#3b82f6' : '#0055b3',
      successColor: dark ? '#34d399' : '#047857',
      successColorHover: dark ? '#6ee7b7' : '#065f46',
      successColorPressed: dark ? '#10b981' : '#064e3b',
      warningColor: dark ? '#fbbf24' : '#b45309',
      warningColorHover: dark ? '#fcd34d' : '#92400e',
      warningColorPressed: dark ? '#f59e0b' : '#78350f',
      errorColor: dark ? '#fb7185' : '#e11d48',
      errorColorHover: dark ? '#fda4af' : '#be123c',
      errorColorPressed: dark ? '#f43f5e' : '#9f1239',
      bodyColor: liquidGlass ? (dark ? '#0f1116' : '#f3f4f7') : (dark ? '#111215' : '#fafafa'),
      cardColor: surfaceColor,
      modalColor: popoverColor,
      popoverColor,
      tableColor: surfaceColor,
      inputColor: inputBg,
      inputColorDisabled: dark ? 'rgba(255, 255, 255, 0.04)' : '#f2f2f7',
      textColorBase: dark ? '#f2f2f7' : '#1d1d1f',
      textColor1: dark ? '#f2f2f7' : '#1d1d1f',
      textColor2: dark ? '#c7c7cc' : '#48484a',
      textColor3: dark ? '#8e8e93' : '#86868b',
      placeholderColor: dark ? '#6e6e73' : '#aeaeb2',
      borderColor: borderBase,
      dividerColor: dark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(0, 0, 0, 0.07)',
      borderRadius: '12px',
      borderRadiusSmall: '8px',
      fontFamily: '-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif',
      fontSize: fs.base,
      fontSizeMini: fs.mini,
      fontSizeTiny: fs.tiny,
      fontSizeSmall: fs.small,
      fontSizeMedium: fs.medium,
      fontSizeLarge: fs.large,
    },
    Button: {
      borderRadiusMedium: '10px',
      borderRadiusSmall: '8px',
      borderRadiusTiny: '7px',
      fontWeight: '500',
      heightMedium: fs.btnHMed,
      heightSmall: fs.btnHSmall,
      heightTiny: fs.btnHTiny,
      fontSizeMedium: fs.medium,
      fontSizeSmall: fs.small,
      fontSizeTiny: fs.tiny,
      paddingMedium: fs.btnPadMed,
      paddingSmall: fs.btnPadSmall,
      textColorPrimary: '#ffffff',
      textColorHoverPrimary: '#ffffff',
      textColorPressedPrimary: '#ffffff',
      textColorFocusPrimary: '#ffffff',
      textColorDisabledPrimary: 'rgba(255, 255, 255, 0.88)',
      textColorTextPrimary: dark ? ac.darkText : ac.primary,
      textColorTextHoverPrimary: dark ? '#ffffff' : ac.hover,
      textColorGhostPrimary: dark ? ac.darkText : ac.primary,
      colorSecondaryPrimary: dark ? 'rgba(255, 255, 255, 0.10)' : ac.soft,
      colorSecondaryHoverPrimary: dark ? 'rgba(255, 255, 255, 0.16)' : ac.ring,
    },
    Card: {
      borderRadius: '14px',
      paddingMedium: fs.cardPad,
      borderColor: borderBase,
    },
    Input: {
      borderRadius: '10px',
      heightMedium: fs.inputHMed,
      heightSmall: fs.inputHSmall,
      fontSizeMedium: fs.medium,
      fontSizeSmall: fs.small,
      border: `1px solid ${borderBase}`,
      borderHover: `1px solid ${borderHover}`,
      borderFocus: `1px solid ${ac.primary}`,
      boxShadowFocus: `0 0 0 3px ${ac.ring}`,
    },
    Select: {
      peers: {
        InternalSelection: {
          borderRadius: '10px',
          heightMedium: fs.inputHMed,
          heightSmall: fs.inputHSmall,
          fontSizeMedium: fs.medium,
          fontSizeSmall: fs.small,
          border: `1px solid ${borderBase}`,
          borderHover: `1px solid ${borderHover}`,
          borderActive: `1px solid ${ac.primary}`,
          borderFocus: `1px solid ${ac.primary}`,
          boxShadowFocus: `0 0 0 3px ${ac.ring}`,
        },
        InternalSelectMenu: {
          borderRadius: '12px',
          optionFontSizeMedium: fs.medium,
          optionFontSizeSmall: fs.small,
        },
      },
    },
    Form: {
      labelFontSizeTopMedium: fs.small,
      labelFontSizeTopSmall: fs.tiny,
    },
    Tabs: {
      tabBorderRadius: '10px',
      colorSegment: dark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(118, 118, 128, 0.12)',
      tabColorSegment: liquidGlass
        ? (dark ? 'rgba(255, 255, 255, 0.16)' : 'rgba(255, 255, 255, 0.82)')
        : (dark ? '#2a2d36' : '#ffffff'),
      tabFontWeightActive: '600',
      tabTextColorActiveSegment: dark ? '#f2f2f7' : '#1d1d1f',
      tabTextColorSegment: dark ? '#a1a1a6' : '#6e6e73',
    },
    Dialog: {
      borderRadius: '22px',
    },
    Modal: {
      borderRadius: '22px',
      boxShadow: dark ? '0 26px 64px rgba(0, 0, 0, 0.62)' : '0 24px 60px rgba(15, 23, 42, 0.18)',
    },
    Dropdown: {
      borderRadius: '13px',
      boxShadow: dark ? '0 20px 50px rgba(0, 0, 0, 0.58)' : '0 16px 42px rgba(15, 23, 42, 0.14)',
    },
    Popover: {
      borderRadius: '14px',
      boxShadow: dark ? '0 18px 46px rgba(0, 0, 0, 0.62)' : '0 14px 36px rgba(15, 23, 42, 0.14)',
    },
    Tooltip: {
      color: dark ? '#272b36' : '#1d1d1f',
      textColor: '#ffffff',
      borderRadius: '10px',
      padding: '6px 11px',
      boxShadow: dark ? '0 10px 26px rgba(0, 0, 0, 0.55)' : '0 8px 20px rgba(15, 23, 42, 0.22)',
    },
    Tag: {
      borderRadius: '999px',
    },
    Alert: {
      borderRadius: '12px',
    },
  };
}

export const iosThemeOverrides = buildThemeOverrides();

export const PAGE_NAMES = {
  planning: '待写选题',
  idea: '评估新想法',
  studio: '创作空间',
  video: '视频制作',
  sources: '知识库',
  publish: '发布管理',
  report: '数据复盘',
  diagnose: 'AI 诊断',
};

export const STATUS_META = {
  idea: { label: '待起草', type: 'default' },
  draft: { label: '草稿', type: 'warning' },
  reviewed: { label: '已检查', type: 'info' },
  approved: { label: '待发布', type: 'success' },
  published: { label: '已发布', type: 'success' },
};

export const PROVIDER_METAS = {
  DeepSeek: { name: 'DeepSeek', baseUrl: 'https://api.deepseek.com', keyLink: 'https://platform.deepseek.com/api_keys' },
  Qwen: { name: '通义千问 Qwen', baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1', keyLink: 'https://bailian.console.aliyun.com/' },
  Kimi: { name: 'Kimi / 月之暗面', baseUrl: 'https://api.moonshot.cn/v1', keyLink: 'https://platform.moonshot.cn/console/api-keys' },
  Zhipu: { name: '智谱 GLM', baseUrl: 'https://open.bigmodel.cn/api/paas/v4', keyLink: 'https://open.bigmodel.cn/' },
  MiMo: { name: '小米 MiMo', baseUrl: 'https://api.xiaomimimo.com/v1', keyLink: 'https://platform.xiaomimimo.com' },
  SiliconFlow: { name: '硅基流动 SiliconFlow', baseUrl: 'https://api.siliconflow.cn/v1', keyLink: 'https://cloud.siliconflow.cn/' },
  OpenAI: { name: 'OpenAI', baseUrl: 'https://api.openai.com/v1', keyLink: 'https://platform.openai.com/api-keys' },
  Gemini: { name: 'Google Gemini', baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai', keyLink: 'https://aistudio.google.com/app/apikey' },
  Ollama: { name: '本地 Ollama', baseUrl: 'http://127.0.0.1:11434/v1', keyLink: '', noKeyNeeded: true },
};
