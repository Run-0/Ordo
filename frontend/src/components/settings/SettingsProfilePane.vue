<template>
          <div id="settings-pane-profile">
            <form id="modal-profile-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="submitProfile">
              <div class="form-two-col">
                <n-form-item :label="wb.l('发布平台', 'Platforms')" :show-feedback="false">
                  <n-select
                    id="profile-platform-select"
                    :value="profileForm.platforms"
                    multiple
                    filterable
                    tag
                    :options="platformOptions"
                    :placeholder="wb.l('选择或输入发布平台（最多6个，仅限文字）', 'Select or type platforms (max 6, text only)')"
                    :disabled="wb.busy.value"
                    @update:value="onPlatformsChange"
                  />
                </n-form-item>
                <n-form-item :label="wb.l('目标受众', 'Target Audience')" :show-feedback="false">
                  <n-input v-model:value="profileForm.audience" :input-props="{ name: 'audience', required: true, maxlength: 300 }" :disabled="wb.busy.value" />
                </n-form-item>
                <n-form-item class="span-2" :label="wb.l('表达语气', 'Tone & Style')" :show-feedback="false">
                  <n-input v-model:value="profileForm.tone" :input-props="{ name: 'tone', required: true, maxlength: 300 }" :disabled="wb.busy.value" />
                </n-form-item>
                <n-form-item class="span-2" :label="wb.l('内容定位', 'Positioning')" :show-feedback="false">
                  <n-input v-model:value="profileForm.positioning" type="textarea" :rows="2" :input-props="{ name: 'positioning', required: true, maxlength: 600 }" :disabled="wb.busy.value" />
                </n-form-item>
                <n-form-item class="span-2" :label="wb.l('写作要求与禁忌（选填）', 'Writing Rules & Avoidances (Optional)')" :show-feedback="false">
                  <n-input
                    v-model:value="profileForm.writingRules"
                    type="textarea"
                    :rows="3"
                    :placeholder="wb.l('如：固定按【原题/思路/答案】排版，不用夸张网络词，控制在 300 字内', 'e.g. Fixed structure, length cap, words or styles to avoid')"
                    :input-props="{ id: 'profile-writing-rules', name: 'writingRules', maxlength: 600 }"
                    :disabled="wb.busy.value"
                  />
                </n-form-item>
              </div>
              <p v-if="profileError" id="modal-profile-error" class="form-error" role="alert">{{ profileError }}</p>
              <div>
                <n-button id="save-profile-btn" attr-type="submit" type="primary" :loading="wb.busy.value" :disabled="wb.busy.value">
                  {{ wb.l('保存人设底稿', 'Save Profile') }}
                </n-button>
              </div>
            </form>

            <div id="settings-playbook-section" class="ios-inset-panel" style="margin-top:18px;gap:10px;">
              <div class="ios-header-row">
                <strong style="font-size:14px;">{{ wb.l('账号运营经验卡', 'Account Playbook') }}</strong>
                <n-tag id="playbook-count-tag" size="small" round :bordered="false">
                  {{ wb.l(`已启用 ${enabledPlaybookCount}/10 · 共 ${playbookList.length}/20`, `${enabledPlaybookCount}/10 active · ${playbookList.length}/20 total`) }}
                </n-tag>
              </div>

              <form id="add-playbook-form" style="display:flex;flex-direction:column;gap:8px;" @submit.prevent="submitNewPlaybook">
                <div class="form-two-col">
                  <n-input
                    v-model:value="newPlaybook.rule"
                    size="small"
                    :placeholder="wb.l('输入经验规则（≤120字）', 'Enter playbook rule (≤120 chars)')"
                    :input-props="{ id: 'new-playbook-rule', maxlength: 120 }"
                    :disabled="wb.busy.value"
                  />
                  <n-input
                    v-model:value="newPlaybook.evidence"
                    size="small"
                    :placeholder="wb.l('依据或备注（选填）', 'Evidence or note (optional)')"
                    :input-props="{ id: 'new-playbook-evidence', maxlength: 160 }"
                    :disabled="wb.busy.value"
                  />
                </div>
                <div>
                  <n-button id="add-playbook-btn" attr-type="submit" size="small" secondary :disabled="wb.busy.value || !newPlaybook.rule.trim()">
                    {{ wb.l('+ 添加经验卡', '+ Add Rule') }}
                  </n-button>
                </div>
              </form>

              <p v-if="playbookError" id="playbook-error" class="form-error" role="alert" style="margin:0;">{{ playbookError }}</p>

              <div id="settings-playbook-list" class="ios-list" style="margin-top:4px;">
                <p v-if="!playbookList.length" class="muted-label" style="margin:4px 0;">
                  {{ wb.l('暂无经验卡，可在「AI 诊断」里点采纳，或直接在上方手动添加。', 'No playbook rules yet. Adopt suggestions from AI Diagnose or add one above.') }}
                </p>
                <div v-for="entry in playbookList" :key="entry.id" class="ios-row-col playbook-item-row" style="gap:8px;padding:10px 12px;">
                  <div class="ios-header-row" style="gap:8px;">
                    <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1;">
                      <n-switch
                        :value="entry.enabled"
                        size="small"
                        :disabled="wb.busy.value"
                        @update:value="val => togglePlaybookEnabled(entry, val)"
                      />
                      <span :style="{ fontWeight: 500, fontSize: '13.5px', color: entry.enabled ? 'var(--text-primary)' : 'var(--text-muted)' }">
                        {{ entry.rule }}
                      </span>
                    </div>
                    <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
                      <n-button size="tiny" quaternary :disabled="wb.busy.value" @click="startEditPlaybook(entry)">{{ wb.l('修改', 'Edit') }}</n-button>
                      <n-button size="tiny" quaternary type="error" :disabled="wb.busy.value" @click="removePlaybook(entry)">{{ wb.l('删除', 'Delete') }}</n-button>
                    </div>
                  </div>
                  <p v-if="entry.evidence" class="muted-label" style="margin:0;font-size:12px;">{{ wb.l('依据：', 'Note: ') }}{{ entry.evidence }}</p>
                  <form v-if="editingPlaybookId === entry.id" style="display:flex;flex-direction:column;gap:6px;margin-top:4px;" @submit.prevent="saveEditPlaybook(entry)">
                    <n-input v-model:value="editingPlaybookDraft.rule" size="small" :input-props="{ maxlength: 120 }" :disabled="wb.busy.value" />
                    <n-input v-model:value="editingPlaybookDraft.evidence" size="small" :placeholder="wb.l('依据说明（选填）', 'Evidence (optional)')" :input-props="{ maxlength: 160 }" :disabled="wb.busy.value" />
                    <div style="display:flex;gap:6px;">
                      <n-button attr-type="submit" size="tiny" type="primary" :disabled="wb.busy.value">{{ wb.l('保存修改', 'Save') }}</n-button>
                      <n-button size="tiny" quaternary :disabled="wb.busy.value" @click="editingPlaybookId = ''">{{ wb.l('取消', 'Cancel') }}</n-button>
                    </div>
                  </form>
                </div>
              </div>
            </div>
          </div>
</template>

<script setup>
import { reactive, ref, computed, watch } from 'vue';
import { NButton, NTag, NFormItem, NInput, NSelect, NSwitch } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
});

const PLATFORM_PRESETS = ['小红书图文', '抖音', 'B站', 'YouTube'];
const MAX_PLATFORM_COUNT = 6;
const MAX_PLATFORM_ITEM_LEN = 20;
const PLATFORM_ITEM_RE = /^[A-Za-z0-9\u4e00-\u9fff]+(?: [A-Za-z0-9\u4e00-\u9fff]+)*$/;

const playbookList = computed(() => Array.isArray(props.wb.state.value?.playbook) ? props.wb.state.value.playbook : []);
const enabledPlaybookCount = computed(() => playbookList.value.filter(p => p.enabled).length);
const newPlaybook = reactive({ rule: '', evidence: '' });
const playbookError = ref('');
const editingPlaybookId = ref('');
const editingPlaybookDraft = reactive({ rule: '', evidence: '' });

const profileForm = reactive({
  platforms: [],
  audience: '',
  tone: '',
  positioning: '',
  writingRules: '',
});
const profileBaseline = ref('');
const profileError = ref('');

function parsePlatforms(raw) {
  const parts = String(raw || '')
    .split(/[、,，]+/)
    .map(s => s.trim())
    .filter(Boolean);
  return [...new Set(parts)];
}

const platformOptions = computed(() => {
  const list = [...PLATFORM_PRESETS];
  for (const item of profileForm.platforms) {
    const clean = String(item || '').trim();
    if (clean && !list.includes(clean)) {
      list.push(clean);
    }
  }
  return list.map(label => ({ label, value: label }));
});

function syncProfileFromState() {
  const p = props.wb.state.value?.profile;
  if (!p) return;
  profileForm.platforms = parsePlatforms(p.platform);
  profileForm.audience = p.audience || '';
  profileForm.tone = p.tone || '';
  profileForm.positioning = p.positioning || '';
  profileForm.writingRules = p.writingRules || '';
  profileBaseline.value = JSON.stringify(profileForm);
  props.wb.profileDirty.value = false;
}

watch(() => props.wb.settingsOpen.value, open => {
  if (open) {
    syncProfileFromState();
    profileError.value = '';
    playbookError.value = '';
    editingPlaybookId.value = '';
  }
});

watch(() => props.wb.state.value?.profile, () => {
  if (!props.wb.profileDirty.value) syncProfileFromState();
});

watch(profileForm, () => {
  props.wb.profileDirty.value = Boolean(profileBaseline.value) && JSON.stringify(profileForm) !== profileBaseline.value;
}, { deep: true });

function normalizePlatformItem(raw) {
  return String(raw || '').trim().replace(/\s+/g, ' ');
}

function validateSinglePlatformItem(raw) {
  const item = normalizePlatformItem(raw);
  if (!item) return { ok: false, error: props.wb.l('发布平台名称不能为空。', 'Platform name cannot be empty.') };
  if (Array.from(item).length > MAX_PLATFORM_ITEM_LEN) {
    return {
      ok: false,
      error: props.wb.l(`单个发布平台名称最多 ${MAX_PLATFORM_ITEM_LEN} 个字。`, `Each platform name must be ${MAX_PLATFORM_ITEM_LEN} characters or fewer.`),
    };
  }
  if (!PLATFORM_ITEM_RE.test(item)) {
    return {
      ok: false,
      error: props.wb.l('发布平台仅支持中文、英文字母、数字和词间空格，不能输入标点、符号或表情。', 'Platforms only allow letters, numbers, CJK text, and single spaces (no symbols or emojis).'),
    };
  }
  return { ok: true, value: item };
}

function onPlatformsChange(nextValues) {
  const accepted = [];
  const seen = new Set();
  let errMsg = '';
  for (const raw of Array.isArray(nextValues) ? nextValues : []) {
    const checked = validateSinglePlatformItem(raw);
    if (!checked.ok) {
      errMsg = checked.error;
      continue;
    }
    if (seen.has(checked.value)) continue;
    if (accepted.length >= MAX_PLATFORM_COUNT) {
      errMsg = props.wb.l(`最多选择 ${MAX_PLATFORM_COUNT} 个发布平台。`, `You can select up to ${MAX_PLATFORM_COUNT} platforms.`);
      break;
    }
    seen.add(checked.value);
    accepted.push(checked.value);
  }
  profileForm.platforms = accepted;
  profileError.value = errMsg;
}

function submitProfile() {
  const cleanPlatforms = [];
  const seen = new Set();
  for (const raw of profileForm.platforms || []) {
    const checked = validateSinglePlatformItem(raw);
    if (!checked.ok) {
      profileError.value = checked.error;
      return;
    }
    if (!seen.has(checked.value)) {
      seen.add(checked.value);
      cleanPlatforms.push(checked.value);
    }
  }
  if (!cleanPlatforms.length) {
    profileError.value = props.wb.l('请至少选择或输入一个发布平台。', 'Please select or enter at least one platform.');
    return;
  }
  if (cleanPlatforms.length > MAX_PLATFORM_COUNT) {
    profileError.value = props.wb.l(`最多选择 ${MAX_PLATFORM_COUNT} 个发布平台。`, `You can select up to ${MAX_PLATFORM_COUNT} platforms.`);
    return;
  }
  const platform = cleanPlatforms.join('、');
  if (platform.length > 100) {
    profileError.value = props.wb.l('所选发布平台总字数请控制在 100 字以内。', 'Selected platforms must be 100 characters or fewer.');
    return;
  }
  props.wb.runAction(profileError, async () => {
    await props.wb.writeState('/api/profile', 'POST', {
      platform,
      audience: profileForm.audience.trim(),
      tone: profileForm.tone.trim(),
      positioning: profileForm.positioning.trim(),
      writingRules: profileForm.writingRules.trim(),
    });
    syncProfileFromState();
    props.wb.showToast(props.wb.l('人设底稿已保存', 'Profile saved'));
  });
}

function submitNewPlaybook() {
  const rule = newPlaybook.rule.trim();
  if (!rule) return;
  props.wb.runAction(playbookError, async () => {
    await props.wb.writeState('/api/playbook', 'POST', {
      rule,
      evidence: newPlaybook.evidence.trim(),
    });
    newPlaybook.rule = '';
    newPlaybook.evidence = '';
    props.wb.showToast('已添加账号运营经验卡');
  });
}

function togglePlaybookEnabled(entry, nextEnabled) {
  props.wb.runAction(playbookError, async () => {
    await props.wb.writeState(`/api/playbook/${encodeURIComponent(entry.id)}`, 'PATCH', {
      enabled: Boolean(nextEnabled),
    });
    props.wb.showToast(nextEnabled ? '已启用该经验卡' : '已停用该经验卡');
  });
}

function startEditPlaybook(entry) {
  editingPlaybookId.value = entry.id;
  editingPlaybookDraft.rule = entry.rule || '';
  editingPlaybookDraft.evidence = entry.evidence || '';
  playbookError.value = '';
}

function saveEditPlaybook(entry) {
  props.wb.runAction(playbookError, async () => {
    await props.wb.writeState(`/api/playbook/${encodeURIComponent(entry.id)}`, 'PATCH', {
      rule: editingPlaybookDraft.rule.trim(),
      evidence: editingPlaybookDraft.evidence.trim(),
    });
    editingPlaybookId.value = '';
    props.wb.showToast('经验卡已更新');
  });
}

function removePlaybook(entry) {
  props.wb.runAction(playbookError, async () => {
    await props.wb.writeState(`/api/playbook/${encodeURIComponent(entry.id)}`, 'DELETE', {});
    if (editingPlaybookId.value === entry.id) editingPlaybookId.value = '';
    props.wb.showToast('已删除经验卡');
  });
}
</script>
