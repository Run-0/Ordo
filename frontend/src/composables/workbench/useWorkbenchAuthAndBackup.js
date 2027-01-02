import { getPageTitle } from '../../i18n/index.js';

export function useWorkbenchAuthAndBackup({
  auth,
  state,
  busy,
  bootLoading,
  bootError,
  prefs,
  l,
  page,
  editorDirty,
  metricsDirty,
  profileDirty,
  studioDismissed,
  allowPublishedView,
  allowApprovedView,
  selectedId,
  setSession,
  clearSession,
  tryRefreshSession,
  rawFetch,
  request,
  validateState,
  loadConnectionStatus,
  syncEditorFromCurrent,
  loadReport,
  invalidateReport,
  confirmAction,
  showToast,
  resetNavigationOnLogout,
  resetAiStateOnLogout,
}) {
  async function enterWorkspace() {
    loadConnectionStatus();
    state.value = validateState(await request('/api/state'));
    document.title = `${getPageTitle(page.value, prefs.locale)} · Ordo`;
    syncEditorFromCurrent(true);
    if (page.value === 'report' || page.value === 'diagnose') loadReport();
  }

  async function boot() {
    if (busy.value && !bootLoading.value) return;
    bootLoading.value = true;
    bootError.value = '';
    try {
      const healthRes = await fetch('/api/health', {
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal: AbortSignal.timeout(15000),
      });
      if (healthRes.ok) {
        const health = await healthRes.json();
        auth.mode = health?.authMode === 'multi_tenant' ? 'multi_tenant' : 'local';
        auth.mailMode = typeof health?.mailMode === 'string' ? health.mailMode : 'console';
      }
      if (auth.mode === 'multi_tenant') {
        const resumed = await tryRefreshSession();
        auth.ready = true;
        if (!resumed) return;
      } else {
        auth.user = { id: 1, email: 'local@workbench.invalid', displayName: '本地用户', role: 'admin' };
        auth.ready = true;
      }
      await enterWorkspace();
    } catch (error) {
      bootError.value = error instanceof Error ? error.message : '读取状态失败';
    } finally {
      bootLoading.value = false;
    }
  }

  async function fetchAuthCaptcha() {
    return request('/api/auth/captcha');
  }

  async function verifyAuthCaptcha({ challengeId, offsetX, durationMs, trail }) {
    return request('/api/auth/captcha/verify', {
      method: 'POST',
      body: { challengeId, offsetX, durationMs, trail },
    });
  }

  async function sendAuthCode({ email, purpose, captchaToken }) {
    return request('/api/auth/send-code', { method: 'POST', body: { email, purpose, captchaToken } });
  }

  async function registerAccount({ email, code, password, displayName }) {
    const res = await request('/api/auth/register', {
      method: 'POST',
      body: { email, code, password, displayName },
    });
    setSession(res);
    await enterWorkspace();
    if (res?.claimedLegacy) {
      showToast('注册成功：已绑定管理员并继承原有本地创作资料');
    } else {
      showToast(l('欢迎加入 Ordo', 'Welcome to Ordo'));
    }
    return res;
  }

  async function loginAccount({ email, password }) {
    const res = await request('/api/auth/login', {
      method: 'POST',
      body: { email, password },
    });
    setSession(res);
    await enterWorkspace();
    const who = res?.user?.displayName || res?.user?.email || '';
    showToast(l(`欢迎回来，${who}`, `Welcome back, ${who}`));
    return res;
  }

  async function loginWithCode({ email, code }) {
    const res = await request('/api/auth/login-code', {
      method: 'POST',
      body: { email, code },
    });
    setSession(res);
    await enterWorkspace();
    const who = res?.user?.displayName || res?.user?.email || '';
    showToast(l(`欢迎回来，${who}`, `Welcome back, ${who}`));
    return res;
  }

  function resetPasswordAccount({ email, code, newPassword }) {
    return request('/api/auth/reset-password', {
      method: 'POST',
      body: { email, code, newPassword },
    });
  }

  async function changePasswordAccount({ currentPassword, newPassword }) {
    const res = await request('/api/auth/change-password', {
      method: 'POST',
      body: { currentPassword, newPassword },
    });
    setSession(res);
    showToast('密码已更新，其余设备已强制退出');
    return res;
  }

  async function logoutAccount(allDevices = false) {
    if (editorDirty.value || metricsDirty.value || profileDirty.value) {
      const ok = await confirmAction({
        title: '有未保存的编辑内容',
        content: '退出登录会清空当前未保存的页面编辑，确定继续退出吗？',
        positiveText: '放弃修改并退出',
        negativeText: '返回保存',
        type: 'warning',
      });
      if (!ok) return false;
    }
    try {
      await request('/api/auth/logout', { method: 'POST', body: { allDevices } });
    } catch (err) {
      console.debug('[workbench-auth] logout request ignored', err);
    }
    clearSession();
    state.value = null;
    resetNavigationOnLogout();
    resetAiStateOnLogout();
    showToast(allDevices ? '已退出当前账号及所有关联设备' : '已安全退出登录');
    return true;
  }

  async function downloadWorkspaceBackup() {
    const response = await rawFetch('/api/export', { method: 'GET' });
    if (!response.ok) {
      let msg = '备份下载失败，请刷新确认登录状态后重试。';
      try {
        const err = await response.json();
        if (typeof err?.error === 'string') msg = err.error;
      } catch (parseErr) {
        console.debug('[workbench-backup] error body parse skipped', parseErr);
      }
      throw new Error(msg);
    }
    const text = await response.text();
    const blob = new Blob([text], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `solo-workspace-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    showToast('已导出个人完整备份 (.json)');
  }

  async function restoreWorkspaceBackup(backupData) {
    const nextState = await request('/api/import-backup', {
      method: 'POST',
      body: backupData,
    });
    state.value = validateState(nextState);
    studioDismissed.value = false;
    allowPublishedView.value = false;
    allowApprovedView.value = false;
    selectedId.value = null;
    syncEditorFromCurrent(true);
    invalidateReport();
    if (page.value === 'report' || page.value === 'diagnose') void loadReport();
    showToast('已从备份恢复工作区数据（原数据已自动备份）');
    return state.value;
  }

  return {
    boot,
    fetchAuthCaptcha,
    verifyAuthCaptcha,
    sendAuthCode,
    registerAccount,
    loginAccount,
    loginWithCode,
    resetPasswordAccount,
    changePasswordAccount,
    logoutAccount,
    downloadWorkspaceBackup,
    restoreWorkspaceBackup,
  };
}
