import { reactive, computed } from 'vue';

function shouldSkipAutoRefresh(path) {
  return [
    '/api/auth/login',
    '/api/auth/register',
    '/api/auth/refresh',
    '/api/auth/send-code',
    '/api/auth/reset-password',
    '/api/auth/logout',
  ].includes(path);
}

export function useWorkbenchHttp({ getActiveAiSignal }) {
  const auth = reactive({
    mode: 'local',
    mailMode: 'console',
    user: null,
    ready: false,
  });
  let accessToken = '';
  let refreshPromise = null;

  const authRequired = computed(() => auth.mode === 'multi_tenant' && !auth.user);

  function setSession(data) {
    accessToken = typeof data?.accessToken === 'string' ? data.accessToken : '';
    auth.user = data?.user && typeof data.user === 'object' ? data.user : null;
  }

  function clearSession() {
    accessToken = '';
    auth.user = null;
  }

  function authHeaders() {
    return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
  }

  async function tryRefreshSession() {
    if (refreshPromise) return refreshPromise;
    refreshPromise = (async () => {
      try {
        const res = await fetch('/api/auth/refresh', {
          method: 'POST',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
          body: '{}',
          signal: AbortSignal.timeout(15000),
        });
        if (!res.ok) {
          clearSession();
          return false;
        }
        const data = await res.json();
        if (!data?.accessToken || !data?.user) {
          clearSession();
          return false;
        }
        setSession(data);
        return true;
      } catch (err) {
        console.debug('[workbench-http] session refresh failed', err);
        clearSession();
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
    return refreshPromise;
  }

  async function rawFetch(path, options = {}) {
    const controller = new AbortController();
    const method = options.method || 'GET';
    const requestBody = options.body === undefined && ['POST', 'PATCH', 'DELETE'].includes(method) ? {} : options.body;
    const isVideoLongCall = (method === 'POST' || method === 'PUT') && /^\/api\/video\//.test(path);
    const isLongAiCall = (method === 'POST' || method === 'PUT') && (
      /^\/api\/items\/[^/]+\/(?:ai-draft|ai-refine|review)$/.test(path)
      || isVideoLongCall
      || path === '/api/plan/ai-suggest'
      || path === '/api/plan/evaluate-idea'
      || path === '/api/report/ai-diagnose'
    );
    const defaultTimeoutMs = isVideoLongCall ? 420000 : (isLongAiCall ? 180000 : 20000);
    const timeoutMs = Number.isFinite(options.timeoutMs) ? options.timeoutMs : defaultTimeoutMs;
    let userAborted = false;
    const externalSignal = options.signal || (isLongAiCall && !isVideoLongCall ? getActiveAiSignal?.() : null);
    const onExternalAbort = () => {
      userAborted = true;
      controller.abort('USER_CANCELLED');
    };
    if (externalSignal) {
      if (externalSignal.aborted) {
        onExternalAbort();
      } else {
        externalSignal.addEventListener('abort', onExternalAbort, { once: true });
      }
    }
    const timeout = window.setTimeout(() => controller.abort('TIMEOUT'), timeoutMs);
    const perform = () => {
      const isFormData = typeof FormData !== 'undefined' && requestBody instanceof FormData;
      const headers = {
        Accept: options.accept || 'application/json',
        ...authHeaders(),
        ...(requestBody === undefined || isFormData ? {} : { 'Content-Type': 'application/json' }),
      };
      return fetch(path, {
        method,
        credentials: 'same-origin',
        cache: 'no-store',
        signal: controller.signal,
        headers,
        body: requestBody === undefined ? undefined : (isFormData ? requestBody : JSON.stringify(requestBody)),
      });
    };
    try {
      let response = await perform();
      if (response.status === 401 && auth.mode === 'multi_tenant' && !shouldSkipAutoRefresh(path)) {
        const refreshed = await tryRefreshSession();
        if (refreshed) {
          response = await perform();
        } else {
          clearSession();
        }
      }
      return response;
    } catch (error) {
      if (userAborted || externalSignal?.aborted) {
        const cancelledErr = new Error('已停止生成，原有内容已保留。');
        cancelledErr.code = 'USER_CANCELLED';
        cancelledErr.cancelled = true;
        throw cancelledErr;
      }
      if (error.name === 'AbortError') throw new Error('请求超时，请检查状态后重试。');
      if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认服务已启动。');
      throw error;
    } finally {
      window.clearTimeout(timeout);
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort);
      }
    }
  }

  async function request(path, options = {}) {
    const method = options.method || 'GET';
    const response = await rawFetch(path, options);
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error(method === 'GET' ? '本地服务没有返回有效数据。' : '服务返回格式异常，请刷新确认。');
    }
    if (!response.ok) {
      const failure = new Error(typeof data?.error === 'string' ? data.error : '操作未完成，请稍后重试。');
      if (typeof data?.code === 'string') failure.code = data.code;
      if (data && typeof data === 'object') failure.data = data;
      throw failure;
    }
    return data;
  }

  async function streamSseGet(path, onEvent, options = {}) {
    const signal = options?.signal || null;
    const response = await rawFetch(path, {
      method: 'GET',
      accept: 'text/event-stream',
      timeoutMs: 900000,
      signal,
    });
    if (!response.ok || !response.body) {
      throw new Error('进度流连接失败。');
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    const onAbort = () => {
      try { void reader.cancel(); } catch (err) { console.debug('[workbench-http] sse cancel skipped', err); }
    };
    if (signal) {
      if (signal.aborted) onAbort();
      else signal.addEventListener('abort', onAbort, { once: true });
    }
    const dispatch = block => {
      if (!block.trim()) return;
      let eventName = 'message';
      const dataLines = [];
      for (const rawLine of block.split(/\r?\n/)) {
        if (rawLine.startsWith('event:')) eventName = rawLine.slice(6).trim();
        else if (rawLine.startsWith('data:')) dataLines.push(rawLine.slice(5).trim());
      }
      if (!dataLines.length) return;
      try {
        const parsed = JSON.parse(dataLines.join('\n'));
        if (typeof onEvent === 'function') onEvent(eventName, parsed);
      } catch (err) {
        console.debug('[workbench-http] ignore sse keepalive/chunk', err);
      }
    };
    try {
      while (true) {
        if (signal?.aborted) {
          const cancelledErr = new Error('已停止生成，原有内容已保留。');
          cancelledErr.code = 'USER_CANCELLED';
          cancelledErr.cancelled = true;
          throw cancelledErr;
        }
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf('\n\n')) !== -1) {
          const block = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          dispatch(block);
        }
      }
      if (buffer.trim()) dispatch(buffer);
    } catch (err) {
      if (signal?.aborted) {
        const cancelledErr = new Error('已停止生成，原有内容已保留。');
        cancelledErr.code = 'USER_CANCELLED';
        cancelledErr.cancelled = true;
        throw cancelledErr;
      }
      throw err;
    } finally {
      if (signal) signal.removeEventListener('abort', onAbort);
      reader.releaseLock();
    }
  }

  async function requestSse(path, { body = {}, onStatus = null, onDelta = null, signal = null } = {}) {
    const activeSignal = signal || getActiveAiSignal?.() || null;
    const response = await rawFetch(path, {
      method: 'POST',
      body,
      accept: 'text/event-stream',
      signal: activeSignal,
    });
    const contentType = String(response.headers?.get?.('content-type') || '').toLowerCase();
    if (!response.ok || !contentType.includes('text/event-stream') || !response.body) {
      let data;
      try {
        data = await response.json();
      } catch {
        throw new Error('服务返回格式异常，请刷新确认。');
      }
      if (!response.ok) {
        const failure = new Error(typeof data?.error === 'string' ? data.error : '操作未完成，请稍后重试。');
        if (typeof data?.code === 'string') failure.code = data.code;
        if (data && typeof data === 'object') failure.data = data;
        throw failure;
      }
      return data;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let finalResult = null;
    let streamError = null;
    const onAbort = () => {
      try { void reader.cancel(); } catch (err) { console.debug('[workbench-http] sse cancel skipped', err); }
    };
    if (activeSignal) {
      if (activeSignal.aborted) onAbort();
      else activeSignal.addEventListener('abort', onAbort, { once: true });
    }

    const handleBlock = block => {
      if (!block.trim()) return;
      let eventName = 'message';
      const dataLines = [];
      for (const rawLine of block.split(/\r?\n/)) {
        if (rawLine.startsWith('event:')) eventName = rawLine.slice(6).trim();
        else if (rawLine.startsWith('data:')) dataLines.push(rawLine.slice(5).trim());
      }
      if (!dataLines.length) return;
      let parsed;
      try { parsed = JSON.parse(dataLines.join('\n')); } catch { return; }
      if (eventName === 'status') {
        if (typeof onStatus === 'function' && typeof parsed?.message === 'string') onStatus(parsed.message);
      } else if (eventName === 'delta') {
        if (typeof onDelta === 'function') onDelta(parsed);
      } else if (eventName === 'done') {
        finalResult = parsed;
      } else if (eventName === 'error') {
        const err = new Error(typeof parsed?.error === 'string' ? parsed.error : 'AI 生成没有完成，原稿已保留。');
        if (typeof parsed?.code === 'string') err.code = parsed.code;
        if (err.code === 'USER_CANCELLED') err.cancelled = true;
        if (parsed && typeof parsed === 'object') err.data = parsed;
        streamError = err;
      }
    };

    try {
      while (true) {
        if (activeSignal?.aborted) {
          const cancelledErr = new Error('已停止生成，原稿已保留。');
          cancelledErr.code = 'USER_CANCELLED';
          cancelledErr.cancelled = true;
          throw cancelledErr;
        }
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() ?? '';
        for (const block of blocks) handleBlock(block);
      }
      buffer += decoder.decode();
      if (buffer.trim()) handleBlock(buffer);
    } catch (err) {
      if (activeSignal?.aborted) {
        const cancelledErr = new Error('已停止生成，原稿已保留。');
        cancelledErr.code = 'USER_CANCELLED';
        cancelledErr.cancelled = true;
        throw cancelledErr;
      }
      throw err;
    } finally {
      if (activeSignal) activeSignal.removeEventListener('abort', onAbort);
      reader.releaseLock();
    }

    if (streamError) throw streamError;
    if (finalResult === null) throw new Error('流式连接意外中断，已保留原稿。');
    return finalResult;
  }

  return {
    auth,
    authRequired,
    setSession,
    clearSession,
    authHeaders,
    tryRefreshSession,
    rawFetch,
    request,
    streamSseGet,
    requestSse,
  };
}
