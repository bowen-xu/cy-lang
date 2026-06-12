<template>
  <section class="snapshot-detail">
    <div class="snapshot-detail__head">
      <h3>{{ snapshot ? `${snapshot.kind} · ${snapshot.stage}` : 'Snapshot detail' }}</h3>
      <span v-if="loading">loading</span>
    </div>
    <ElEmpty v-if="!snapshot && !loading" description="请选择 snapshot" />
    <ElSkeleton v-else-if="loading" :rows="6" animated />
    <ElTabs v-else v-model="activeTab" class="snapshot-detail__tabs">
      <ElTabPane label="Summary" name="summary">
        <AppTable :data="summaryRows">
          <ElTableColumn prop="key" label="Key" width="220" />
          <ElTableColumn prop="value" label="Value" />
        </AppTable>
      </ElTabPane>
      <ElTabPane v-if="snapshot?.kind === 'hir'" label="HIR" name="hir">
        <ProfilerHirTree v-if="snapshot" :snapshot="snapshot" />
      </ElTabPane>
      <ElTabPane v-if="snapshot?.kind === 'mir'" label="MIR" name="mir">
        <ProfilerMirView v-if="snapshot" :snapshot="snapshot" />
      </ElTabPane>
      <ElTabPane v-if="snapshot?.kind === 'llvm-ir'" label="LLVM" name="llvm">
        <ProfilerLlvmOverview v-if="snapshot" :snapshot="snapshot" />
      </ElTabPane>
      <ElTabPane label="Artifacts" name="artifacts">
        <div v-if="snapshot?.artifacts.length" class="snapshot-detail__artifacts">
          <ProfilerArtifactViewer
            v-for="artifact in snapshot.artifacts"
            :key="artifact.path"
            :run-id="runId"
            :artifact="artifact"
          />
        </div>
        <ElEmpty v-else description="暂无 artifact" />
      </ElTabPane>
      <ElTabPane label="Raw JSON" name="raw">
        <ProfilerJsonViewer :value="snapshot" />
      </ElTabPane>
    </ElTabs>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import AppTable from '@/components/app/AppTable.vue';
import ProfilerArtifactViewer from '@/components/profiler/ProfilerArtifactViewer.vue';
import ProfilerHirTree from '@/components/profiler/ProfilerHirTree.vue';
import ProfilerLlvmOverview from '@/components/profiler/ProfilerLlvmOverview.vue';
import ProfilerMirView from '@/components/profiler/ProfilerMirView.vue';
import ProfilerJsonViewer from '@/components/profiler/ProfilerJsonViewer.vue';
import type { ProfilerSnapshot } from '@/types/profiler';

const props = defineProps<{
  snapshot: ProfilerSnapshot | null;
  runId: string;
  loading: boolean;
}>();

const activeTab = ref('summary');

watch(() => `${props.snapshot?.kind ?? ''}:${props.snapshot?.stage ?? ''}`, () => {
  activeTab.value = 'summary';
});

const summaryRows = computed<Record<string, unknown>[]>(() => {
  const summary = props.snapshot?.summary ?? {};
  return Object.entries(summary).map(([key, value]) => ({
    key,
    value: formatValue(value)
  }));
});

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
.snapshot-detail {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(17, 25, 35, 0.72);
}

.snapshot-detail__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.snapshot-detail__head h3 {
  overflow: hidden;
  margin: 0;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.snapshot-detail__head span {
  color: var(--cy-subtle);
  font-size: 12px;
}

.snapshot-detail__tabs {
  padding: 0 12px 12px;
}

.snapshot-detail__artifacts {
  display: grid;
  gap: 10px;
}
</style>
