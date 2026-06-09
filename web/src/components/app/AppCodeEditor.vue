<template>
  <section class="code-editor" :style="codeThemeVariables">
    <div class="code-editor__header">
      <div>
        <strong>{{ filename }}</strong>
        <span>{{ dirty ? '存在未保存修改' : '当前为示例原始内容' }}</span>
      </div>
      <slot name="actions" />
    </div>
    <div ref="editorHost" class="code-editor__body" />
  </section>
</template>

<script setup lang="ts">
import * as monaco from 'monaco-editor';
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { fetchCyHighlight } from '@/api/learn';
import { codeThemeCssVariables } from '@/editor/cyCodeTheme';
import { CY_LANGUAGE_ID, CY_THEME_ID, registerCyLanguage } from '@/editor/registerCyLanguage';
import type { HighlightResult, HighlightToken } from '@/types/learn';

const props = defineProps<{
  modelValue: string;
  filename: string;
  dirty?: boolean;
}>();

const emit = defineEmits<{
  'update:modelValue': [value: string];
}>();

const editorHost = ref<HTMLElement | null>(null);
const codeThemeVariables = codeThemeCssVariables();
let editor: monaco.editor.IStandaloneCodeEditor | null = null;
let model: monaco.editor.ITextModel | null = null;
let semanticDecorations: monaco.editor.IEditorDecorationsCollection | null = null;
let contentChangeDisposable: monaco.IDisposable | null = null;
let highlightTimer: number | undefined;
let highlightRequestId = 0;
let isApplyingExternalValue = false;

onMounted(async () => {
  registerCyLanguage();
  await nextTick();
  if (!editorHost.value) {
    return;
  }

  model = monaco.editor.createModel(props.modelValue, CY_LANGUAGE_ID);
  editor = monaco.editor.create(editorHost.value, {
    model,
    theme: CY_THEME_ID,
    automaticLayout: true,
    minimap: { enabled: false },
    fontFamily: '"SFMono-Regular", "JetBrains Mono", "Cascadia Code", Consolas, monospace',
    fontSize: 14,
    lineHeight: 24,
    tabSize: 4,
    insertSpaces: true,
    detectIndentation: false,
    wordWrap: 'on',
    scrollBeyondLastLine: false,
    renderWhitespace: 'selection',
    overviewRulerBorder: false,
    scrollbar: {
      verticalScrollbarSize: 10,
      horizontalScrollbarSize: 10
    }
  });
  semanticDecorations = editor.createDecorationsCollection();
  contentChangeDisposable = model.onDidChangeContent(() => {
    if (isApplyingExternalValue || !model) {
      return;
    }
    const nextValue = model.getValue();
    emit('update:modelValue', nextValue);
    scheduleHighlight(nextValue);
  });
  scheduleHighlight(props.modelValue, 0);
});

onBeforeUnmount(() => {
  window.clearTimeout(highlightTimer);
  contentChangeDisposable?.dispose();
  semanticDecorations?.clear();
  editor?.dispose();
  model?.dispose();
});

watch(() => props.modelValue, (nextValue) => {
  if (!model || nextValue === model.getValue()) {
    return;
  }

  isApplyingExternalValue = true;
  model.setValue(nextValue);
  isApplyingExternalValue = false;
  scheduleHighlight(nextValue);
});

watch(() => props.filename, () => {
  scheduleHighlight(model?.getValue() ?? props.modelValue, 0);
});

function scheduleHighlight(source: string, delay = 350): void {
  window.clearTimeout(highlightTimer);
  highlightTimer = window.setTimeout(() => {
    void requestHighlight(source);
  }, delay);
}

async function requestHighlight(source: string): Promise<void> {
  const requestId = ++highlightRequestId;
  try {
    const result = await fetchCyHighlight({
      source,
      filename: props.filename
    });
    if (requestId !== highlightRequestId) {
      return;
    }
    applySemanticHighlight(result);
  } catch {
    if (requestId === highlightRequestId) {
      semanticDecorations?.clear();
    }
  }
}

function applySemanticHighlight(result: HighlightResult): void {
  if (!semanticDecorations) {
    return;
  }

  const decorations = result.tokens.map((token) => {
    return {
      range: tokenToRange(token),
      options: {
        inlineClassName: semanticTokenClassName(token),
        hoverMessage: token.modifiers.includes('declaration')
          ? { value: `${token.type} declaration: \`${token.text}\`` }
          : { value: `${token.type}: \`${token.text}\`` }
      }
    } satisfies monaco.editor.IModelDeltaDecoration;
  });
  semanticDecorations.set(decorations);
}

function tokenToRange(token: HighlightToken): monaco.Range {
  const line = Math.max(1, token.line);
  const startColumn = token.column + 1;
  const endColumn = startColumn + Math.max(1, token.length);
  return new monaco.Range(line, startColumn, line, endColumn);
}

function semanticTokenClassName(token: HighlightToken): string {
  const modifier = token.modifiers.includes('declaration') ? ' is-declaration' : '';
  return `cy-semantic-token cy-semantic-token--${token.type}${modifier}`;
}
</script>

<style scoped>
.code-editor {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: var(--cy-code);
}

.code-editor__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  min-height: 66px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--cy-line-soft);
  background: var(--cy-code-soft);
}

.code-editor__header strong {
  display: block;
  max-width: 520px;
  overflow: hidden;
  color: var(--cy-text);
  font-size: 13px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.code-editor__header span {
  display: block;
  margin-top: 5px;
  color: var(--cy-subtle);
  font-size: 12px;
}

.code-editor__body {
  min-height: 430px;
}

:global(.cy-semantic-token--class) {
  color: var(--cy-code-class) !important;
}

:global(.cy-semantic-token--interface) {
  color: var(--cy-code-interface) !important;
}

:global(.cy-semantic-token--type),
:global(.cy-semantic-token--typeParameter) {
  color: var(--cy-code-type) !important;
}

:global(.cy-semantic-token--function) {
  color: var(--cy-code-function) !important;
}

:global(.cy-semantic-token--variable) {
  color: var(--cy-code-variable) !important;
}

:global(.cy-semantic-token.is-declaration) {
  font-weight: 700;
}

@media (max-width: 760px) {
  .code-editor__header {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
