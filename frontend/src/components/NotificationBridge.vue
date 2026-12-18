<template></template>

<script setup>
import { onBeforeUnmount } from 'vue';
import { useNotification } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
});

const notification = useNotification();
props.wb.registerNotifier(notification);

onBeforeUnmount(() => {
  props.wb.registerNotifier(null);
});
</script>
