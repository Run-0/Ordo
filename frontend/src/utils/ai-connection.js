// Shared read-only AI status and local daily usage guard display for workbench and connect page.
export class AiConnectionStatus {
  constructor(onChange, { getHeaders = null, onUnauthorized = null } = {}) {
    this.onChange = onChange;
    this.getHeaders = typeof getHeaders === 'function' ? getHeaders : () => ({});
    this.onUnauthorized = typeof onUnauthorized === 'function' ? onUnauthorized : null;
    this.data = null;
    this.loading = false;
    this.pending = null;
    this.error = 'AI 状态尚未确认，请刷新。';
  }

  static labels = {
    ready: 'AI可尝试 · 本机护栏就绪',
    not_configured: 'AI未配置',
    daily_limit_reached: 'AI暂停 · 已达今日防刷上限',
    usage_paused: 'AI暂停 · 用量保护',
    request_locked: 'AI暂停 · 请求锁定',
    usage_unreadable: 'AI暂停 · 用量记录不可读',
  };

  static timestamp(value) {
    return typeof value === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? Date.parse(value) : NaN;
  }

  static time(value) {
    return new Intl.DateTimeFormat('zh-CN', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    }).format(new Date(value));
  }

  view() {
    const data = this.data;
    const availability = data?.availability;
    const fresh = Boolean(data && !this.loading);
    const canGenerateDraft = fresh && data.configured === true && availability.canGenerateDraft === true;
    let label = availability ? AiConnectionStatus.labels[availability.code] : 'AI状态未知 · 已禁用';
    let reason = availability?.message || this.error;
    if (this.loading) {
      label = 'AI状态读取中 · 已禁用';
      reason = '正在只读检查本机护栏状态，不调用外部模型。';
    }
    return {
      fresh,
      canGenerateDraft,
      label,
      reason,
      times: availability?.checkedAt
        ? '本机检查：' + AiConnectionStatus.time(availability.checkedAt) + '（北京时间 00:00 自动重置今日限额）'
        : '尚未检查 AI 护栏状态。',
      usageSummary: data?.usageSummary || null,
      code: availability?.code || 'unknown',
      lockInfo: availability?.lockInfo || null,
    };
  }

  invalidate() {
    this.data = null;
    this.error = 'AI 状态尚未确认，请刷新。';
    this.onChange();
  }

  refresh() {
    if (this.pending) return this.pending;
    this.loading = true;
    this.onChange();
    this.pending = (async () => {
      try {
        const doFetch = () => fetch('/api/connection/status', {
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { Accept: 'application/json', ...this.getHeaders() },
          signal: AbortSignal.timeout(20000),
        });
        let response = await doFetch();
        if (response.status === 401 && this.onUnauthorized) {
          const refreshed = await this.onUnauthorized();
          if (refreshed) response = await doFetch();
        }
        if (!response.ok) throw new Error('无法读取 AI 状态，请确认本机服务正常后刷新。');
        const data = await response.json();
        const availability = data?.availability;
        const summary = data?.usageSummary;
        const validNum = v => typeof v === 'number' && Number.isFinite(v) && v >= 0;
        const validSummary = summary === null || (
          summary && typeof summary === 'object'
          && validNum(summary.todaySpentCny)
          && validNum(summary.todayAttempts)
          && validNum(summary.totalSpentCny)
          && validNum(summary.totalAttempts)
          && typeof summary.unlimited === 'boolean'
          && (summary.dailyLimitCny === null || validNum(summary.dailyLimitCny))
        );
        if (typeof data?.configured !== 'boolean'
          || typeof data.provider !== 'string'
          || typeof data.model !== 'string'
          || !validSummary
          || !availability
          || !Object.hasOwn(AiConnectionStatus.labels, availability.code)
          || typeof availability.canGenerateDraft !== 'boolean'
          || (availability.code === 'ready') !== availability.canGenerateDraft
          || availability.remoteChecked !== false
          || typeof availability.message !== 'string'
          || !availability.message.trim()
          || !Number.isFinite(AiConnectionStatus.timestamp(availability.checkedAt))
          || (availability.canGenerateDraft && (summary === null || data.configured !== true))) {
          throw new Error('AI 状态格式异常，已禁用生成以防误操作。');
        }
        this.data = data;
        this.error = '';
        return data;
      } catch (error) {
        this.data = null;
        this.error = error?.name === 'TimeoutError'
          ? '读取 AI 状态超时，请点击刷新重试。'
          : error instanceof TypeError || error instanceof SyntaxError
            ? '无法读取 AI 状态，请确认本机服务正常后刷新。'
            : error.message;
        return null;
      } finally {
        this.loading = false;
        this.pending = null;
        this.onChange();
      }
    })();
    return this.pending;
  }
}
