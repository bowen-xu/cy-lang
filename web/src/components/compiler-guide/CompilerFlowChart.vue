<template>
  <div class="flow-chart" :class="`flow-chart--${variant}`">
    <template v-if="variant === 'compiler'">
      <template v-for="(node, index) in primaryNodes" :key="node.id">
        <div v-if="node.kind === 'decision'" class="flow-chart__decision-row">
          <span class="flow-chart__decision-label flow-chart__decision-label--down">no</span>
          <FlowNodeButton
            :node="node"
            :selected="modelValue === node.id"
            @select="selectNode"
            @open="openNode"
          />
          <div v-if="branchNode" class="flow-chart__branch">
            <span>yes</span>
            <i aria-hidden="true">→</i>
            <FlowNodeButton
              :node="branchNode"
              :selected="modelValue === branchNode.id"
              @select="selectNode"
              @open="openNode"
            />
          </div>
        </div>
        <FlowNodeButton
          v-else
          :node="node"
          :selected="modelValue === node.id"
          @select="selectNode"
          @open="openNode"
        />
        <div v-if="index < primaryNodes.length - 1" class="flow-chart__connector" aria-hidden="true">
          <span>↓</span>
        </div>
      </template>
    </template>

    <template v-else>
      <template v-for="(node, index) in nodes" :key="node.id">
        <FlowNodeButton
          :node="node"
          :selected="modelValue === node.id"
          @select="selectNode"
          @open="openNode"
        />
        <div v-if="index < nodes.length - 1" class="flow-chart__connector" aria-hidden="true">
          <span>↓</span>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ArrowRight } from '@element-plus/icons-vue';
import { computed, defineComponent, h, type PropType } from 'vue';

import type { CompilerFlowNode } from '@/types/compilerGuide';

const props = withDefaults(defineProps<{
  nodes: CompilerFlowNode[];
  modelValue: string;
  variant?: 'compiler' | 'linear';
}>(), {
  variant: 'linear'
});

const emit = defineEmits<{
  'update:modelValue': [nodeId: string];
  'open-node': [nodeId: string];
}>();

const primaryNodes = computed(() => props.nodes.filter((item) => item.id !== 'cache-hit-return'));
const branchNode = computed(() => props.nodes.find((item) => item.id === 'cache-hit-return'));

const FlowNodeButton = defineComponent({
  props: {
    node: { type: Object as PropType<CompilerFlowNode>, required: true },
    selected: { type: Boolean, required: true }
  },
  emits: {
    select: (_nodeId: string): boolean => true,
    open: (_nodeId: string): boolean => true
  },
  setup(componentProps, { emit: componentEmit }) {
    return () => h('button', {
      type: 'button',
      class: [
        'flow-chart__node',
        `flow-chart__node--${componentProps.node.kind}`,
        { 'is-selected': componentProps.selected }
      ],
      'aria-pressed': componentProps.selected,
      title: componentProps.node.internalNodes?.length ? '双击进入内部流程' : undefined,
      onClick: () => componentEmit('select', componentProps.node.id),
      onDblclick: () => {
        if (componentProps.node.internalNodes?.length) {
          componentEmit('open', componentProps.node.id);
        }
      }
    }, [
      h('span', { class: 'flow-chart__node-code' }, componentProps.node.code),
      h('strong', componentProps.node.title),
      componentProps.node.internalNodes?.length
        ? h(ArrowRight, { class: 'flow-chart__node-depth', 'aria-label': '包含内部流程' })
        : null
    ]);
  }
});

function selectNode(nodeId: string): void {
  emit('update:modelValue', nodeId);
}

function openNode(nodeId: string): void {
  emit('open-node', nodeId);
}
</script>

<style scoped>
.flow-chart {
  display: flex;
  align-items: center;
  flex-direction: column;
  min-width: 420px;
  padding: 28px 150px 36px 18px;
}

.flow-chart--linear {
  min-width: 360px;
  padding: 28px;
}

.flow-chart--linear :deep(.flow-chart__node) {
  grid-template-columns: minmax(0, 1fr) 20px;
}

.flow-chart--linear :deep(.flow-chart__node-code) {
  display: none;
}

:deep(.flow-chart__node) {
  position: relative;
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) 20px;
  align-items: center;
  gap: 10px;
  width: 250px;
  min-height: 58px;
  padding: 12px 16px;
  color: var(--cy-text);
  border: 1px solid rgba(148, 163, 184, 0.3);
  border-radius: 8px;
  background: #101923;
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.18);
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease, transform 140ms ease;
}

:deep(.flow-chart__node:hover) {
  border-color: rgba(50, 211, 182, 0.72);
  transform: translateY(-1px);
}

:deep(.flow-chart__node.is-selected) {
  border-color: var(--cy-accent);
  background: #10231f;
  box-shadow: 0 0 0 2px rgba(50, 211, 182, 0.12), 0 12px 30px rgba(0, 0, 0, 0.24);
}

:deep(.flow-chart__node--start),
:deep(.flow-chart__node--terminal) {
  border-radius: 999px;
}

:deep(.flow-chart__node--decision) {
  width: 190px;
  min-height: 90px;
  padding-right: 28px;
  padding-left: 28px;
  border-radius: 4px;
  clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%);
  text-align: center;
}

:deep(.flow-chart__node-code) {
  color: var(--cy-subtle);
  font-family: var(--cy-font-mono);
  font-size: 11px;
}

:deep(.flow-chart__node strong) {
  font-size: 14px;
  font-weight: 720;
}

:deep(.flow-chart__node-depth) {
  width: 13px;
  height: 13px;
  color: var(--cy-accent);
}

.flow-chart__connector {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 2px;
  height: 32px;
  background: rgba(50, 211, 182, 0.38);
}

.flow-chart__connector span {
  padding-top: 13px;
  color: var(--cy-accent);
  background: var(--cy-bg-soft);
  font-size: 18px;
}

.flow-chart__decision-row {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
}

.flow-chart__decision-label {
  position: absolute;
  z-index: 2;
  color: var(--cy-subtle);
  font-family: var(--cy-font-mono);
  font-size: 11px;
}

.flow-chart__decision-label--down {
  bottom: -24px;
  left: calc(50% + 12px);
}

.flow-chart__branch {
  position: absolute;
  left: calc(50% + 88px);
  display: flex;
  align-items: center;
  gap: 8px;
  padding-left: 18px;
}

.flow-chart__branch::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 18px;
  height: 1px;
  background: rgba(50, 211, 182, 0.55);
  content: '';
}

.flow-chart__branch > span {
  color: var(--cy-subtle);
  font-family: var(--cy-font-mono);
  font-size: 11px;
}

.flow-chart__branch > i {
  color: var(--cy-accent);
  font-style: normal;
}

.flow-chart__branch :deep(.flow-chart__node) {
  width: 140px;
  min-height: 48px;
  grid-template-columns: 32px minmax(0, 1fr) 0;
  padding: 9px 13px;
}

@media (max-width: 600px) {
  .flow-chart {
    min-width: 390px;
    padding-right: 140px;
  }

  :deep(.flow-chart__node) {
    width: 230px;
  }

  .flow-chart__branch {
    left: calc(50% + 82px);
  }

  .flow-chart__branch :deep(.flow-chart__node) {
    width: 130px;
  }
}
</style>
