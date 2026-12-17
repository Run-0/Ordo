<template>
  <div id="auth-page" class="auth-shell">
    <div class="auth-quick-bar">
      <button id="auth-toggle-theme" type="button" class="auth-quick-pill" @click="toggleTheme">
        {{ wb.resolvedDark.value ? wb.l('浅色', 'Light') : wb.l('深色', 'Dark') }}
      </button>
      <button id="auth-toggle-locale" type="button" class="auth-quick-pill" @click="toggleLocale">
        {{ wb.isEn.value ? '中文' : 'EN' }}
      </button>
    </div>

    <div class="auth-stage">
      <div class="auth-card" :class="{ 'is-liquid': wb.prefs.liquidGlass }" role="region" aria-labelledby="auth-page-title">
        <header class="auth-brand">
          <div class="auth-logo" aria-hidden="true">
            <OrdoLogo :size="40" :stroke-width="4.8" />
          </div>
          <span class="auth-brand-name">Ordo</span>
          <h1 id="auth-page-title" class="auth-title">{{ viewTitle }}</h1>
        </header>

        <!-- 登录视图 -->
        <form v-if="view === 'login'" id="auth-login-form" class="auth-form" @submit.prevent="submitLogin">
          <div class="auth-field">
            <label for="login-email-input" class="auth-label">{{ wb.l('邮箱', 'Email') }}</label>
            <n-input
              v-model:value="loginForm.email"
              size="large"
              type="text"
              placeholder="name@example.com"
              :input-props="{ id: 'login-email-input', type: 'email', required: true, autocomplete: 'email', maxlength: 254 }"
              :disabled="submitting"
            />
          </div>

          <div v-if="loginMode === 'password'" class="auth-field">
            <div class="auth-label-row">
              <label for="login-password-input" class="auth-label">{{ wb.l('密码', 'Password') }}</label>
              <button id="goto-reset-btn" type="button" class="auth-text-link" @click="switchView('reset')">
                {{ wb.l('忘记密码？', 'Forgot password?') }}
              </button>
            </div>
            <n-input
              v-model:value="loginForm.password"
              size="large"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('输入密码', 'Enter password')"
              :input-props="{ id: 'login-password-input', required: true, autocomplete: 'current-password', maxlength: 128 }"
              :disabled="submitting"
            />
          </div>

          <div v-else class="auth-field">
            <label for="login-code-input" class="auth-label">{{ wb.l('验证码', 'Verification code') }}</label>
            <div class="auth-code-row">
              <n-input
                v-model:value="loginForm.code"
                size="large"
                :placeholder="wb.l('6 位数字', '6-digit code')"
                :input-props="{ id: 'login-code-input', required: true, maxlength: 6, inputmode: 'numeric', autocomplete: 'one-time-code' }"
                :disabled="submitting"
              />
              <n-button
                id="login-send-code-btn"
                size="large"
                secondary
                class="auth-code-btn"
                :disabled="submitting || cooldown > 0"
                @click="beginSendCode(loginForm.email, 'login')"
              >
                {{ cooldown > 0 ? `${cooldown}s` : wb.l('获取验证码', 'Send code') }}
              </n-button>
            </div>
          </div>

          <p v-if="errorMessage" id="auth-error-message" class="auth-feedback is-error" role="alert">{{ errorMessage }}</p>
          <p v-if="infoMessage" id="auth-info-message" class="auth-feedback is-ok" role="status">{{ infoMessage }}</p>

          <n-button id="auth-login-submit" class="auth-submit-btn" attr-type="submit" type="primary" size="large" block :loading="submitting" :disabled="submitting">
            {{ wb.l('登录', 'Sign in') }}
          </n-button>

          <div class="auth-divider"><span>{{ wb.l('或', 'or') }}</span></div>

          <button
            v-if="loginMode === 'password'"
            id="login-mode-code"
            type="button"
            class="auth-alt-btn"
            :disabled="submitting"
            @click="switchLoginMode('code')"
          >
            {{ wb.l('使用邮箱验证码登录', 'Sign in with email code') }}
          </button>
          <button
            v-else
            id="login-mode-password"
            type="button"
            class="auth-alt-btn"
            :disabled="submitting"
            @click="switchLoginMode('password')"
          >
            {{ wb.l('使用密码登录', 'Sign in with password') }}
          </button>
        </form>

        <!-- 注册视图（极简 3 项：邮箱 + 验证码 + 密码） -->
        <form v-else-if="view === 'register'" id="auth-register-form" class="auth-form" @submit.prevent="submitRegister">
          <div class="auth-field">
            <label for="reg-email-input" class="auth-label">{{ wb.l('邮箱', 'Email') }}</label>
            <n-input
              v-model:value="regForm.email"
              size="large"
              type="text"
              placeholder="name@example.com"
              :input-props="{ id: 'reg-email-input', type: 'email', required: true, autocomplete: 'email', maxlength: 254 }"
              :disabled="submitting"
            />
          </div>

          <div class="auth-field">
            <label for="reg-code-input" class="auth-label">{{ wb.l('验证码', 'Verification code') }}</label>
            <div class="auth-code-row">
              <n-input
                v-model:value="regForm.code"
                size="large"
                :placeholder="wb.l('6 位数字', '6-digit code')"
                :input-props="{ id: 'reg-code-input', required: true, maxlength: 6, inputmode: 'numeric', autocomplete: 'one-time-code' }"
                :disabled="submitting"
              />
              <n-button
                id="reg-send-code-btn"
                size="large"
                secondary
                class="auth-code-btn"
                :disabled="submitting || cooldown > 0"
                @click="beginSendCode(regForm.email, 'register')"
              >
                {{ cooldown > 0 ? `${cooldown}s` : wb.l('获取验证码', 'Send code') }}
              </n-button>
            </div>
          </div>

          <div class="auth-field">
            <label for="reg-password-input" class="auth-label">{{ wb.l('密码', 'Password') }}</label>
            <n-input
              v-model:value="regForm.password"
              size="large"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('至少 8 位', 'At least 8 characters')"
              :input-props="{ id: 'reg-password-input', required: true, autocomplete: 'new-password', maxlength: 128 }"
              :disabled="submitting"
            />
          </div>

          <p v-if="errorMessage" id="auth-error-message" class="auth-feedback is-error" role="alert">{{ errorMessage }}</p>
          <p v-if="infoMessage" id="auth-info-message" class="auth-feedback is-ok" role="status">{{ infoMessage }}</p>

          <n-button id="auth-register-submit" class="auth-submit-btn" attr-type="submit" type="primary" size="large" block :loading="submitting" :disabled="submitting">
            {{ wb.l('创建账号', 'Create account') }}
          </n-button>
        </form>

        <!-- 重置密码视图（极简 3 项：邮箱 + 验证码 + 新密码） -->
        <form v-else id="auth-reset-form" class="auth-form" @submit.prevent="submitReset">
          <div class="auth-field">
            <label for="reset-email-input" class="auth-label">{{ wb.l('邮箱', 'Email') }}</label>
            <n-input
              v-model:value="resetForm.email"
              size="large"
              type="text"
              placeholder="name@example.com"
              :input-props="{ id: 'reset-email-input', type: 'email', required: true, autocomplete: 'email', maxlength: 254 }"
              :disabled="submitting"
            />
          </div>

          <div class="auth-field">
            <label for="reset-code-input" class="auth-label">{{ wb.l('验证码', 'Verification code') }}</label>
            <div class="auth-code-row">
              <n-input
                v-model:value="resetForm.code"
                size="large"
                :placeholder="wb.l('6 位数字', '6-digit code')"
                :input-props="{ id: 'reset-code-input', required: true, maxlength: 6, inputmode: 'numeric', autocomplete: 'one-time-code' }"
                :disabled="submitting"
              />
              <n-button
                id="reset-send-code-btn"
                size="large"
                secondary
                class="auth-code-btn"
                :disabled="submitting || cooldown > 0"
                @click="beginSendCode(resetForm.email, 'reset_password')"
              >
                {{ cooldown > 0 ? `${cooldown}s` : wb.l('获取验证码', 'Send code') }}
              </n-button>
            </div>
          </div>

          <div class="auth-field">
            <label for="reset-password-input" class="auth-label">{{ wb.l('新密码', 'New password') }}</label>
            <n-input
              v-model:value="resetForm.newPassword"
              size="large"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('至少 8 位', 'At least 8 characters')"
              :input-props="{ id: 'reset-password-input', required: true, autocomplete: 'new-password', maxlength: 128 }"
              :disabled="submitting"
            />
          </div>

          <div class="auth-field">
            <label for="reset-confirm-input" class="auth-label">{{ wb.l('确认新密码', 'Confirm new password') }}</label>
            <n-input
              v-model:value="resetForm.confirmPassword"
              size="large"
              type="password"
              show-password-on="click"
              :placeholder="wb.l('再次输入新密码', 'Re-enter new password')"
              :input-props="{ id: 'reset-confirm-input', required: true, autocomplete: 'new-password', maxlength: 128 }"
              :disabled="submitting"
            />
          </div>

          <p v-if="errorMessage" id="auth-error-message" class="auth-feedback is-error" role="alert">{{ errorMessage }}</p>
          <p v-if="infoMessage" id="auth-info-message" class="auth-feedback is-ok" role="status">{{ infoMessage }}</p>

          <n-button id="auth-reset-submit" class="auth-submit-btn" attr-type="submit" type="primary" size="large" block :loading="submitting" :disabled="submitting">
            {{ wb.l('重置密码', 'Reset password') }}
          </n-button>
        </form>
      </div>

      <footer class="auth-footer">
        <template v-if="view === 'login'">
          <span>{{ wb.l('还没有账号？', "Don't have an account?") }}</span>
          <button id="goto-register-btn" type="button" class="auth-footer-link" @click="switchView('register')">
            {{ wb.l('注册', 'Sign up') }}
          </button>
        </template>
        <template v-else-if="view === 'register'">
          <span>{{ wb.l('已有账号？', 'Already have an account?') }}</span>
          <button id="goto-login-btn" type="button" class="auth-footer-link" @click="switchView('login')">
            {{ wb.l('登录', 'Sign in') }}
          </button>
        </template>
        <template v-else>
          <button id="back-to-login-btn" type="button" class="auth-footer-link" @click="switchView('login')">
            {{ wb.l('返回登录', 'Back to sign in') }}
          </button>
        </template>
      </footer>
    </div>

    <SliderCaptchaModal
      :show="captchaModalOpen"
      :wb="wb"
      @close="captchaModalOpen = false"
      @verified="onCaptchaVerified"
    />
  </div>
</template>

<script setup>
import { reactive, ref, computed, onBeforeUnmount } from 'vue';
import { NInput, NButton } from 'naive-ui';
import SliderCaptchaModal from './SliderCaptchaModal.vue';
import OrdoLogo from './OrdoLogo.vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const view = ref('login'); // login | register | reset
const loginMode = ref('password'); // password | code
const submitting = ref(false);
const errorMessage = ref('');
const infoMessage = ref('');
const cooldown = ref(0);
let cooldownTimer = null;

const captchaModalOpen = ref(false);
let pendingCodeRequest = null;

const loginForm = reactive({ email: '', password: '', code: '' });
const regForm = reactive({ email: '', code: '', password: '' });
const resetForm = reactive({ email: '', code: '', newPassword: '', confirmPassword: '' });

const viewTitle = computed(() => {
  if (view.value === 'register') return props.wb.l('创建账号', 'Create account');
  if (view.value === 'reset') return props.wb.l('重置密码', 'Reset password');
  return props.wb.l('登录', 'Sign in');
});

onBeforeUnmount(() => {
  window.clearInterval(cooldownTimer);
});

function toggleTheme() {
  props.wb.prefs.themeMode = props.wb.resolvedDark.value ? 'light' : 'dark';
}

function toggleLocale() {
  props.wb.prefs.locale = props.wb.isEn.value ? 'zh-CN' : 'en-US';
}

function startCooldown(seconds = 60) {
  window.clearInterval(cooldownTimer);
  cooldown.value = seconds;
  cooldownTimer = window.setInterval(() => {
    if (cooldown.value <= 1) {
      cooldown.value = 0;
      window.clearInterval(cooldownTimer);
    } else {
      cooldown.value -= 1;
    }
  }, 1000);
}

function switchView(next) {
  if (next === 'reset' && loginForm.email && !resetForm.email) {
    resetForm.email = loginForm.email;
  } else if (next === 'register' && loginForm.email && !regForm.email) {
    regForm.email = loginForm.email;
  }
  view.value = next;
  errorMessage.value = '';
  infoMessage.value = '';
}

function switchLoginMode(mode) {
  loginMode.value = mode;
  errorMessage.value = '';
  infoMessage.value = '';
}

async function runAuth(task) {
  if (submitting.value) return;
  submitting.value = true;
  errorMessage.value = '';
  infoMessage.value = '';
  try {
    await task();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : props.wb.l('操作失败，请稍后重试', 'Request failed');
  } finally {
    submitting.value = false;
  }
}

function beginSendCode(email, purpose) {
  if (submitting.value || cooldown.value > 0) return;
  const cleanEmail = String(email || '').trim();
  if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
    errorMessage.value = props.wb.l('请输入有效的邮箱地址', 'Enter a valid email address');
    return;
  }
  errorMessage.value = '';
  infoMessage.value = '';
  pendingCodeRequest = { email: cleanEmail, purpose };
  captchaModalOpen.value = true;
}

function onCaptchaVerified(captchaToken) {
  captchaModalOpen.value = false;
  const reqInfo = pendingCodeRequest;
  pendingCodeRequest = null;
  if (!reqInfo) return;
  runAuth(async () => {
    const res = await props.wb.sendAuthCode({
      email: reqInfo.email,
      purpose: reqInfo.purpose,
      captchaToken,
    });
    infoMessage.value = res?.message || props.wb.l('验证码已发送', 'Verification code sent');
    startCooldown(60);
  });
}

function submitLogin() {
  runAuth(async () => {
    if (loginMode.value === 'code') {
      await props.wb.loginWithCode({
        email: loginForm.email.trim(),
        code: loginForm.code.trim(),
      });
      return;
    }
    await props.wb.loginAccount({
      email: loginForm.email.trim(),
      password: loginForm.password,
    });
  });
}

function submitRegister() {
  runAuth(async () => {
    if (regForm.password.length < 8) {
      throw new Error(props.wb.l('密码至少 8 位', 'Password must be at least 8 characters'));
    }
    await props.wb.registerAccount({
      email: regForm.email.trim(),
      code: regForm.code.trim(),
      password: regForm.password,
      displayName: '',
    });
  });
}

function submitReset() {
  runAuth(async () => {
    if (resetForm.newPassword.length < 8) {
      throw new Error(props.wb.l('新密码至少 8 位', 'New password must be at least 8 characters'));
    }
    if (resetForm.newPassword !== resetForm.confirmPassword) {
      throw new Error(props.wb.l('两次输入的新密码不一致', 'New passwords do not match'));
    }
    const res = await props.wb.resetPasswordAccount({
      email: resetForm.email.trim(),
      code: resetForm.code.trim(),
      newPassword: resetForm.newPassword,
    });
    loginForm.email = resetForm.email.trim();
    loginForm.password = '';
    loginForm.code = '';
    resetForm.code = '';
    resetForm.newPassword = '';
    resetForm.confirmPassword = '';
    view.value = 'login';
    loginMode.value = 'password';
    infoMessage.value = res?.message || props.wb.l('密码已重置，请登录', 'Password reset. Sign in now.');
  });
}
</script>

<style scoped>
.auth-shell {
  position: relative;
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 64px 16px 36px;
  background: transparent;
}

.auth-quick-bar {
  position: fixed;
  top: 20px;
  right: 22px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  z-index: 20;
}

.auth-quick-pill {
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-elevated);
  backdrop-filter: blur(14px) saturate(150%);
  -webkit-backdrop-filter: blur(14px) saturate(150%);
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease;
}

.auth-quick-pill:hover {
  border-color: var(--accent-border);
  color: var(--text-primary);
}

.auth-stage {
  width: min(396px, 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 20px;
}

.auth-card {
  width: 100%;
  background: var(--bg-elevated);
  backdrop-filter: blur(24px) saturate(165%);
  -webkit-backdrop-filter: blur(24px) saturate(165%);
  border: 1px solid var(--border-subtle);
  border-radius: 22px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.08), 0 1px 3px rgba(15, 23, 42, 0.04);
  padding: 36px 32px 30px;
}

.auth-card.is-liquid {
  border-color: var(--lg-pill-border);
  box-shadow: var(--shadow-float), inset 0 1px 0 rgba(255, 255, 255, 0.58);
}

.auth-brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  margin-bottom: 26px;
}

.auth-logo {
  width: 48px;
  height: 48px;
  color: var(--text-primary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.auth-brand-name {
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--text-secondary);
  line-height: 1;
  margin-bottom: 4px;
}

.auth-title {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.025em;
  color: var(--text-primary);
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.auth-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.auth-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.auth-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
}

.auth-text-link {
  border: none;
  background: transparent;
  padding: 0;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--accent);
  cursor: pointer;
}

.auth-text-link:hover {
  opacity: 0.8;
}

.auth-code-row {
  display: flex;
  gap: 8px;
  align-items: stretch;
}

.auth-code-btn {
  flex-shrink: 0;
  min-width: 102px;
}

.auth-submit-btn {
  margin-top: 4px;
  height: 44px;
  font-weight: 600;
  border-radius: 11px;
}

.auth-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--text-faint);
  font-size: 12px;
  margin: 2px 0;
}

.auth-divider::before,
.auth-divider::after {
  content: "";
  flex: 1;
  height: 1px;
  background: var(--divider);
}

.auth-alt-btn {
  width: 100%;
  height: 42px;
  border-radius: 11px;
  border: 1px solid var(--border-default);
  background: transparent;
  color: var(--text-primary);
  font-size: 13.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}

.auth-alt-btn:hover:not(:disabled) {
  background: var(--bg-hover-subtle);
  border-color: var(--border-strong);
}

.auth-alt-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.auth-feedback {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.5;
  border-radius: 10px;
  padding: 9px 12px;
}

.auth-feedback.is-error {
  color: var(--err-text);
  background: var(--err-bg);
}

.auth-feedback.is-ok {
  color: var(--ok-text);
  background: var(--ok-bg);
}

.auth-footer {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  color: var(--text-muted);
}

.auth-footer-link {
  border: none;
  background: transparent;
  padding: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--accent);
  cursor: pointer;
}

.auth-footer-link:hover {
  opacity: 0.82;
}
</style>
