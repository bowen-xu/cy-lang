<template>
  <section class="profiler-toolbar">
    <div class="profiler-toolbar__group">
      <span class="profiler-toolbar__label">Command</span>
      <ElSegmented
        :model-value="command"
        :options="commandOptions"
        size="small"
        @update:model-value="$emit('update:command', $event as ProfilerCommand)"
      />
    </div>
    <div class="profiler-toolbar__group">
      <span class="profiler-toolbar__label">Optimize</span>
      <ElSegmented
        :model-value="optLevel"
        :options="optOptions"
        size="small"
        @update:model-value="$emit('update:opt-level', Number($event))"
      />
    </div>
    <div class="profiler-toolbar__group">
      <span class="profiler-toolbar__label">Snapshots</span>
      <ElSelect
        :model-value="snapshotLevel"
        size="small"
        class="profiler-toolbar__select"
        @update:model-value="$emit('update:snapshot-level', $event as ProfilerSnapshotLevel)"
      >
        <ElOption label="summary" value="summary" />
        <ElOption label="off" value="off" />
        <ElOption label="full" value="full" />
      </ElSelect>
    </div>
    <div class="profiler-toolbar__group profiler-toolbar__history">
      <span class="profiler-toolbar__label">History</span>
      <ElSelect
        :model-value="selectedRunId"
        size="small"
        filterable
        clearable
        placeholder="选择 run"
        class="profiler-toolbar__history-select"
        @update:model-value="$emit('select-run', String($event ?? ''))"
      >
        <ElOption
          v-for="run in runs"
          :key="run.id"
          :label="runLabel(run)"
          :value="run.id"
        />
      </ElSelect>
    </div>
    <div class="profiler-toolbar__actions">
      <ElTooltip content="刷新历史">
        <ElButton :icon="Refresh" circle size="small" @click="$emit('refresh')" />
      </ElTooltip>
      <ElPopconfirm
        title="删除当前选中的 profiler 历史？"
        confirm-button-text="删除"
        cancel-button-text="取消"
        width="220"
        @confirm="$emit('delete-run')"
      >
        <template #reference>
          <ElButton
            :icon="Delete"
            :disabled="!selectedRunId || running"
            circle
            size="small"
            title="删除当前历史"
          />
        </template>
      </ElPopconfirm>
      <ElPopconfirm
        title="清空全部 profiler 历史？"
        confirm-button-text="清空"
        cancel-button-text="取消"
        width="220"
        @confirm="$emit('clear-history')"
      >
        <template #reference>
          <ElButton
            :icon="FolderDelete"
            :disabled="runs.length === 0 || running"
            circle
            size="small"
            title="清空历史"
          />
        </template>
      </ElPopconfirm>
    </div>
  </section>
</template>

<script setup lang="ts">
import { Delete, FolderDelete, Refresh } from '@element-plus/icons-vue';

import type {
  ProfilerCommand,
  ProfilerRunSummary,
  ProfilerSnapshotLevel
} from '@/types/profiler';

defineProps<{
  command: ProfilerCommand;
  optLevel: number;
  snapshotLevel: ProfilerSnapshotLevel;
  runs: ProfilerRunSummary[];
  selectedRunId: string;
  running: boolean;
}>();

defineEmits<{
  'update:command': [value: ProfilerCommand];
  'update:opt-level': [value: number];
  'update:snapshot-level': [value: ProfilerSnapshotLevel];
  'select-run': [value: string];
  refresh: [];
  'delete-run': [];
  'clear-history': [];
}>();

const commandOptions = [
  { label: 'run', value: 'run' },
  { label: 'ir', value: 'ir' },
  { label: 'build', value: 'build' }
];
const optOptions = [
  { label: 'O0', value: 0 },
  { label: 'O1', value: 1 },
  { label: 'O2', value: 2 },
  { label: 'O3', value: 3 }
];

function runLabel(run: ProfilerRunSummary): string {
  return `${run.command} O${run.optLevel} · ${Math.round(run.durationMs)}ms · ${run.id}`;
}
</script>

<style scoped>
.profiler-toolbar {
  display: flex;
  align-items: end;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(17, 25, 35, 0.78);
}

.profiler-toolbar__group {
  display: grid;
  gap: 6px;
}

.profiler-toolbar__label {
  color: var(--cy-subtle);
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
}

.profiler-toolbar__select {
  width: 118px;
}

.profiler-toolbar__history {
  flex: 1 1 240px;
  min-width: 220px;
}

.profiler-toolbar__history-select {
  width: 100%;
}

.profiler-toolbar__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

@media (max-width: 760px) {
  .profiler-toolbar__actions {
    width: 100%;
    margin-left: 0;
  }
}
</style>
