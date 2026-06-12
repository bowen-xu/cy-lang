<template>
  <section class="profiler-panel">
    <div class="profiler-panel__head">
      <h3>Stage timeline</h3>
      <span>{{ stages.length }} stages</span>
    </div>
    <div v-if="selectedStage" class="stage-summary">
      <div class="stage-summary__main">
        <strong>{{ selectedStage.name }}</strong>
        <span>{{ formatMs(selectedStage.duration_ms) }}</span>
      </div>
      <div class="stage-summary__meta">
        <span>{{ selectedStage.status ?? 'unknown' }}</span>
        <span>parent {{ selectedStage.parent_id ?? 'root' }}</span>
        <span v-for="row in selectedMetaRows" :key="row.key">
          {{ row.key }}: {{ row.value }}
        </span>
      </div>
    </div>
    <ElEmpty v-if="stages.length === 0" description="暂无 stage" />
    <div v-else class="stage-list">
      <button
        v-for="stage in rows"
        :key="stage.id"
        :class="['stage-row', stage.id === selectedStageId && 'is-active']"
        type="button"
        @click="$emit('select', stage.id)"
      >
        <span class="stage-row__name" :style="{ paddingLeft: `${stage.depth * 16}px` }">
          <button
            v-if="stage.childCount > 0"
            class="stage-row__toggle"
            type="button"
            :aria-label="stage.expanded ? `收起 ${stage.name}` : `展开 ${stage.name}`"
            @click.stop="toggleStage(stage.id)"
          >
            <span :class="['stage-row__caret', stage.expanded && 'is-expanded']" />
          </button>
          <span v-else class="stage-row__toggle-spacer" aria-hidden="true" />
          <span class="stage-row__label">{{ stage.name }}</span>
          <span v-if="stage.childCount > 0" class="stage-row__child-count">{{ stage.childCount }}</span>
        </span>
        <span class="stage-row__bar">
          <span :style="{ width: `${stage.percent}%` }" />
        </span>
        <span class="stage-row__time">{{ formatMs(stage.duration_ms) }}</span>
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import type { ProfilerStage } from '@/types/profiler';

const props = defineProps<{
  stages: ProfilerStage[];
  selectedStageId: number | null;
}>();

defineEmits<{
  select: [id: number];
}>();

const expandedStageIds = ref<Set<number>>(new Set());

const childrenByParent = computed(() => {
  const result = new Map<number | null, ProfilerStage[]>();
  for (const stage of props.stages) {
    const parentId = props.stages.some((item) => item.id === stage.parent_id) ? stage.parent_id : null;
    const children = result.get(parentId) ?? [];
    children.push(stage);
    result.set(parentId, children);
  }
  return result;
});

const rows = computed(() => {
  const byId = new Map(props.stages.map((stage) => [stage.id, stage]));
  const max = Math.max(1, ...props.stages.map((stage) => stage.duration_ms ?? 0));
  return props.stages.filter((stage) => isStageVisible(stage, byId)).map((stage) => {
    let depth = 0;
    let parentId = stage.parent_id;
    while (parentId !== null && byId.has(parentId)) {
      depth += 1;
      parentId = byId.get(parentId)?.parent_id ?? null;
    }
    const childCount = childrenByParent.value.get(stage.id)?.length ?? 0;
    return {
      ...stage,
      depth,
      childCount,
      expanded: expandedStageIds.value.has(stage.id),
      percent: Math.max(2, ((stage.duration_ms ?? 0) / max) * 100)
    };
  });
});

watch(() => props.stages, (stages) => {
  const stageIdsWithChildren = new Set(
    stages
      .filter((stage) => stages.some((candidate) => candidate.parent_id === stage.id))
      .map((stage) => stage.id)
  );
  const next = new Set<number>();
  for (const stageId of stageIdsWithChildren) {
    if (expandedStageIds.value.has(stageId)) {
      next.add(stageId);
    }
  }
  expandedStageIds.value = next;
}, { immediate: true });

const selectedStage = computed(() => {
  if (props.selectedStageId === null) {
    return null;
  }
  return props.stages.find((stage) => stage.id === props.selectedStageId) ?? null;
});

const selectedMetaRows = computed(() => {
  return Object.entries(selectedStage.value?.meta ?? {}).slice(0, 3).map(([key, value]) => ({
    key,
    value: formatValue(value)
  }));
});

function formatMs(value: number | null): string {
  if (value === null) {
    return '-';
  }
  return `${Math.round(value)}ms`;
}

function toggleStage(stageId: number): void {
  const next = new Set(expandedStageIds.value);
  if (next.has(stageId)) {
    next.delete(stageId);
  } else {
    next.add(stageId);
  }
  expandedStageIds.value = next;
}

function isStageVisible(stage: ProfilerStage, byId: Map<number, ProfilerStage>): boolean {
  let parentId = stage.parent_id;
  while (parentId !== null && byId.has(parentId)) {
    if (!expandedStageIds.value.has(parentId)) {
      return false;
    }
    parentId = byId.get(parentId)?.parent_id ?? null;
  }
  return true;
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) {
    return '';
  }
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  return JSON.stringify(value);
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
  gap: 12px;
  padding: 11px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.profiler-panel__head h3 {
  margin: 0;
  font-size: 13px;
}

.profiler-panel__head span {
  color: var(--cy-subtle);
  font-size: 12px;
}

.stage-summary {
  display: grid;
  gap: 7px;
  padding: 9px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
  background: rgba(8, 13, 18, 0.3);
}

.stage-summary__main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-width: 0;
}

.stage-summary__main strong {
  overflow: hidden;
  color: var(--cy-text);
  font-family: var(--cy-font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-summary__main span {
  flex: 0 0 auto;
  color: var(--cy-accent);
  font-size: 12px;
  font-weight: 800;
}

.stage-summary__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.stage-summary__meta span {
  max-width: 100%;
  overflow: hidden;
  padding: 3px 7px;
  color: var(--cy-subtle);
  border: 1px solid var(--cy-line-soft);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.03);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-list {
  display: grid;
  max-height: 380px;
  overflow: auto;
}

.stage-row {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) minmax(90px, 0.7fr) 58px;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 34px;
  padding: 0 12px;
  border: 0;
  border-bottom: 1px solid var(--cy-line-soft);
  color: var(--cy-muted);
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.stage-row:hover,
.stage-row.is-active {
  color: var(--cy-text);
  background: rgba(50, 211, 182, 0.08);
}

.stage-row__name {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-row__toggle,
.stage-row__toggle-spacer {
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
  width: 18px;
  height: 18px;
}

.stage-row__toggle {
  padding: 0;
  color: var(--cy-subtle);
  border: 0;
  border-radius: 4px;
  background: transparent;
  cursor: pointer;
}

.stage-row__toggle:hover {
  color: var(--cy-text);
  background: rgba(255, 255, 255, 0.08);
}

.stage-row__caret {
  width: 0;
  height: 0;
  border-top: 4px solid transparent;
  border-bottom: 4px solid transparent;
  border-left: 5px solid currentColor;
  transition: transform 0.16s ease;
}

.stage-row__caret.is-expanded {
  transform: rotate(90deg);
}

.stage-row__label {
  overflow: hidden;
  min-width: 0;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-row__child-count {
  flex: 0 0 auto;
  padding: 1px 5px;
  color: var(--cy-subtle);
  border: 1px solid var(--cy-line-soft);
  border-radius: 999px;
  font-size: 10px;
  font-weight: 800;
}

.stage-row__bar {
  height: 7px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.06);
}

.stage-row__bar span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--cy-accent), var(--cy-warn));
}

.stage-row__time {
  color: var(--cy-subtle);
  font-size: 12px;
  text-align: right;
}
</style>
