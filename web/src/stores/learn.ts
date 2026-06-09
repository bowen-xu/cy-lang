import { ElMessage } from 'element-plus';
import { defineStore } from 'pinia';
import { computed, ref } from 'vue';

import { fetchExamples, runCyCode, saveUserCode } from '@/api/learn';
import type { LessonExample, RunResult, RunState, SaveState } from '@/types/learn';
import { loadFallbackExamples } from '@/utils/fallbackExamples';

export const useLearnStore = defineStore('learn', () => {
  const examples = ref<LessonExample[]>([]);
  const selectedExampleId = ref<string>('');
  const editorSource = ref<string>('');
  const runState = ref<RunState>('idle');
  const saveState = ref<SaveState>('idle');
  const runResult = ref<RunResult | null>(null);
  const loadError = ref<string>('');
  const resultSourceSnapshot = ref<string>('');

  const selectedExample = computed(() => {
    return examples.value.find((item) => item.id === selectedExampleId.value) ?? examples.value[0] ?? null;
  });

  const isDirty = computed(() => {
    return selectedExample.value ? editorSource.value !== selectedExample.value.defaultSource : false;
  });

  const groupedExamples = computed(() => {
    return examples.value.reduce<Record<string, LessonExample[]>>((groups, example) => {
      groups[example.section] ??= [];
      groups[example.section].push(example);
      return groups;
    }, {});
  });

  const isResultStale = computed(() => {
    return Boolean(runResult.value) && resultSourceSnapshot.value !== editorSource.value;
  });

  async function loadExamples(): Promise<void> {
    loadError.value = '';
    try {
      examples.value = await fetchExamples();
    } catch (error) {
      examples.value = loadFallbackExamples();
      loadError.value = error instanceof Error ? error.message : '示例 API 不可用，已使用构建期示例。';
    }

    if (!selectedExampleId.value && examples.value.length > 0) {
      selectExample(examples.value[0].id);
    }
  }

  function selectExample(exampleId: string): void {
    const nextExample = examples.value.find((item) => item.id === exampleId);
    if (!nextExample) {
      return;
    }

    selectedExampleId.value = nextExample.id;
    editorSource.value = nextExample.defaultSource;
    runState.value = 'idle';
    runResult.value = null;
    resultSourceSnapshot.value = '';
  }

  function restoreDefault(): void {
    if (!selectedExample.value) {
      return;
    }

    editorSource.value = selectedExample.value.defaultSource;
    ElMessage.success('已还原为示例代码');
  }

  async function runCurrentCode(): Promise<void> {
    if (!selectedExample.value) {
      return;
    }

    runState.value = 'compiling';
    runResult.value = null;

    try {
      const result = await runCyCode({
        source: editorSource.value,
        filename: selectedExample.value.path
      });
      runResult.value = result;
      resultSourceSnapshot.value = editorSource.value;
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
      resultSourceSnapshot.value = editorSource.value;
      runState.value = 'error';
    }
  }

  async function saveCurrentCode(path: string, filename: string): Promise<string | null> {
    if (!selectedExample.value) {
      return null;
    }

    saveState.value = 'saving';

    try {
      const result = await saveUserCode({
        path,
        filename,
        source: editorSource.value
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

  return {
    editorSource,
    examples,
    groupedExamples,
    isDirty,
    isResultStale,
    loadError,
    runResult,
    runState,
    saveState,
    selectedExample,
    selectedExampleId,
    loadExamples,
    restoreDefault,
    runCurrentCode,
    saveCurrentCode,
    selectExample
  };
});
