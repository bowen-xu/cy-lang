import { ElMessage } from 'element-plus';
import { defineStore } from 'pinia';
import { computed, ref } from 'vue';

import {
  clearProfilerRuns,
  deleteProfilerRun,
  fetchProfilerProfile,
  fetchProfilerRuns,
  fetchProfilerSnapshot,
  runProfiler as runProfilerRequest
} from '@/api/profiler';
import type {
  ProfilerCommand,
  ProfilerEditorFile,
  ProfilerProfile,
  ProfilerRunState,
  ProfilerRunSummary,
  ProfilerSnapshot,
  ProfilerSnapshotLevel,
  ProfilerSnapshotRef
} from '@/types/profiler';
import type { RunResult } from '@/types/learn';

const DEFAULT_SOURCE = `def fibonacci(n: int64) -> int64:
    if n == 0:
        return 0
    if n == 1:
        return 1
    return fibonacci(n - 1) + fibonacci(n - 2)

def main() -> int64:
    print(fibonacci(12))
    return 0
`;

export const useProfilerStore = defineStore('profiler', () => {
  const editorFiles = ref<ProfilerEditorFile[]>([createDefaultFile()]);
  const activeFilePath = ref('profiler/main.cy');
  const command = ref<ProfilerCommand>('run');
  const optLevel = ref(0);
  const snapshotLevel = ref<ProfilerSnapshotLevel>('summary');
  const runState = ref<ProfilerRunState>('idle');
  const loadError = ref('');
  const runOutput = ref({ stdout: '', stderr: '', exitCode: 0, durationMs: 0 });
  const runs = ref<ProfilerRunSummary[]>([]);
  const selectedRunId = ref('');
  const selectedProfile = ref<ProfilerProfile | null>(null);
  const selectedStageId = ref<number | null>(null);
  const selectedSnapshotPath = ref('');
  const selectedSnapshot = ref<ProfilerSnapshot | null>(null);
  const snapshotLoading = ref(false);
  const snapshotCache = new Map<string, ProfilerSnapshot>();
  const profileSourceSnapshot = ref('');

  const openEditorFiles = computed(() => editorFiles.value.filter((file) => file.isOpen));
  const activeEditorFile = computed(() => {
    return editorFiles.value.find((file) => file.path === activeFilePath.value) ?? openEditorFiles.value[0] ?? null;
  });
  const editorSource = computed({
    get() {
      return activeEditorFile.value?.source ?? '';
    },
    set(value: string) {
      updateActiveFileSource(value);
    }
  });
  const isDirty = computed(() => {
    const file = activeEditorFile.value;
    return file ? file.source !== file.defaultSource : false;
  });
  const isProfileStale = computed(() => {
    return Boolean(selectedProfile.value) && profileSourceSnapshot.value !== editorSnapshot();
  });
  const runResult = computed<RunResult | null>(() => {
    if (runState.value === 'idle' || runState.value === 'running') {
      return null;
    }
    return {
      status: runState.value === 'success' ? 'success' : 'error',
      stdout: runOutput.value.stdout,
      stderr: runOutput.value.stderr,
      exitCode: runOutput.value.exitCode,
      durationMs: Math.round(runOutput.value.durationMs)
    };
  });
  const selectedStage = computed(() => {
    if (selectedStageId.value === null) {
      return null;
    }
    return selectedProfile.value?.stages.find((stage) => stage.id === selectedStageId.value) ?? null;
  });
  const longestStage = computed(() => {
    return [...(selectedProfile.value?.stages ?? [])].sort((left, right) => {
      return (right.duration_ms ?? 0) - (left.duration_ms ?? 0);
    })[0] ?? null;
  });

  async function loadRuns(): Promise<void> {
    loadError.value = '';
    try {
      runs.value = await fetchProfilerRuns();
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : '加载 profiler 历史失败';
    }
  }

  async function loadProfile(runId: string): Promise<void> {
    if (!runId) {
      return;
    }
    loadError.value = '';
    try {
      const profile = await fetchProfilerProfile(runId);
      applyProfile(runId, profile, false);
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : '加载 profiler 结果失败';
    }
  }

  async function removeSelectedRun(): Promise<void> {
    if (!selectedRunId.value) {
      return;
    }
    const runId = selectedRunId.value;
    loadError.value = '';
    try {
      await deleteProfilerRun(runId);
      resetSelectedProfile();
      await loadRuns();
      ElMessage.success('已删除当前 profiler 历史');
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : '删除 profiler 历史失败';
    }
  }

  async function clearHistory(): Promise<void> {
    loadError.value = '';
    try {
      await clearProfilerRuns();
      runs.value = [];
      resetSelectedProfile();
      ElMessage.success('已清空 profiler 历史');
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : '清空 profiler 历史失败';
    }
  }

  async function runCurrentProfiler(): Promise<void> {
    const entry = activeEditorFile.value;
    if (!entry) {
      return;
    }
    runState.value = 'running';
    loadError.value = '';
    runOutput.value = { stdout: '', stderr: '', exitCode: 0, durationMs: 0 };

    try {
      const result = await runProfilerRequest({
        command: command.value,
        optLevel: optLevel.value,
        snapshots: snapshotLevel.value,
        entryPath: entry.path,
        files: editorFiles.value.map((file) => ({
          path: file.path,
          source: file.source,
          isEntry: file.path === entry.path || undefined
        }))
      });
      runOutput.value = {
        stdout: result.stdout,
        stderr: result.stderr,
        exitCode: result.exitCode,
        durationMs: result.durationMs
      };
      applyProfile(result.runId, result.profile, true);
      await loadRuns();
      runState.value = result.profile.status === 'ok' ? 'success' : 'error';
    } catch (error) {
      runState.value = 'error';
      loadError.value = error instanceof Error ? error.message : 'Profiler 运行失败';
    }
  }

  async function selectSnapshot(snapshot: ProfilerSnapshotRef): Promise<void> {
    if (!selectedRunId.value) {
      return;
    }
    selectedSnapshotPath.value = snapshot.path;
    const cacheKey = `${selectedRunId.value}:${snapshot.path}`;
    const cached = snapshotCache.get(cacheKey);
    if (cached) {
      selectedSnapshot.value = cached;
      return;
    }

    snapshotLoading.value = true;
    try {
      const value = await fetchProfilerSnapshot(selectedRunId.value, snapshot.path);
      snapshotCache.set(cacheKey, value);
      selectedSnapshot.value = value;
    } catch (error) {
      ElMessage.error(error instanceof Error ? error.message : '加载 snapshot 失败');
    } finally {
      snapshotLoading.value = false;
    }
  }

  function selectStage(stageId: number): void {
    selectedStageId.value = stageId;
  }

  function selectFile(path: string): void {
    const file = editorFiles.value.find((item) => item.path === path);
    if (!file) {
      return;
    }
    file.isOpen = true;
    activeFilePath.value = path;
  }

  function closeFile(path: string): void {
    const file = editorFiles.value.find((item) => item.path === path);
    if (!file) {
      return;
    }
    file.isOpen = false;
    if (activeFilePath.value === path) {
      activeFilePath.value = openEditorFiles.value[0]?.path ?? path;
    }
  }

  function restoreDefaultCode(): void {
    const file = activeEditorFile.value;
    if (!file) {
      return;
    }
    file.source = file.defaultSource;
    ElMessage.success('已还原默认代码');
  }

  function updateActiveFileSource(source: string): void {
    const file = activeEditorFile.value;
    if (!file) {
      return;
    }
    file.source = source;
  }

  function applyProfile(runId: string, profile: ProfilerProfile, fromCurrentEditor: boolean): void {
    selectedRunId.value = runId;
    selectedProfile.value = profile;
    selectedStageId.value = longestStage.value?.id ?? profile.stages[0]?.id ?? null;
    selectedSnapshotPath.value = '';
    selectedSnapshot.value = null;
    profileSourceSnapshot.value = fromCurrentEditor ? editorSnapshot() : '';
    const preferred = [...profile.snapshots].reverse().find((snapshot) => snapshot.kind === 'mir')
      ?? [...profile.snapshots].reverse().find((snapshot) => snapshot.kind === 'hir')
      ?? profile.snapshots[0];
    if (preferred) {
      void selectSnapshot(preferred);
    }
  }

  function resetSelectedProfile(): void {
    selectedRunId.value = '';
    selectedProfile.value = null;
    selectedStageId.value = null;
    selectedSnapshotPath.value = '';
    selectedSnapshot.value = null;
    profileSourceSnapshot.value = '';
  }

  function editorSnapshot(): string {
    return JSON.stringify(editorFiles.value.map((file) => ({
      path: file.path,
      source: file.source,
      isEntry: file.path === activeFilePath.value
    })));
  }

  return {
    editorFiles,
    activeFilePath,
    command,
    optLevel,
    snapshotLevel,
    runState,
    loadError,
    runOutput,
    runs,
    selectedRunId,
    selectedProfile,
    selectedStageId,
    selectedStage,
    selectedSnapshotPath,
    selectedSnapshot,
    snapshotLoading,
    openEditorFiles,
    activeEditorFile,
    editorSource,
    isDirty,
    isProfileStale,
    runResult,
    longestStage,
    loadRuns,
    loadProfile,
    removeSelectedRun,
    clearHistory,
    runCurrentProfiler,
    selectSnapshot,
    selectStage,
    selectFile,
    closeFile,
    restoreDefaultCode
  };
});

function createDefaultFile(): ProfilerEditorFile {
  return {
    path: 'profiler/main.cy',
    source: DEFAULT_SOURCE,
    defaultSource: DEFAULT_SOURCE,
    isEntry: true,
    isOpen: true
  };
}
