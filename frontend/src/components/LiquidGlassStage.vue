<template>
  <!-- 仅在开启液态玻璃时挂载 @wxperia/liquid-glass-vue 凸透镜与色散滤镜（无花哨背景底图） -->
  <div class="liquid-glass-filter-defs" aria-hidden="true">
    <GlassFilter
      id="lg-pill-filter"
      mode="prominent"
      :displacement-scale="54"
      :aberration-intensity="3.2"
      :width="240"
      :height="44"
    />
    <GlassFilter
      id="lg-btn-filter"
      mode="standard"
      :displacement-scale="38"
      :aberration-intensity="2.4"
      :width="180"
      :height="40"
    />
  </div>
</template>

<script setup>
import { GlassFilter } from '@wxperia/liquid-glass-vue';
</script>

<style scoped>
.liquid-glass-filter-defs {
  position: fixed;
  top: 0;
  left: 0;
  width: 0;
  height: 0;
  overflow: hidden;
  pointer-events: none;
  opacity: 0;
}
</style>
