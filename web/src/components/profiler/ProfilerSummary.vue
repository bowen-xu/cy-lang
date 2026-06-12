<template>
  <section class="profiler-summary">
    <div
      v-for="item in metrics"
      :key="item.label"
      class="profiler-summary__metric"
    >
      <span>{{ item.label }}</span>
      <strong>{{ item.value }}</strong>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';

import type { ProfilerProfile } from '@/types/profiler';

const props = defineProps<{
  profile: ProfilerProfile | null;
  stale?: boolean;
}>();

const metrics = computed(() => {
  if (!props.profile) {
    return [
      { label: 'Status', value: 'idle' },
      { label: 'Duration', value: '-' },
      { label: 'Stages', value: '-' },
      { label: 'Snapshots', value: '-' }
    ];
  }

  return [
    { label: 'Command', value: `${props.profile.command} O${props.profile.opt_level}` },
    { label: 'Status', value: props.stale ? `${props.profile.status} · stale` : props.profile.status },
    { label: 'Duration', value: `${Math.round(props.profile.duration_ms)}ms` },
    { label: 'Stages', value: String(props.profile.stages.length) },
    { label: 'Snapshots', value: String(props.profile.snapshots.length) },
    { label: 'Artifacts', value: String(props.profile.artifacts.length) }
  ];
});
</script>

<style scoped>
.profiler-summary {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 8px;
}

.profiler-summary__metric {
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(21, 32, 43, 0.72);
}

.profiler-summary__metric span,
.profiler-summary__metric strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.profiler-summary__metric span {
  color: var(--cy-subtle);
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
}

.profiler-summary__metric strong {
  margin-top: 5px;
  color: var(--cy-text);
  font-size: 14px;
}

@media (max-width: 1080px) {
  .profiler-summary {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 620px) {
  .profiler-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
