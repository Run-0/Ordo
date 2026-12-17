<template>
  <div id="settings-pane-account" class="account-pane">
    <div class="pref-card">
      <div class="pref-row">
        <div class="pref-text">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong id="account-display-name" style="font-size:15px;color:var(--text-primary);">
              {{ isMultiTenant ? (wb.auth.user?.displayName || wb.auth.user?.email || wb.l('创作者', 'Creator')) : (wb.state.value?.profile?.name || wb.l('独立创作者', 'Solo Creator')) }}
            </strong>
            <n-tag v-if="isMultiTenant" id="account-role-tag" size="small" :type="wb.auth.user?.role === 'admin' ? 'warning' : 'default'" :bordered="false">
              {{ wb.auth.user?.role === 'admin' ? wb.l('管理员', 'Admin') : wb.l('创作者', 'Creator') }}
            </n-tag>
          </div>
          <span id="account-display-role" class="muted-label">
            {{ isMultiTenant ? (wb.auth.user?.email || '') : wb.l('本地单机模式', 'Local mode') }}
          </span>
        </div>
      </div>

      <div v-if="isMultiTenant" class="pref-row">
        <div class="pref-text">
          <b>{{ wb.l('登录密码', 'Password') }}</b>
        </div>
        <n-button id="open-change-password-btn" size="small" secondary :disabled="wb.busy.value" @click="openPasswordModal">
          {{ wb.l('修改密码', 'Change Password') }}
        </n-button>
      </div>

      <div class="pref-row">
        <div class="pref-text">
          <b>{{ wb.l('数据备份', 'Backup') }}</b>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <n-button id="download-backup-btn" size="small" secondary :disabled="wb.busy.value" @click="triggerBackupDownload">
            {{ wb.l('导出备份 (.json)', 'Export (.json)') }}
          </n-button>
          <n-button id="restore-backup-btn" size="small" secondary :disabled="wb.busy.value" @click="openBackupFilePicker">
            {{ wb.l('恢复备份 (.json)', 'Restore (.json)') }}
          </n-button>
          <input
            id="restore-backup-input"
            ref="backupFileInputRef"
            type="file"
            accept=".json,application/json"
            style="display:none;"
            @change="onBackupFileSelected"
          />
        </div>
      </div>
    </div>

    <p v-if="backupError" id="restore-backup-error" class="form-error" role="alert" style="margin:0;">{{ backupError }}</p>

    <div v-if="isMultiTenant" class="account-footer-actions">
      <n-button id="logout-btn" type="error" size="medium" :disabled="wb.busy.value" @click="wb.logoutAccount(false)">
        {{ wb.l('退出登录', 'Sign Out') }}
      </n-button>
    </div>

    <n-modal
      :show="passwordModalOpen"
      :mask-closable="!wb.busy.value"
      :close-on-esc="!wb.busy.value"
      transform-origin="center"
      @update:show="val => { if (!val) closePasswordModal(); }"
    >
      <div id="change-password-modal" class="pw-modal-card" role="dialog" aria-modal="true" aria-labelledby="change-password-title">
        <div class="pw-modal-head">
          <h3 id="change-password-title">{{ wb.l('修改登录密码', 'Change Password') }}</h3>
          <button
            type="button"
            class="pw-modal-close"
            :disabled="wb.busy.value"
            :aria-label="wb.l('关闭', 'Close')"
            @click="closePasswordModal"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>

        <form id="change-password-form" class="pw-modal-form" @submit.prevent="submitPasswordChange">
          <n-form-item :label="wb.l('当前密码', 'Current Password')" :show-feedback="false">
            <n-input
              v-model:value="passwordForm.currentPassword"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('输入当前密码', 'Current password')"
              :input-props="{ id: 'current-password-input', autocomplete: 'current-password', maxlength: 128 }"
              :disabled="wb.busy.value"
            />
          </n-form-item>
          <n-form-item :label="wb.l('新密码', 'New Password')" :show-feedback="false">
            <n-input
              v-model:value="passwordForm.newPassword"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('至少 8 位', 'At least 8 characters')"
              :input-props="{ id: 'new-password-input', autocomplete: 'new-password', maxlength: 128 }"
              :disabled="wb.busy.value"
            />
          </n-form-item>
          <n-form-item :label="wb.l('确认新密码', 'Confirm New Password')" :show-feedback="false">
            <n-input
              v-model:value="passwordForm.confirmPassword"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('再次输入新密码', 'Re-enter new password')"
              :input-props="{ id: 'confirm-password-input', autocomplete: 'new-password', maxlength: 128 }"
              :disabled="wb.busy.value"
            />
          </n-form-item>

          <p v-if="passwordError" id="password-change-error" class="form-error" role="alert" style="margin:0;">{{ passwordError }}</p>

          <div class="pw-modal-actions">
            <n-button size="small" quaternary :disabled="wb.busy.value" @click="closePasswordModal">
              {{ wb.l('取消', 'Cancel') }}
            </n-button>
            <n-button id="submit-change-password-btn" attr-type="submit" size="small" type="primary" :loading="wb.busy.value" :disabled="wb.busy.value">
              {{ wb.l('保存新密码', 'Save Password') }}
            </n-button>
          </div>
        </form>
      </div>
    </n-modal>
  </div>
</template>

<script setup>
import { reactive, ref, computed, watch } from 'vue';
import { NButton, NTag, NFormItem, NInput, NModal } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
});

const isMultiTenant = computed(() => props.wb.auth?.mode === 'multi_tenant');

const passwordModalOpen = ref(false);
const passwordForm = reactive({
  currentPassword: '',
  newPassword: '',
  confirmPassword: '',
});
const passwordError = ref('');
const backupFileInputRef = ref(null);
const backupError = ref('');

function resetPasswordFields() {
  passwordForm.currentPassword = '';
  passwordForm.newPassword = '';
  passwordForm.confirmPassword = '';
  passwordError.value = '';
}

function openPasswordModal() {
  resetPasswordFields();
  passwordModalOpen.value = true;
}

function closePasswordModal() {
  if (props.wb.busy.value) return;
  passwordModalOpen.value = false;
  passwordError.value = '';
}

watch(() => props.wb.settingsOpen.value, open => {
  if (open) {
    resetPasswordFields();
    passwordModalOpen.value = false;
    backupError.value = '';
  } else {
    passwordModalOpen.value = false;
  }
});

watch(() => props.wb.settingsTab.value, tab => {
  if (tab !== 'account') {
    passwordModalOpen.value = false;
  }
});

function triggerBackupDownload() {
  backupError.value = '';
  props.wb.runAction(backupError, async () => {
    await props.wb.downloadWorkspaceBackup();
  });
}

function openBackupFilePicker() {
  backupError.value = '';
  if (backupFileInputRef.value) {
    backupFileInputRef.value.value = '';
    backupFileInputRef.value.click();
  }
}

async function onBackupFileSelected(event) {
  const file = event?.target?.files?.[0];
  if (!file) return;
  backupError.value = '';
  if (file.size > 12 * 1024 * 1024) {
    backupError.value = props.wb.l('备份文件不能超过 12 MB。', 'Backup file cannot exceed 12 MB.');
    return;
  }
  let parsed;
  try {
    const raw = await file.text();
    parsed = JSON.parse(raw);
  } catch {
    backupError.value = props.wb.l('所选文件不是有效的 JSON 备份文件。', 'Invalid JSON backup file.');
    return;
  }
  const sourceCount = Array.isArray(parsed?.sources) ? parsed.sources.length : 0;
  const itemCount = Array.isArray(parsed?.items) ? parsed.items.length : 0;
  if (!parsed || parsed.schemaVersion !== 1 || !parsed.profile || !Array.isArray(parsed.sources) || !Array.isArray(parsed.items)) {
    backupError.value = props.wb.l('备份文件缺少必要字段，请确认是由本工作台导出的 .json 文件。', 'Missing required fields in backup JSON.');
    return;
  }
  const ok = await props.wb.confirmAction({
    title: props.wb.l('确认从备份恢复工作区？', 'Restore workspace from backup?'),
    content: props.wb.l(
      `即将导入「${file.name}」（含 ${sourceCount} 份资料、${itemCount} 条内容）并替换当前工作区内容。恢复前会自动备份当前数据库，确定继续吗？`,
      `Import "${file.name}" (${sourceCount} sources, ${itemCount} items) and replace current workspace? A backup will be saved automatically first.`,
    ),
    positiveText: props.wb.l('确认恢复', 'Restore'),
    type: 'warning',
  });
  if (!ok) return;
  await props.wb.runAction(backupError, async () => {
    await props.wb.restoreWorkspaceBackup(parsed);
  });
}

function submitPasswordChange() {
  passwordError.value = '';
  if (!passwordForm.currentPassword) {
    passwordError.value = props.wb.l('请输入当前密码。', 'Enter your current password.');
    return;
  }
  if (passwordForm.newPassword.length < 8) {
    passwordError.value = props.wb.l('新密码至少需要 8 个字符。', 'New password must be at least 8 characters.');
    return;
  }
  if (passwordForm.newPassword !== passwordForm.confirmPassword) {
    passwordError.value = props.wb.l('两次输入的新密码不一致。', 'New passwords do not match.');
    return;
  }
  props.wb.runAction(passwordError, async () => {
    await props.wb.changePasswordAccount({
      currentPassword: passwordForm.currentPassword,
      newPassword: passwordForm.newPassword,
    });
    resetPasswordFields();
    passwordModalOpen.value = false;
  });
}
</script>

<style scoped>
.account-pane {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.account-footer-actions {
  display: flex;
  justify-content: flex-end;
  padding-top: 8px;
}

.pw-modal-card {
  width: min(400px, calc(100vw - 32px));
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 18px;
  box-shadow: var(--shadow-float);
  padding: 20px 22px 22px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.pw-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.pw-modal-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
  color: var(--text-primary);
}

.pw-modal-close {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.pw-modal-close:hover:not(:disabled) {
  background: var(--bg-hover-subtle);
  color: var(--text-primary);
}

.pw-modal-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.pw-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 4px;
}
</style>
