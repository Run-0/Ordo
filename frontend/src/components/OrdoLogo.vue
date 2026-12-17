<template>
  <svg
    class="ordo-logo-svg"
    :width="size"
    :height="size"
    viewBox="0 0 100 100"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
  >
    <g
      stroke="currentColor"
      :stroke-width="strokeWidth"
      stroke-linecap="butt"
      stroke-linejoin="miter"
    >
      <path d="M 50 10 L 50 3 C 21 3 3 22 3 48 C 3 74 23 90 50 90" />
      <path d="M 50 10 C 31 14 20.6 30 20.6 48 C 20.6 67 32 80 50 82" />
      <g transform="rotate(180 50 50)">
        <path d="M 50 10 L 50 3 C 21 3 3 22 3 48 C 3 74 23 90 50 90" />
        <path d="M 50 10 C 31 14 20.6 30 20.6 48 C 20.6 67 32 80 50 82" />
      </g>
    </g>
  </svg>
</template>

<script setup>
defineProps({
  size: { type: [Number, String], default: 24 },
  strokeWidth: { type: [Number, String], default: 5.2 },
});
</script>

<style scoped>
.ordo-logo-svg {
  display: inline-block;
  flex-shrink: 0;
  color: inherit;
}
</style>
