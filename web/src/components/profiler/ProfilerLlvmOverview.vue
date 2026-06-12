<template>
  <div class="llvm-view">
    <div class="llvm-view__metrics">
      <div v-for="metric in metrics" :key="metric.label" class="llvm-metric">
        <span>{{ metric.label }}</span>
        <strong>{{ metric.value }}</strong>
      </div>
    </div>

    <div class="llvm-view__toolbar">
      <ElSegmented v-model="filter" :options="filterOptions" size="small" />
      <ElInput
        v-model="search"
        size="small"
        clearable
        placeholder="过滤 LLVM symbol"
      />
    </div>

    <section class="llvm-view__section">
      <div class="llvm-view__section-head">
        <h4>{{ sectionTitle }}</h4>
        <span>{{ visibleSymbols.length }} / {{ allSymbols.length }}</span>
      </div>
      <div v-if="visibleSymbols.length" class="llvm-symbol-grid">
        <code v-for="symbol in visibleSymbols" :key="symbol">{{ symbol }}</code>
      </div>
      <ElEmpty v-else description="没有匹配的 LLVM symbol" />
    </section>

    <p class="llvm-view__hint">
      完整 LLVM IR 通常较长，适合在 Artifacts tab 中按文本查看；这里先展示模块规模、调用/异常相关计数和 symbol 分组。
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';

import type { ProfilerSnapshot } from '@/types/profiler';

const props = defineProps<{
  snapshot: ProfilerSnapshot;
}>();

const filter = ref('module');
const search = ref('');

const filterOptions = [
  { label: 'module', value: 'module' },
  { label: 'runtime', value: 'runtime' },
  { label: 'declares', value: 'declares' },
  { label: 'all', value: 'all' }
];

const metrics = computed(() => {
  const summary = props.snapshot.summary ?? {};
  return [
    { label: 'functions', value: formatNumber(summary.function_count) },
    { label: 'declares', value: formatNumber(summary.declaration_count) },
    { label: 'calls', value: formatNumber(summary.call_count) },
    { label: 'invokes', value: formatNumber(summary.invoke_count) },
    { label: 'landingpads', value: formatNumber(summary.landingpad_count) },
    { label: 'lines', value: formatNumber(summary.line_count) }
  ];
});

const functionSymbols = computed(() => props.snapshot.nodes
  .filter((node) => node.kind === 'function')
  .map((node) => String(node.name ?? node.id)));

const declarationSymbols = computed(() => {
  const declarations = props.snapshot.indexes?.declarations;
  return Array.isArray(declarations) ? declarations.map(String) : [];
});

const moduleSymbols = computed(() => functionSymbols.value.filter((name) => {
  return !name.startsWith('_') && !name.startsWith('llvm.');
}));

const runtimeSymbols = computed(() => functionSymbols.value.filter((name) => {
  return name.startsWith('_') || name.startsWith('llvm.');
}));

const allSymbols = computed(() => {
  if (filter.value === 'module') {
    return moduleSymbols.value;
  }
  if (filter.value === 'runtime') {
    return runtimeSymbols.value;
  }
  if (filter.value === 'declares') {
    return declarationSymbols.value;
  }
  return [...new Set([...moduleSymbols.value, ...runtimeSymbols.value, ...declarationSymbols.value])];
});

const visibleSymbols = computed(() => {
  const query = search.value.trim().toLowerCase();
  const symbols = allSymbols.value;
  if (!query) {
    return symbols.slice(0, 240);
  }
  return symbols.filter((symbol) => symbol.toLowerCase().includes(query)).slice(0, 240);
});

const sectionTitle = computed(() => {
  if (filter.value === 'module') {
    return 'Module functions';
  }
  if (filter.value === 'runtime') {
    return 'Runtime / intrinsic functions';
  }
  if (filter.value === 'declares') {
    return 'External declarations';
  }
  return 'All symbols';
});

function formatNumber(value: unknown): string {
  const number = Number(value ?? 0);
  return Number.isFinite(number) ? number.toLocaleString() : '-';
}
</script>

<style scoped>
.llvm-view {
  display: grid;
  gap: 12px;
}

.llvm-view__metrics {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 8px;
}

.llvm-metric {
  display: grid;
  gap: 4px;
  min-width: 0;
  padding: 9px 10px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(8, 13, 20, 0.32);
}

.llvm-metric span {
  color: var(--cy-subtle);
  font-size: 11px;
  text-transform: uppercase;
}

.llvm-metric strong {
  color: var(--cy-text);
  font-size: 16px;
}

.llvm-view__toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
}

.llvm-view__toolbar :deep(.el-input) {
  max-width: 320px;
}

.llvm-view__section {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(8, 13, 20, 0.32);
}

.llvm-view__section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.llvm-view__section-head h4 {
  margin: 0;
  font-size: 13px;
}

.llvm-view__section-head span {
  color: var(--cy-subtle);
  font-size: 12px;
}

.llvm-symbol-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 1px;
  max-height: 420px;
  overflow: auto;
}

.llvm-symbol-grid code {
  overflow: hidden;
  padding: 8px 10px;
  color: var(--cy-muted);
  background: rgba(255, 255, 255, 0.025);
  font-family: var(--cy-font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.llvm-view__hint {
  margin: 0;
  color: var(--cy-subtle);
  font-size: 12px;
  line-height: 1.55;
}

@media (max-width: 920px) {
  .llvm-view__metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .llvm-view__metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .llvm-view__toolbar {
    align-items: stretch;
    flex-direction: column;
  }
}
</style>
