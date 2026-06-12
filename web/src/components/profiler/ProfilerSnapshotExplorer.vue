<template>
  <section class="profiler-panel">
    <div class="profiler-panel__head">
      <h3>Snapshots</h3>
      <span>{{ snapshots.length }} files</span>
    </div>
    <ElEmpty v-if="snapshots.length === 0" description="暂无 snapshot" />
    <div v-else class="snapshot-list">
      <button
        v-for="snapshot in snapshots"
        :key="snapshot.path"
        :class="['snapshot-row', snapshot.path === selectedPath && 'is-active']"
        type="button"
        @click="$emit('select', snapshot)"
      >
        <span class="snapshot-row__kind">{{ snapshot.kind }}</span>
        <span class="snapshot-row__name">{{ snapshot.name }}</span>
        <span class="snapshot-row__size">{{ formatSize(snapshot.size) }}</span>
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import type { ProfilerSnapshotRef } from '@/types/profiler';

defineProps<{
  snapshots: ProfilerSnapshotRef[];
  selectedPath: string;
}>();

defineEmits<{
  select: [snapshot: ProfilerSnapshotRef];
}>();

function formatSize(size: number): string {
  if (size > 1024 * 1024) {
    return `${(size / 1024 / 1024).toFixed(1)}MB`;
  }
  if (size > 1024) {
    return `${Math.round(size / 1024)}KB`;
  }
  return `${size}B`;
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

.profiler-panel__head span {
  color: var(--cy-subtle);
  font-size: 12px;
}

.snapshot-list {
  display: grid;
  max-height: 300px;
  overflow: auto;
}

.snapshot-row {
  display: grid;
  grid-template-columns: 70px minmax(0, 1fr) 48px;
  align-items: center;
  gap: 8px;
  min-height: 34px;
  padding: 0 12px;
  border: 0;
  border-bottom: 1px solid var(--cy-line-soft);
  color: var(--cy-muted);
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.snapshot-row:hover,
.snapshot-row.is-active {
  color: var(--cy-text);
  background: rgba(50, 211, 182, 0.08);
}

.snapshot-row__kind {
  color: var(--cy-accent);
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
}

.snapshot-row__name {
  overflow: hidden;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.snapshot-row__size {
  color: var(--cy-subtle);
  font-size: 11px;
  text-align: right;
}
</style>
