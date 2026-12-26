import { PROVIDER_METAS } from '../../theme.js';

export const RESPONSES_SUFFIX_RE = /\/responses\/?$/i;

export const NON_CHAT_MODEL_RE = /(?:^|[-_.:/])(asr|tts|voiceclone|voicedesign|embedding|rerank|whisper|dall-e|moderation|realtime|audio|speech|video|image)(?:$|[-_.:/])/i;

export const API_PROTOCOL_OPTIONS = [
  {
    label: 'Chat Completions (/chat/completions)',
    value: 'openai_chat',
  },
  {
    label: 'Responses API (/responses)',
    value: 'openai_responses',
  },
];

export function defaultThinkingDialectForPreset(id) {
  if (id === 'Qwen') return 'dashscope';
  if (id === 'DeepSeek' || id === 'MiMo' || id === 'Zhipu' || id === 'Doubao') return 'deepseek_object';
  if (id === 'OpenAI') return 'openai_effort';
  return 'none';
}

export function matchesHostDomain(host, domain) {
  return host === domain || host.endsWith(`.${domain}`);
}

export function inferThinkingDialect(id, baseUrl = '') {
  const byPreset = defaultThinkingDialectForPreset(id);
  if (byPreset !== 'none') return byPreset;
  const raw = String(baseUrl || '').trim();
  if (!raw) return 'none';
  let host = '';
  try {
    host = new URL(raw).hostname.toLowerCase();
  } catch {
    return 'none';
  }
  if (!host) return 'none';
  if (
    matchesHostDomain(host, 'dashscope.aliyuncs.com')
    || matchesHostDomain(host, 'dashscope-intl.aliyuncs.com')
    || matchesHostDomain(host, 'maas.aliyuncs.com')
  ) {
    return 'dashscope';
  }
  if (
    matchesHostDomain(host, 'api.deepseek.com')
    || host.endsWith('.deepseek.com')
    || matchesHostDomain(host, 'volces.com')
    || matchesHostDomain(host, 'bigmodel.cn')
    || matchesHostDomain(host, 'xiaomimimo.com')
  ) {
    return 'deepseek_object';
  }
  if (matchesHostDomain(host, 'api.openai.com')) {
    return 'openai_effort';
  }
  return 'none';
}

export function resolveInitialThinkingDialect(provider) {
  const rawDialect = provider?.thinkingDialect || 'none';
  if (rawDialect !== 'none') return rawDialect;
  const inferred = inferThinkingDialect(provider?.id, provider?.baseUrl);
  return inferred !== 'none' ? inferred : 'none';
}

export function isNonChatModel(modelId) {
  return NON_CHAT_MODEL_RE.test(String(modelId || ''));
}

export function getThinkingModeOptions(l) {
  return [
    { label: l('跟随模型默认', 'Model default'), value: 'default' },
    { label: l('关闭思考', 'Disable thinking'), value: 'off' },
    { label: l('开启思考', 'Enable thinking'), value: 'on' },
  ];
}

export function getThinkingDialectOptions(l) {
  return [
    { label: l('百炼 / Qwen（enable_thinking）', 'Bailian / Qwen (enable_thinking)'), value: 'dashscope' },
    { label: l('DeepSeek / MiMo / 智谱 / 豆包（thinking.type）', 'DeepSeek / MiMo / Zhipu / Doubao (thinking.type)'), value: 'deepseek_object' },
    { label: l('OpenAI（reasoning_effort）', 'OpenAI (reasoning_effort)'), value: 'openai_effort' },
    { label: l('不发送参数', 'None'), value: 'none' },
  ];
}

export function buildFallbackProviders() {
  return Object.entries(PROVIDER_METAS).map(([id, meta]) => ({
    id,
    name: meta.name,
    custom: false,
    noKeyNeeded: Boolean(meta.noKeyNeeded),
    hasKey: false,
    keyHint: '',
    baseUrl: meta.baseUrl,
    keyLink: meta.keyLink || '',
    models: [],
    apiProtocol: 'openai_chat',
    thinkingMode: 'default',
    thinkingDialect: defaultThinkingDialectForPreset(id),
  }));
}
