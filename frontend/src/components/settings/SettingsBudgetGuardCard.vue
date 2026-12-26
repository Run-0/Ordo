<template>
  <div class="ios-inset-panel" style="gap:8px;">
    <div class="ios-header-row">
      <strong id="connection-message" style="font-size:14px;">{{ headerStatusText }}</strong>
      <n-button id="refresh-ai-status" size="small" secondary :disabled="wb.busy.value || Boolean(wb.aiConnection.loading)" @click="refreshAllAi">
        {{ wb.l('刷新状态', 'Refresh Status') }}
      </n-button>
    </div>
    <p v-if="wb.remoteBalanceText.value" id="connection-remote-balance" class="muted-label">{{ wb.remoteBalanceText.value }}</p>
    <p id="connection-budget" class="muted-label">{{ budgetLine }}</p>
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:4px;padding-top:10px;border-top:1px solid var(--divider);">
      <span style="font-size:12.5px;color:var(--text-secondary);font-weight:500;">{{ wb.l('每日防刷上限（元）', 'Daily Spend Cap (CNY)') }}</span>
      <n-input-number
        id="daily-limit-input"
        v-model:value="dailyLimitInput"
        :min="0.5"
        :max="1000"
        :step="1"
        size="small"
        :placeholder="dailyUnlimited ? wb.l('不限制', 'Unlimited') : wb.l('输入上限', 'Limit')"
        :disabled="wb.busy.value || dailyUnlimited"
        style="width:118px;"
        @focus="onGuardInputFocus"
        @blur="onGuardInputBlur"
        @keydown.enter.prevent="commitGuardInput()"
      />
      <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;font-size:12.5px;color:var(--text-secondary);">
        <n-switch
          id="daily-unlimited-switch"
          v-model:value="dailyUnlimited"
          size="small"
          :disabled="wb.busy.value"
          @update:value="onToggleUnlimited"
        />
        <span>{{ wb.l('不限制', 'Unlimited') }}</span>
      </label>
      <n-button
        v-show="!dailyUnlimited"
        id="save-guard-btn"
        size="small"
        secondary
        :disabled="wb.busy.value"
        @click="saveGuard()"
      >
        {{ wb.l('应用', 'Apply') }}
      </n-button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import { NButton, NInputNumber, NSwitch } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
});

const statusView = computed(() => props.wb.connectionView.value || { reason: '', usageSummary: null });

const dailyLimitInput = ref(null);
const lastKnownLimit = ref(5);
const dailyUnlimited = ref(false);
const guardError = ref('');
const guardEditing = ref(false);
let blurGuardTimer = null;

const headerStatusText = computed(() => {
  const data = props.wb.connectionData.value;
  if (data?.configured) return `当前使用：${data.providerName || data.provider} · ${data.model}`;
  return statusView.value.reason;
});

const budgetLine = computed(() => {
  const s = statusView.value.usageSummary;
  if (!s) return props.wb.aiConnection.loading ? props.wb.l('读取中…', 'Loading…') : '';
  return s.unlimited
    ? props.wb.l('每日防刷上限：不限制', 'Daily spend cap: Unlimited')
    : props.wb.l(`每日防刷上限：¥${Number(s.dailyLimitCny).toFixed(2)}/天`, `Daily spend cap: ¥${Number(s.dailyLimitCny).toFixed(2)}/day`);
});

function syncFromSummary(summary) {
  if (!summary) return;
  const rawLast = typeof summary.lastDailyLimitCny === 'number' && Number.isFinite(summary.lastDailyLimitCny) && summary.lastDailyLimitCny >= 0.5
    ? summary.lastDailyLimitCny : null;
  const currentLimit = typeof summary.dailyLimitCny === 'number' && Number.isFinite(summary.dailyLimitCny) && summary.dailyLimitCny >= 0.5
    ? summary.dailyLimitCny : null;
  if (rawLast !== null) lastKnownLimit.value = rawLast;
  else if (currentLimit !== null) lastKnownLimit.value = currentLimit;
  if (!guardEditing.value) {
    dailyUnlimited.value = Boolean(summary.unlimited);
    dailyLimitInput.value = summary.unlimited ? null : (currentLimit ?? lastKnownLimit.value);
  }
}

watch(() => props.wb.connectionData.value?.usageSummary, summary => {
  syncFromSummary(summary);
}, { immediate: true });

function clearTimer() {
  if (blurGuardTimer) {
    window.clearTimeout(blurGuardTimer);
    blurGuardTimer = null;
  }
}

function refreshAllAi() {
  if (props.wb.busy.value) return;
  props.wb.loadConnectionStatus();
  props.wb.loadRemoteBalance();
}

function parseValidDailyLimit(nextUnlimited) {
  if (nextUnlimited) return null;
  const numeric = Number(dailyLimitInput.value);
  if (dailyLimitInput.value === null || dailyLimitInput.value === '' || !Number.isFinite(numeric) || numeric < 0.5 || numeric > 1000) {
    throw new Error('每日防刷上限须为 0.5 到 1000 之间的数字。');
  }
  return Math.round(numeric * 100) / 100;
}

async function persistGuardRequest(nextLimit, { showToast = true } = {}) {
  guardError.value = '';
  await props.wb.request('/api/connection/guard', {
    method: 'POST',
    body: { dailyLimitCny: nextLimit },
  });
  await props.wb.loadConnectionStatus();
  if (nextLimit !== null) {
    lastKnownLimit.value = nextLimit;
    dailyLimitInput.value = nextLimit;
  }
  if (showToast) {
    props.wb.showToast(nextLimit === null ? '已关闭每日上限（仍保留单次防爆与并发锁）' : `已将每日防刷上限设为 ¥${nextLimit.toFixed(2)}`);
  }
}

function isDirty() {
  if (dailyUnlimited.value) return false;
  const summary = props.wb.connectionData.value?.usageSummary;
  if (!summary || summary.unlimited) return true;
  if (dailyLimitInput.value === null || dailyLimitInput.value === '') return false;
  const rounded = Math.round(Number(dailyLimitInput.value) * 100) / 100;
  return Number.isFinite(rounded) && rounded !== Number(summary.dailyLimitCny);
}

function saveGuard(nextUnlimited = dailyUnlimited.value) {
  clearTimer();
  guardEditing.value = false;
  props.wb.runAction(guardError, async () => {
    const nextLimit = parseValidDailyLimit(nextUnlimited);
    await persistGuardRequest(nextLimit, { showToast: true });
  });
}

function commitGuardInput() {
  if (!dailyUnlimited.value) saveGuard(false);
}

function onGuardInputFocus() {
  guardEditing.value = true;
  clearTimer();
}

function onGuardInputBlur() {
  guardEditing.value = false;
  clearTimer();
  blurGuardTimer = window.setTimeout(async () => {
    blurGuardTimer = null;
    if (props.wb.busy.value || !isDirty()) return;
    try {
      const nextLimit = parseValidDailyLimit(dailyUnlimited.value);
      await persistGuardRequest(nextLimit, { showToast: false });
    } catch (error) {
      props.wb.notify({
        type: 'error',
        title: '保存每日防刷上限失败',
        content: error?.message || '',
      });
    }
  }, 160);
}

function onToggleUnlimited(checked) {
  clearTimer();
  guardEditing.value = false;
  dailyUnlimited.value = checked;
  if (!checked) {
    const summary = props.wb.connectionData.value?.usageSummary;
    const restored = (typeof summary?.lastDailyLimitCny === 'number' && summary.lastDailyLimitCny >= 0.5)
      ? summary.lastDailyLimitCny
      : (lastKnownLimit.value >= 0.5 ? lastKnownLimit.value : 5);
    dailyLimitInput.value = restored;
  } else {
    dailyLimitInput.value = null;
  }
  saveGuard(checked);
}

function resetEditing() {
  clearTimer();
  guardError.value = '';
  guardEditing.value = false;
  syncFromSummary(props.wb.connectionData.value?.usageSummary);
}

async function flushIfDirty({ silentErrors = false } = {}) {
  clearTimer();
  guardEditing.value = false;
  if (!isDirty()) return;
  if (silentErrors) {
    try {
      const nextLimit = parseValidDailyLimit(dailyUnlimited.value);
      await persistGuardRequest(nextLimit, { showToast: false });
    } catch {
      // 弹窗关闭时忽略未提交的无效数字
    }
    return;
  }
  const nextLimit = parseValidDailyLimit(dailyUnlimited.value);
  await persistGuardRequest(nextLimit, { showToast: false });
}

defineExpose({
  syncFromSummary,
  resetEditing,
  flushIfDirty,
});
</script>
