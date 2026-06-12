<template>
  <pre class="profiler-json-viewer">{{ formatted }}</pre>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = defineProps<{
  value: unknown;
}>();

const formatted = computed(() => JSON.stringify(props.value ?? null, null, 2));
</script>

<style scoped>
.profiler-json-viewer {
  max-height: 420px;
  overflow: auto;
  padding: 12px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  color: var(--cy-muted);
  background: var(--cy-code);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre;
}
</style>
