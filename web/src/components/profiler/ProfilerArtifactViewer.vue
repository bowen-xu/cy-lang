<template>
  <section class="artifact-viewer">
    <div class="artifact-viewer__head">
      <span>{{ artifact.name }}</span>
      <ElButton size="small" :loading="loading" @click="loadArtifact">加载 artifact</ElButton>
    </div>
    <pre v-if="content" class="artifact-viewer__content">{{ content }}</pre>
    <ElEmpty v-else description="未加载 artifact" />
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue';

import { fetchProfilerArtifact } from '@/api/profiler';
import type { ProfilerArtifactRef } from '@/types/profiler';

const props = defineProps<{
  runId: string;
  artifact: ProfilerArtifactRef;
}>();

const content = ref('');
const loading = ref(false);

async function loadArtifact(): Promise<void> {
  if (loading.value) {
    return;
  }
  loading.value = true;
  try {
    content.value = await fetchProfilerArtifact(props.runId, props.artifact);
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.artifact-viewer {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(10, 16, 22, 0.88);
}

.artifact-viewer__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 10px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.artifact-viewer__head span {
  overflow: hidden;
  color: var(--cy-muted);
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.artifact-viewer__content {
  max-height: 420px;
  overflow: auto;
  padding: 12px;
  color: var(--cy-muted);
  font-size: 12px;
  line-height: 1.5;
  white-space: pre;
}
</style>
