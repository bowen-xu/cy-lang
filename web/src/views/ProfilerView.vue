<template>
  <div
    :class="['profiler-view', outputExpanded && 'profiler-view--output-expanded']"
    :style="{ '--profiler-header-offset': `${headerOffset}px` }"
  >
    <section class="profiler-view__layout" @pointerdown="collapseOutput">
      <main class="profiler-view__inspector">
        <ProfilerRunToolbar
          v-model:command="store.command"
          v-model:opt-level="store.optLevel"
          v-model:snapshot-level="store.snapshotLevel"
          :runs="store.runs"
          :selected-run-id="store.selectedRunId"
          :running="store.runState === 'running'"
          @refresh="store.loadRuns"
          @select-run="selectRun"
          @delete-run="deleteSelectedRun"
          @clear-history="clearHistory"
        />

        <ElAlert
          v-if="store.loadError"
          :title="store.loadError"
          type="warning"
          show-icon
          :closable="false"
        />

        <ProfilerSummary :profile="store.selectedProfile" :stale="store.isProfileStale" />

        <section class="profiler-view__stack">
          <ProfilerStageTimeline
            :stages="store.selectedProfile?.stages ?? []"
            :selected-stage-id="store.selectedStageId"
            @select="store.selectStage"
          />
          <ProfilerEventList :events="store.selectedProfile?.events ?? []" />
        </section>

        <ProfilerSnapshotExplorer
          :snapshots="store.selectedProfile?.snapshots ?? []"
          :selected-path="store.selectedSnapshotPath"
          @select="store.selectSnapshot"
        />

        <ProfilerSnapshotDetail
          :snapshot="store.selectedSnapshot"
          :run-id="store.selectedRunId"
          :loading="store.snapshotLoading"
        />
      </main>

      <aside class="profiler-view__editor" aria-label="Profiler code editor" @pointerdown.stop>
        <AppCodeEditor
          v-model="store.editorSource"
          :files="store.openEditorFiles"
          :highlight-files="store.editorFiles"
          :active-path="store.activeFilePath"
          :filename="activeEditorFilename"
          :dirty="store.isDirty"
          @select-file="store.selectFile"
          @close-file="store.closeFile"
        >
          <template #actions>
            <div class="profiler-view__editor-actions">
              <AppButton
                type="primary"
                :loading="store.runState === 'running'"
                :disabled="store.runState === 'running'"
                circle
                aria-label="运行 profiler"
                title="运行 profiler"
                @click="runAndReveal"
              />
              <ElDropdown
                trigger="click"
                placement="bottom-end"
                :disabled="store.runState === 'running'"
                @command="handleEditorCommand"
              >
                <button class="profiler-view__more-button" type="button" aria-label="更多编辑器操作">
                  <ElIcon>
                    <MoreFilled />
                  </ElIcon>
                </button>
                <template #dropdown>
                  <ElDropdownMenu>
                    <ElDropdownItem command="restore" :disabled="!store.isDirty">
                      还原编辑器代码
                    </ElDropdownItem>
                  </ElDropdownMenu>
                </template>
              </ElDropdown>
            </div>
          </template>
        </AppCodeEditor>
      </aside>
    </section>

    <section
      :class="['profiler-view__output-dock', outputExpanded ? 'is-expanded' : 'is-collapsed']"
      aria-label="Profiler 运行输出面板"
      @pointerdown.stop
      @click="outputExpanded = true"
    >
      <AppRunOutput
        :state="store.runState"
        :result="store.runResult"
        :stale="store.isProfileStale"
      />
    </section>
  </div>
</template>

<script setup lang="ts">
import { MoreFilled } from '@element-plus/icons-vue';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import AppButton from '@/components/app/AppButton.vue';
import AppCodeEditor from '@/components/app/AppCodeEditor.vue';
import AppRunOutput from '@/components/app/AppRunOutput.vue';
import ProfilerEventList from '@/components/profiler/ProfilerEventList.vue';
import ProfilerRunToolbar from '@/components/profiler/ProfilerRunToolbar.vue';
import ProfilerSnapshotDetail from '@/components/profiler/ProfilerSnapshotDetail.vue';
import ProfilerSnapshotExplorer from '@/components/profiler/ProfilerSnapshotExplorer.vue';
import ProfilerStageTimeline from '@/components/profiler/ProfilerStageTimeline.vue';
import ProfilerSummary from '@/components/profiler/ProfilerSummary.vue';
import { useProfilerStore } from '@/stores/profiler';

const route = useRoute();
const router = useRouter();
const store = useProfilerStore();
const headerOffset = ref(72);
const outputExpanded = ref(false);

const activeEditorFilename = computed(() => {
  return store.activeEditorFile ? `web/.tmp-profiler/${store.activeEditorFile.path}` : 'web/.tmp-profiler/main.cy';
});

onMounted(async () => {
  updateHeaderOffset();
  window.addEventListener('resize', updateHeaderOffset);
  await store.loadRuns();
  const runId = routeRunId();
  if (runId) {
    await store.loadProfile(runId);
  }
});

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateHeaderOffset);
});

watch(() => route.params.runId, () => {
  const runId = routeRunId();
  if (runId && runId !== store.selectedRunId) {
    void store.loadProfile(runId);
  }
});

watch(() => store.runState, (state) => {
  if (state !== 'idle') {
    outputExpanded.value = true;
  }
});

async function runProfiler(): Promise<void> {
  await store.runCurrentProfiler();
  if (store.selectedRunId) {
    await router.replace(`/profiler/${store.selectedRunId}`);
  }
}

async function runAndReveal(): Promise<void> {
  outputExpanded.value = true;
  await runProfiler();
}

async function selectRun(runId: string): Promise<void> {
  outputExpanded.value = false;
  if (!runId) {
    await router.push('/profiler');
    return;
  }
  await router.push(`/profiler/${runId}`);
}

async function deleteSelectedRun(): Promise<void> {
  await store.removeSelectedRun();
  await router.replace('/profiler');
}

async function clearHistory(): Promise<void> {
  await store.clearHistory();
  await router.replace('/profiler');
}

async function handleEditorCommand(command: string | number | object): Promise<void> {
  if (String(command) === 'restore') {
    store.restoreDefaultCode();
  }
}

function collapseOutput(): void {
  outputExpanded.value = false;
}

function routeRunId(): string {
  const value = route.params.runId;
  if (Array.isArray(value)) {
    return value[0] ?? '';
  }
  return typeof value === 'string' ? value : '';
}

function updateHeaderOffset(): void {
  const header = document.querySelector<HTMLElement>('.app-shell__header');
  if (!header) {
    headerOffset.value = 0;
    return;
  }
  const position = window.getComputedStyle(header).position;
  headerOffset.value = position === 'sticky' || position === 'fixed'
    ? Math.max(0, Math.ceil(header.getBoundingClientRect().bottom))
    : 0;
}
</script>

<style scoped>
:global(.app-shell__main:has(.profiler-view)) {
  padding-bottom: 0;
}

.profiler-view {
  --profiler-output-collapsed-height: 32px;
  --profiler-output-bottom-gap: 12px;
  --profiler-output-editor-gap: 10px;
  min-height: calc(100svh - var(--profiler-header-offset, 72px));
  padding: 10px 0 120px;
}

.profiler-view__layout {
  display: grid;
  grid-template-columns: 60vw;
  gap: 0;
  align-items: start;
  width: 60vw;
  min-height: calc(100svh - var(--profiler-header-offset, 72px) - 10px);
}

.profiler-view__inspector {
  display: grid;
  gap: 12px;
  min-width: 0;
  padding: 0 18px 140px 16px;
}

.profiler-view__stack {
  display: grid;
  gap: 12px;
}

.profiler-view__editor {
  position: fixed;
  z-index: 10;
  top: calc(var(--profiler-header-offset, 72px) + 14px);
  right: 0;
  bottom: calc(
    var(--profiler-output-bottom-gap) +
    var(--profiler-output-collapsed-height) +
    var(--profiler-output-editor-gap)
  );
  width: 40vw;
  min-width: 0;
  padding: 0 16px 0 14px;
  background: linear-gradient(90deg, rgba(8, 13, 18, 0.72), var(--cy-bg) 18px);
}

.profiler-view__editor :deep(.code-editor) {
  display: flex;
  flex-direction: column;
  height: 100%;
  max-height: none;
  min-height: 0;
}

.profiler-view__editor :deep(.code-editor__body) {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.profiler-view__editor-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.profiler-view__more-button {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  color: var(--cy-muted);
  border: 1px solid var(--cy-line-soft);
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.035);
  cursor: pointer;
}

.profiler-view__more-button:hover {
  color: var(--cy-text);
  border-color: rgba(50, 211, 182, 0.36);
  background: rgba(50, 211, 182, 0.08);
}

.profiler-view__more-button .el-icon {
  transform: rotate(90deg);
}

.profiler-view__output-dock {
  position: fixed;
  z-index: 30;
  right: 16px;
  bottom: var(--profiler-output-bottom-gap);
  width: calc(40vw - 30px);
  transition:
    transform 0.22s ease,
    opacity 0.22s ease;
}

.profiler-view__output-dock.is-collapsed {
  transform: translateY(calc(100% - 32px));
  opacity: 0.96;
  cursor: pointer;
}

.profiler-view__output-dock.is-expanded {
  transform: translateY(0);
}

.profiler-view__output-dock :deep(.run-output) {
  max-height: min(38svh, 300px);
  overflow: hidden;
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.36);
}

.profiler-view__output-dock :deep(.run-output__body) {
  max-height: calc(min(38svh, 300px) - 36px);
  overflow: auto;
}

.profiler-view__output-dock.is-collapsed :deep(.run-output__body) {
  display: none;
}

@media (max-width: 1120px) {
  .profiler-view__layout {
    grid-template-columns: 1fr;
    width: 100%;
  }

  .profiler-view__editor {
    position: static;
    width: auto;
    height: 560px;
    margin: 0 10px 12px;
    padding: 0;
    background: transparent;
  }

  .profiler-view__output-dock {
    right: 10px;
    left: 10px;
    width: auto;
  }
}

@media (max-width: 760px) {
  .profiler-view {
    padding: 10px;
  }

  .profiler-view__editor :deep(.code-editor) {
    min-height: 360px;
  }
}
</style>
