<template>
  <section class="run-output">
    <div class="run-output__header">
      <strong>运行输出</strong>
      <div class="run-output__state">
        <span>{{ statusText }}</span>
        <i :class="['run-output__dot', `is-${state}`]" aria-hidden="true" />
      </div>
    </div>

    <div class="run-output__body">
      <details class="run-output__section" open>
        <summary>
          <span>打印输出</span>
          <small v-if="result">{{ result.durationMs }} ms</small>
        </summary>
        <pre class="cy-mono">{{ result?.stdout || '暂无打印输出。' }}</pre>
      </details>

      <details class="run-output__section" :open="state === 'error'">
        <summary>
          <span>编译信息</span>
          <AppButton size="small" :icon="CopyDocument" @click.prevent="copyError">复制</AppButton>
        </summary>
        <div class="run-output__meta">
          <span>状态：{{ stateLabel }}</span>
          <span v-if="result">退出码：{{ result.exitCode }}</span>
        </div>
        <pre :class="['cy-mono', result?.status === 'error' && 'is-error']">{{ stderrText }}</pre>
      </details>
    </div>
  </section>
</template>

<script setup lang="ts">
import { CopyDocument } from '@element-plus/icons-vue';
import { ElMessage } from 'element-plus';
import { computed } from 'vue';

import AppButton from './AppButton.vue';
import type { RunResult, RunState } from '@/types/learn';

const props = defineProps<{
  state: RunState;
  result: RunResult | null;
  stale?: boolean;
}>();

const stateLabel = computed(() => {
  const labels: Record<RunState, string> = {
    idle: '待运行',
    compiling: '编译中',
    running: '运行中',
    success: '运行成功',
    error: '运行失败'
  };

  return labels[props.state];
});

const statusText = computed(() => {
  return props.stale ? `${stateLabel.value} · 结果已过期` : stateLabel.value;
});

const stderrText = computed(() => {
  if (!props.result) {
    return '尚未运行。运行失败时，这里会保留 stderr 和 exit code。';
  }

  return `${props.result.stderr || 'stderr 为空。'}\nexit code: ${props.result.exitCode}`;
});

async function copyError(): Promise<void> {
  await navigator.clipboard.writeText(stderrText.value);
  ElMessage.success('已复制输出');
}
</script>

<style scoped>
.run-output {
  width: 100%;
  border: 0;
  border-radius: 6px;
  background: var(--cy-panel);
}

.run-output__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 32px;
  padding: 5px 12px;
  border-bottom: 1px solid var(--cy-line-soft);
}

.run-output__header strong {
  display: block;
  font-size: 12px;
  font-weight: 800;
}

.run-output__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--cy-subtle);
  font-size: 11px;
  font-weight: 700;
}

.run-output__dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: var(--cy-subtle);
  box-shadow: 0 0 0 3px rgba(111, 128, 144, 0.12);
}

.run-output__dot.is-success {
  background: var(--cy-accent);
  box-shadow: 0 0 0 3px rgba(50, 211, 182, 0.14);
}

.run-output__dot.is-error {
  background: var(--cy-error);
  box-shadow: 0 0 0 3px rgba(255, 107, 107, 0.14);
}

.run-output__dot.is-compiling,
.run-output__dot.is-running {
  background: var(--cy-warn);
  box-shadow: 0 0 0 3px rgba(244, 189, 80, 0.14);
}

.run-output__body {
  display: grid;
  gap: 0;
  padding: 0;
}

.run-output__section {
  border: 0;
  border-radius: 0;
  background: rgba(8, 13, 18, 0.45);
}

.run-output__section + .run-output__section {
  border-top: 1px solid var(--cy-line-soft);
}

.run-output__section summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 28px;
  padding: 0 12px;
  color: var(--cy-text);
  cursor: pointer;
  font-size: 12px;
  font-weight: 800;
  list-style: none;
}

.run-output__section summary::-webkit-details-marker {
  display: none;
}

.run-output__section summary::before {
  content: "▸";
  color: var(--cy-subtle);
  font-size: 11px;
  transition: transform 0.18s ease;
}

.run-output__section[open] summary::before {
  transform: rotate(90deg);
}

.run-output__section summary span {
  margin-right: auto;
}

.run-output__section summary small {
  color: var(--cy-muted);
  font-size: 11px;
  font-weight: 600;
}

.run-output__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 0 12px 4px;
  color: var(--cy-subtle);
  font-size: 11px;
}

.run-output pre {
  min-height: 40px;
  margin: 0;
  padding: 7px 12px;
  overflow: auto;
  color: #d7e4ed;
  border: 0;
  border-radius: 0;
  background: var(--cy-code);
  font-size: 12px;
  line-height: 1.45;
}

.run-output pre.is-error {
  color: #ffd7d7;
}

@media (max-width: 760px) {
  .run-output__header {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
