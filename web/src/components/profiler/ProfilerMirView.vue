<template>
  <div class="mir-view">
    <div class="mir-view__toolbar">
      <ElInput
        v-model="filterText"
        size="small"
        clearable
        placeholder="过滤函数、block、opcode"
      />
      <span>{{ functions.length }} functions · {{ blocks.length }} blocks · {{ instructions.length }} instr</span>
    </div>

    <section v-if="visibleFunctions.length" class="mir-view__functions">
      <article
        v-for="func in visibleFunctions"
        :key="func.id"
        class="mir-function"
      >
        <header class="mir-function__head">
          <div>
            <h4>{{ func.name ?? func.id }}</h4>
            <p>{{ functionSignature(func) }}</p>
          </div>
          <div class="mir-function__badges">
            <ElTag size="small" effect="plain">{{ formatValue(func.exception_lowering_mode) || 'eh unknown' }}</ElTag>
            <ElTag size="small" effect="plain">{{ formatValue(func.block_count) }} blocks</ElTag>
            <ElTag size="small" effect="plain">{{ formatValue(func.eh_region_count) }} EH</ElTag>
          </div>
        </header>

        <div class="mir-function__flow">
          <span
            v-for="block in blocksForFunction(func)"
            :key="block.id"
            class="mir-function__block-chip"
          >
            {{ block.name }}
          </span>
        </div>

        <div class="mir-block-list">
          <details
            v-for="block in blocksForFunction(func)"
            :key="block.id"
            class="mir-block"
          >
            <summary>
              <span class="mir-block__name">{{ block.name }}</span>
              <span>{{ formatValue(block.instruction_count) }} instr</span>
              <span>pred {{ formatValue(block.predecessors) || '[]' }}</span>
            </summary>
            <div class="mir-block__body">
              <div class="mir-block__terminator">
                <strong>terminator</strong>
                <code>{{ formatTerminator(block.terminator) }}</code>
              </div>
              <ol v-if="instructionsForBlock(block).length" class="mir-instr-list">
                <li v-for="instr in instructionsForBlock(block)" :key="instr.id">
                  <code>{{ instructionLabel(instr) }}</code>
                </li>
              </ol>
              <ElEmpty v-else description="当前 block 没有 instruction" />
            </div>
          </details>
        </div>
      </article>
    </section>
    <ElEmpty v-else description="没有匹配的 MIR 函数" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';

import type { ProfilerNode, ProfilerSnapshot } from '@/types/profiler';

const props = defineProps<{
  snapshot: ProfilerSnapshot;
}>();

const filterText = ref('');

const functions = computed(() => props.snapshot.nodes.filter((node) => node.kind === 'function'));
const blocks = computed(() => props.snapshot.nodes.filter((node) => node.kind === 'basic_block'));
const instructions = computed(() => props.snapshot.nodes.filter((node) => node.kind === 'instruction'));

const visibleFunctions = computed(() => {
  const query = filterText.value.trim().toLowerCase();
  if (!query) {
    return functions.value;
  }
  return functions.value.filter((func) => {
    const relatedBlocks = blocksForFunction(func);
    const relatedInstructions = relatedBlocks.flatMap((block) => instructionsForBlock(block));
    return [
      func,
      ...relatedBlocks,
      ...relatedInstructions
    ].some((node) => JSON.stringify(node).toLowerCase().includes(query));
  });
});

function blocksForFunction(func: ProfilerNode): ProfilerNode[] {
  const functionName = String(func.name ?? '');
  return blocks.value.filter((block) => block.function === functionName);
}

function instructionsForBlock(block: ProfilerNode): ProfilerNode[] {
  const prefix = `${block.id}:instr:`;
  return instructions.value.filter((instr) => instr.id.startsWith(prefix));
}

function functionSignature(func: ProfilerNode): string {
  const params = `${formatValue(func.param_count) || 0} params`;
  const ret = formatValue(func.return_type) || '?';
  const abi = func.uses_exception_abi ? 'exception ABI' : 'clean ABI';
  return `${params} -> ${ret} · ${abi}`;
}

function instructionLabel(instr: ProfilerNode): string {
  const dest = formatValue(instr.dest);
  const opcode = formatValue(instr.opcode) || 'INSTR';
  const lhs = operandLabel(instr.lhs);
  const rhs = operandLabel(instr.rhs);
  const expr = [lhs, rhs].filter(Boolean).join(', ');
  return `${dest ? `${dest} = ` : ''}${opcode}${expr ? ` ${expr}` : ''}`;
}

function operandLabel(value: unknown): string {
  if (!isRecord(value)) {
    return formatValue(value);
  }
  if (value.kind === 'const') {
    return formatValue(value.value);
  }
  if (value.kind === 'var' && isRecord(value.value)) {
    return formatValue(value.value.name);
  }
  return formatValue(value);
}

function formatTerminator(value: unknown): string {
  if (!value) {
    return 'fallthrough / none';
  }
  if (!isRecord(value)) {
    return formatValue(value);
  }
  const kind = formatValue(value.kind) || formatValue(value.opcode) || 'terminator';
  const target = formatValue(value.target ?? value.dest ?? value.true_label ?? value.false_label);
  return target ? `${kind} -> ${target}` : formatValue(value);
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

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}
</script>

<style scoped>
.mir-view {
  display: grid;
  gap: 12px;
}

.mir-view__toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
}

.mir-view__toolbar :deep(.el-input) {
  max-width: 320px;
}

.mir-view__toolbar span {
  color: var(--cy-subtle);
  font-size: 12px;
}

.mir-view__functions {
  display: grid;
  gap: 12px;
}

.mir-function {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(8, 13, 20, 0.32);
}

.mir-function__head {
  display: flex;
  justify-content: space-between;
  gap: 14px;
  padding: 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.mir-function__head h4 {
  margin: 0;
  color: var(--cy-text);
  font-family: var(--cy-font-mono);
  font-size: 13px;
}

.mir-function__head p {
  margin: 5px 0 0;
  color: var(--cy-subtle);
  font-size: 12px;
}

.mir-function__badges {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

.mir-function__flow {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.mir-function__block-chip {
  border: 1px solid rgba(93, 198, 255, 0.24);
  border-radius: 999px;
  padding: 3px 8px;
  color: #9edfff;
  background: rgba(93, 198, 255, 0.07);
  font-family: var(--cy-font-mono);
  font-size: 11px;
}

.mir-block-list {
  display: grid;
}

.mir-block {
  border-bottom: 1px solid var(--cy-line-soft);
}

.mir-block:last-child {
  border-bottom: 0;
}

.mir-block summary {
  display: grid;
  grid-template-columns: minmax(140px, 1fr) 80px minmax(100px, 1fr);
  gap: 10px;
  padding: 9px 12px;
  color: var(--cy-muted);
  cursor: pointer;
}

.mir-block summary:hover {
  color: var(--cy-text);
  background: rgba(255, 255, 255, 0.04);
}

.mir-block__name {
  color: var(--cy-text);
  font-family: var(--cy-font-mono);
  font-weight: 700;
}

.mir-block__body {
  display: grid;
  gap: 8px;
  padding: 0 12px 12px;
}

.mir-block__terminator {
  display: grid;
  gap: 4px;
  padding: 8px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.04);
}

.mir-block__terminator strong {
  color: var(--cy-subtle);
  font-size: 11px;
  text-transform: uppercase;
}

.mir-block code,
.mir-instr-list code {
  color: var(--cy-muted);
  font-family: var(--cy-font-mono);
  font-size: 12px;
}

.mir-instr-list {
  display: grid;
  gap: 5px;
  margin: 0;
  padding-left: 24px;
}

@media (max-width: 760px) {
  .mir-function__head,
  .mir-block summary {
    grid-template-columns: 1fr;
  }

  .mir-function__head {
    flex-direction: column;
  }

  .mir-function__badges {
    justify-content: flex-start;
  }
}
</style>
