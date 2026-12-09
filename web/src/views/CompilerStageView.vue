<template>
  <div class="compiler-stage page-section">
    <header class="compiler-stage__bar">
      <RouterLink :to="parentPath">← {{ parentLabel }}</RouterLink>
      <span>/</span>
      <h1>{{ stage?.title ?? 'Unknown stage' }}</h1>
      <code>{{ guide.pinnedCommit.slice(0, 12) }}</code>
    </header>

    <main v-if="stage?.internalNodes?.length" class="compiler-stage__workspace">
      <div class="compiler-stage__canvas">
        <CompilerFlowChart
          v-model="selectedNodeId"
          :nodes="stage.internalNodes"
          variant="linear"
          @open-node="openNode"
        />
      </div>
      <CompilerFlowInspector
        v-if="selectedNode"
        :node="selectedNode"
        :repository-url="guide.repositoryUrl"
      />
    </main>

    <div v-else class="compiler-stage__empty">
      <span>暂无下一级流程</span>
      <RouterLink :to="parentPath">返回上一级</RouterLink>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';

import CompilerFlowChart from '@/components/compiler-guide/CompilerFlowChart.vue';
import CompilerFlowInspector from '@/components/compiler-guide/CompilerFlowInspector.vue';
import {
  compilerGuide as guide,
  findCompilerNode,
  findCompilerNodeParent
} from '@/content/compilerGuide';

const route = useRoute();
const router = useRouter();
const stage = computed(() => findCompilerNode(String(route.params.stageId)));
const parentStage = computed(() => findCompilerNodeParent(String(route.params.stageId)));
const parentPath = computed(() => (
  parentStage.value ? `/compiler-guide/${parentStage.value.id}` : '/compiler-guide'
));
const parentLabel = computed(() => parentStage.value?.title ?? 'Compiler');
const selectedNodeId = ref(stage.value?.internalNodes?.[0]?.id ?? '');
const selectedNode = computed(() => (
  stage.value?.internalNodes?.find((item) => item.id === selectedNodeId.value)
  ?? stage.value?.internalNodes?.[0]
));

watch(stage, (nextStage) => {
  selectedNodeId.value = nextStage?.internalNodes?.[0]?.id ?? '';
});

function openNode(nodeId: string): void {
  void router.push(`/compiler-guide/${nodeId}`);
}
</script>

<style scoped>
.compiler-stage {
  padding-top: 24px;
}

.compiler-stage__bar {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 52px;
  padding: 0 18px;
  border: 1px solid var(--cy-line-soft);
  border-bottom: 0;
  border-radius: 9px 9px 0 0;
  background: rgba(14, 22, 30, 0.94);
}

.compiler-stage__bar a {
  color: var(--cy-accent);
  font-size: 13px;
  font-weight: 750;
}

.compiler-stage__bar > span {
  color: var(--cy-subtle);
}

.compiler-stage__bar h1 {
  min-width: 0;
  margin: 0;
  overflow: hidden;
  font-size: 17px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.compiler-stage__bar code {
  margin-left: auto;
  color: var(--cy-subtle);
  font-size: 11px;
}

.compiler-stage__workspace {
  display: grid;
  grid-template-columns: minmax(420px, 1fr) 340px;
  overflow: hidden;
  min-height: calc(100vh - 175px);
  border: 1px solid var(--cy-line-soft);
  border-radius: 0 0 9px 9px;
  background: var(--cy-bg-soft);
}

.compiler-stage__canvas {
  overflow: auto;
  background-image:
    linear-gradient(rgba(148, 163, 184, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.045) 1px, transparent 1px);
  background-size: 24px 24px;
}

.compiler-stage__empty {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 14px;
  min-height: 420px;
  border: 1px solid var(--cy-line-soft);
  color: var(--cy-muted);
}

.compiler-stage__empty a {
  color: var(--cy-accent);
}

@media (max-width: 760px) {
  .compiler-stage__workspace {
    grid-template-columns: 1fr;
  }
}
</style>
