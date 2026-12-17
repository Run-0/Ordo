<template>
  <span class="evidence-badge-group">
    <n-tag
      :size="size"
      round
      :type="tagType"
      :bordered="false"
    >
      {{ gradeLabel }}
    </n-tag>
    <n-tag
      v-if="showSourceType && sourceTypeLabel"
      :size="size"
      round
      :bordered="false"
      class="evidence-source-type-tag"
    >
      {{ sourceTypeLabel }}
    </n-tag>
  </span>
</template>

<script setup>
import { computed } from 'vue';
import { NTag } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
  grade: { type: String, default: 'none' },
  groundedness: { type: String, default: '' },
  sourceType: { type: String, default: '' },
  sourceCount: { type: Number, default: 0 },
  showSourceType: { type: Boolean, default: false },
  size: { type: String, default: 'tiny' },
});

const effectiveGrade = computed(() => {
  if (props.groundedness === 'weak') return 'weak';
  if (props.groundedness === 'ungrounded') return 'none';
  if (['strong', 'weak', 'none'].includes(props.grade)) return props.grade;
  return 'none';
});

const tagType = computed(() => {
  if (effectiveGrade.value === 'strong') return 'success';
  if (effectiveGrade.value === 'weak') return 'warning';
  return 'default';
});

const gradeLabel = computed(() => {
  const count = Number(props.sourceCount) || 0;
  if (effectiveGrade.value === 'strong') {
    return count > 0
      ? props.wb.l(`强依据 · ${count} 份资料`, `Strong · ${count} source(s)`)
      : props.wb.l('强依据', 'Strong');
  }
  if (effectiveGrade.value === 'weak') {
    return count > 0
      ? props.wb.l(`弱依据 · ${count} 份资料`, `Weak · ${count} source(s)`)
      : props.wb.l('弱依据', 'Weak');
  }
  return props.wb.l('无依据', 'No evidence');
});

const sourceTypeLabel = computed(() => {
  if (props.sourceType === 'knowledge') return props.wb.l('知识库', 'Knowledge');
  if (props.sourceType === 'published') return props.wb.l('已发数据', 'Published');
  return '';
});
</script>

<style scoped>
.evidence-badge-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.evidence-source-type-tag {
  background: var(--bg-inset, rgba(0, 0, 0, 0.05));
  color: var(--text-secondary);
}
</style>
