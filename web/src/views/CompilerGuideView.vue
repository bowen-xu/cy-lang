<template>
  <div class="compiler-flow page-section">
    <header class="compiler-flow__bar">
      <h1>{{ guide.title }}</h1>
      <code>{{ guide.pinnedCommit.slice(0, 12) }}</code>
    </header>

    <main class="compiler-flow__workspace">
      <div class="compiler-flow__canvas">
        <CompilerFlowChart
          v-model="selectedNodeId"
          :nodes="guide.nodes"
          variant="compiler"
          @open-node="openNode"
        />
      </div>
      <CompilerFlowInspector
        v-if="selectedNode"
        :node="selectedNode"
        :repository-url="guide.repositoryUrl"
      />
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';

import CompilerFlowChart from '@/components/compiler-guide/CompilerFlowChart.vue';
import CompilerFlowInspector from '@/components/compiler-guide/CompilerFlowInspector.vue';
import { compilerGuide as guide } from '@/content/compilerGuide';

const selectedNodeId = ref('semantic-hir');
const router = useRouter();
const selectedNode = computed(() => (
  guide.nodes.find((item) => item.id === selectedNodeId.value) ?? guide.nodes[0]
));

function openNode(nodeId: string): void {
  void router.push(`/compiler-guide/${nodeId}`);
}
</script>

<style scoped>
.compiler-flow {
  padding-top: 24px;
}

.compiler-flow__bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-height: 52px;
  padding: 0 18px;
  border: 1px solid var(--cy-line-soft);
  border-bottom: 0;
  border-radius: 9px 9px 0 0;
  background: rgba(14, 22, 30, 0.94);
}

.compiler-flow__bar h1 {
  margin: 0;
  font-size: 17px;
  letter-spacing: -0.01em;
}

.compiler-flow__bar code {
  color: var(--cy-subtle);
  font-size: 11px;
}

.compiler-flow__workspace {
  display: grid;
  grid-template-columns: minmax(420px, 1fr) 340px;
  overflow: hidden;
  min-height: calc(100vh - 175px);
  border: 1px solid var(--cy-line-soft);
  border-radius: 0 0 9px 9px;
  background: var(--cy-bg-soft);
}

.compiler-flow__canvas {
  overflow: auto;
  background-image:
    linear-gradient(rgba(148, 163, 184, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.045) 1px, transparent 1px);
  background-size: 24px 24px;
}

@media (max-width: 760px) {
  .compiler-flow__workspace {
    grid-template-columns: 1fr;
  }

  .compiler-flow__canvas {
    max-height: 720px;
  }
}
</style>
