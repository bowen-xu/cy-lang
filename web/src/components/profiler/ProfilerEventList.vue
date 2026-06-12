<template>
  <section class="profiler-panel">
    <div class="profiler-panel__head">
      <div>
        <h3>Compiler events</h3>
        <p>记录 cache 命中、执行路径选择和关键运行事件。</p>
      </div>
      <ElSegmented v-model="filter" :options="filters" size="small" />
    </div>
    <ElEmpty v-if="filteredEvents.length === 0" description="暂无 event" />
    <div v-else class="event-list">
      <button
        v-for="(event, index) in filteredEvents"
        :key="`${event.name}-${index}`"
        type="button"
        class="event-row"
        @click="selectedIndex = selectedIndex === index ? -1 : index"
      >
        <span :class="['event-row__dot', eventClass(event.name)]" />
        <span class="event-row__name">{{ event.name }}</span>
        <span class="event-row__time">{{ Math.round(event.at_ms) }}ms</span>
        <pre v-if="selectedIndex === index" class="event-row__meta">{{ formatMeta(event.meta) }}</pre>
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';

import type { ProfilerEvent } from '@/types/profiler';

const props = defineProps<{
  events: ProfilerEvent[];
}>();

const filter = ref('all');
const selectedIndex = ref(-1);
const filters = [
  { label: 'all', value: 'all' },
  { label: 'cache', value: 'cache' },
  { label: 'exec', value: 'exec' }
];

const filteredEvents = computed(() => {
  if (filter.value === 'cache') {
    return props.events.filter((event) => event.name.includes('cache'));
  }
  if (filter.value === 'exec') {
    return props.events.filter((event) => event.name.includes('execution') || event.name.includes('run'));
  }
  return props.events;
});

function eventClass(name: string): string {
  if (name.includes('hit')) {
    return 'is-hit';
  }
  if (name.includes('miss')) {
    return 'is-miss';
  }
  return 'is-neutral';
}

function formatMeta(meta: Record<string, unknown>): string {
  return JSON.stringify(meta ?? {}, null, 2);
}
</script>

<style scoped>
.profiler-panel {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(17, 25, 35, 0.72);
}

.profiler-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 11px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.profiler-panel__head h3 {
  margin: 0;
  font-size: 13px;
}

.profiler-panel__head p {
  margin: 4px 0 0;
  color: var(--cy-subtle);
  font-size: 11px;
  line-height: 1.35;
}

.event-list {
  display: grid;
  max-height: 280px;
  overflow: auto;
}

.event-row {
  display: grid;
  grid-template-columns: 10px minmax(0, 1fr) 58px;
  align-items: center;
  gap: 8px;
  min-height: 32px;
  padding: 0 12px;
  border: 0;
  border-bottom: 1px solid var(--cy-line-soft);
  color: var(--cy-muted);
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.event-row:hover {
  color: var(--cy-text);
  background: rgba(255, 255, 255, 0.04);
}

.event-row__dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
}

.event-row__dot.is-hit {
  background: var(--cy-accent);
}

.event-row__dot.is-miss {
  background: var(--cy-warn);
}

.event-row__dot.is-neutral {
  background: var(--cy-subtle);
}

.event-row__name {
  overflow: hidden;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-row__time {
  color: var(--cy-subtle);
  font-size: 12px;
  text-align: right;
}

.event-row__meta {
  grid-column: 1 / -1;
  max-height: 180px;
  overflow: auto;
  padding: 8px;
  border-radius: 6px;
  background: var(--cy-code);
  color: var(--cy-muted);
  font-size: 11px;
  white-space: pre;
}
</style>
