import { ElMessage } from 'element-plus';
import { defineStore } from 'pinia';
import { computed, ref } from 'vue';

import { fetchExample, fetchExampleHighlights, fetchExamples, runCyCode, saveUserCode } from '@/api/learn';
import type {
  LessonCodeFenceHighlight,
  LessonExample,
  LessonFile,
  LessonListItem,
  RunResult,
  RunState,
  SaveState
} from '@/types/learn';
import { loadFallbackExample, loadFallbackExamples } from '@/utils/fallbackExamples';

export interface EditorFileState extends LessonFile {
  defaultSource: string;
  isOpen: boolean;
}

export const useLearnStore = defineStore('learn', () => {
  const examples = ref<LessonListItem[]>([]);
  const selectedExampleId = ref<string>('');
  const selectedExample = ref<LessonExample | null>(null);
  const editorLessonId = ref<string>('');
  const editorFiles = ref<EditorFileState[]>([]);
  const activeFilePath = ref<string>('');
  const runState = ref<RunState>('idle');
  const saveState = ref<SaveState>('idle');
  const runResult = ref<RunResult | null>(null);
  const loadError = ref<string>('');
  const lessonLoading = ref(false);
  const resultSourceSnapshot = ref<string>('');
  const codeFenceHighlightCache = new Map<string, LessonCodeFenceHighlight[]>();
  const codeFenceHighlightRequests = new Map<string, Promise<LessonCodeFenceHighlight[]>>();

  const openEditorFiles = computed(() => {
    return editorFiles.value.filter((file) => file.isOpen);
  });

  const closedEditorFiles = computed(() => {
    return editorFiles.value.filter((file) => !file.isOpen);
  });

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
    const activeFile = activeEditorFile.value;
    return activeFile ? activeFile.source !== activeFile.defaultSource : false;
  });

  const groupedExamples = computed(() => {
    return examples.value.reduce<Record<string, LessonListItem[]>>((groups, example) => {
      groups[example.section] ??= [];
      groups[example.section].push(example);
      return groups;
    }, {});
  });

  const isResultStale = computed(() => {
    return Boolean(runResult.value) && resultSourceSnapshot.value !== editorSnapshot();
  });

  async function loadExamples(): Promise<void> {
    loadError.value = '';
    try {
      examples.value = await fetchExamples();
    } catch (error) {
      examples.value = loadFallbackExamples();
      loadError.value = error instanceof Error ? error.message : '示例 API 不可用，已使用构建期示例。';
    }

    if (selectedExampleId.value && !examples.value.some((item) => item.id === selectedExampleId.value)) {
      selectedExampleId.value = '';
      selectedExample.value = null;
      editorLessonId.value = '';
      editorFiles.value = [];
      activeFilePath.value = '';
    }
  }

  async function selectExample(exampleId: string): Promise<void> {
    if (!examples.value.some((item) => item.id === exampleId)) {
      return;
    }

    selectedExampleId.value = exampleId;
    lessonLoading.value = true;
    runState.value = 'idle';
    runResult.value = null;
    resultSourceSnapshot.value = '';

    try {
      const nextExample = await loadExample(exampleId);
      if (selectedExampleId.value !== exampleId) {
        return;
      }

      selectedExample.value = {
        ...nextExample,
        codeFenceHighlights: codeFenceHighlightCache.get(exampleId) ?? nextExample.codeFenceHighlights ?? []
      };
      hydrateEditorFiles(nextExample);
      if (!codeFenceHighlightCache.has(exampleId)) {
        void loadExampleHighlights(exampleId);
      }
    } catch (error) {
      loadError.value = error instanceof Error ? error.message : '加载当前章节失败';
    } finally {
      if (selectedExampleId.value === exampleId) {
        lessonLoading.value = false;
      }
    }
  }

  async function loadExample(exampleId: string): Promise<LessonExample> {
    try {
      return await fetchExample(exampleId);
    } catch (error) {
      const fallback = await loadFallbackExample(exampleId);
      if (fallback) {
        loadError.value = error instanceof Error ? error.message : '示例 API 不可用，已使用构建期示例。';
        return fallback;
      }
      throw error;
    }
  }

  async function loadExampleHighlights(exampleId: string): Promise<void> {
    try {
      const cached = codeFenceHighlightCache.get(exampleId);
      if (cached) {
        applyExampleHighlights(exampleId, cached);
        return;
      }

      let request = codeFenceHighlightRequests.get(exampleId);
      if (!request) {
        request = fetchExampleHighlights(exampleId).finally(() => {
          codeFenceHighlightRequests.delete(exampleId);
        });
        codeFenceHighlightRequests.set(exampleId, request);
      }

      const highlights = await request;
      codeFenceHighlightCache.set(exampleId, highlights);
      applyExampleHighlights(exampleId, highlights);
    } catch {
      // Basic Markdown lexical highlighting remains available when semantic highlights fail.
    }
  }

  function applyExampleHighlights(exampleId: string, highlights: LessonCodeFenceHighlight[]): void {
    if (selectedExampleId.value === exampleId && selectedExample.value) {
      selectedExample.value = {
        ...selectedExample.value,
        codeFenceHighlights: highlights
      };
    }
  }

  function restoreDefault(): void {
    const activeFile = activeEditorFile.value;
    if (!activeFile) {
      return;
    }

    updateFileSource(activeFile.path, activeFile.defaultSource);
    ElMessage.success('已还原为示例代码');
  }

  async function runCurrentCode(): Promise<void> {
    if (!selectedExample.value || !activeEditorFile.value) {
      return;
    }

    runState.value = 'compiling';
    runResult.value = null;

    try {
      const result = await runCyCode({
        entryPath: selectedExample.value.entryPath,
        files: editorFiles.value.map((file) => ({
          path: file.path,
          source: file.source,
          isEntry: file.path === selectedExample.value?.entryPath || undefined
        }))
      });
      runResult.value = result;
      resultSourceSnapshot.value = editorSnapshot();
      runState.value = result.status;
    } catch (error) {
      const message = error instanceof Error ? error.message : '运行失败';
      runResult.value = {
        status: 'error',
        stdout: '',
        stderr: message,
        exitCode: 1,
        durationMs: 0
      };
      resultSourceSnapshot.value = editorSnapshot();
      runState.value = 'error';
    }
  }

  async function saveCurrentCode(path: string, filename: string): Promise<string | null> {
    const activeFile = activeEditorFile.value;
    if (!activeFile) {
      return null;
    }

    saveState.value = 'saving';

    try {
      const result = await saveUserCode({
        path,
        filename,
        source: activeFile.source
      });
      saveState.value = 'saved';
      ElMessage.success(`已保存到 ${result.relativePath}`);
      return result.relativePath;
    } catch (error) {
      saveState.value = 'error';
      ElMessage.error(error instanceof Error ? error.message : '保存失败');
      return null;
    }
  }

  function selectFile(path: string): void {
    const file = editorFiles.value.find((item) => item.path === path);
    if (!file) {
      return;
    }
    file.isOpen = true;
    activeFilePath.value = file.path;
  }

  function closeFile(path: string): void {
    const file = editorFiles.value.find((item) => item.path === path);
    if (!file) {
      return;
    }

    file.isOpen = false;
    if (activeFilePath.value !== path) {
      return;
    }

    const nextFile = openEditorFiles.value[0];
    if (nextFile) {
      activeFilePath.value = nextFile.path;
      return;
    }

    file.isOpen = true;
    activeFilePath.value = file.path;
  }

  function openFile(path: string): void {
    selectFile(path);
  }

  function createFile(): void {
    let index = editorFiles.value.length + 1;
    let path = `scratch-${index}.cy`;
    while (editorFiles.value.some((file) => file.path === path)) {
      index += 1;
      path = `scratch-${index}.cy`;
    }

    editorFiles.value.push({
      path,
      source: '',
      defaultSource: '',
      isOpen: true
    });
    activeFilePath.value = path;
  }

  function hydrateEditorFiles(example: LessonExample): void {
    const isSameEditorLesson = editorLessonId.value === example.id;
    const previousFiles = new Map(editorFiles.value.map((file) => [file.path, file]));
    const files = example.files.length > 0
      ? example.files
      : [{ path: example.path, source: example.defaultSource, isEntry: true }];

    editorFiles.value = files.map((file) => {
      const previous = isSameEditorLesson ? previousFiles.get(file.path) : undefined;
      return {
        path: file.path,
        source: previous?.source ?? file.source,
        defaultSource: file.source,
        isEntry: file.isEntry,
        isOpen: previous?.isOpen ?? true
      };
    });

    const preferredPath = editorFiles.value.find((file) => file.path === example.entryPath)?.path
      ?? editorFiles.value[0]?.path
      ?? '';
    activeFilePath.value = isSameEditorLesson && editorFiles.value.some((file) => file.path === activeFilePath.value)
      ? activeFilePath.value
      : preferredPath;
    editorLessonId.value = example.id;
    if (activeFilePath.value) {
      selectFile(activeFilePath.value);
    }
  }

  function updateActiveFileSource(source: string): void {
    const activeFile = activeEditorFile.value;
    if (!activeFile) {
      return;
    }
    updateFileSource(activeFile.path, source);
  }

  function updateFileSource(path: string, source: string): void {
    const file = editorFiles.value.find((item) => item.path === path);
    if (file) {
      file.source = source;
    }
  }

  function editorSnapshot(): string {
    return JSON.stringify(editorFiles.value.map((file) => ({
      path: file.path,
      source: file.source
    })));
  }

  return {
    activeEditorFile,
    activeFilePath,
    closedEditorFiles,
    editorSource,
    editorFiles,
    examples,
    groupedExamples,
    isDirty,
    isResultStale,
    loadError,
    lessonLoading,
    openEditorFiles,
    runResult,
    runState,
    saveState,
    selectedExample,
    selectedExampleId,
    loadExamples,
    closeFile,
    createFile,
    openFile,
    restoreDefault,
    runCurrentCode,
    saveCurrentCode,
    selectFile,
    selectExample
  };
});
