<template>
  <section class="code-editor" :style="codeThemeVariables">
    <div class="code-editor__toolbar">
      <div class="code-editor__tabs" aria-label="打开的代码文件">
        <div
          v-for="file in files"
          :key="file.path"
          :class="['code-editor__tab', file.path === activePath && 'is-active', isFileDirty(file) && 'is-dirty']"
          role="tab"
          :aria-selected="file.path === activePath"
          tabindex="0"
          :title="file.path"
          @click="$emit('select-file', file.path)"
          @keydown.enter.prevent="$emit('select-file', file.path)"
          @keydown.space.prevent="$emit('select-file', file.path)"
        >
          <span class="code-editor__tab-name">{{ fileName(file.path) }}</span>
          <span v-if="duplicateFileNames.has(fileName(file.path))" class="code-editor__tab-context">
            {{ fileContext(file.path) }}
          </span>
          <button
            class="code-editor__tab-close"
            type="button"
            :aria-label="`关闭 ${file.path}`"
            @click.stop="$emit('close-file', file.path)"
          >
            <ElIcon>
              <Close />
            </ElIcon>
          </button>
        </div>
      </div>
      <div class="code-editor__actions">
        <slot name="actions" />
      </div>
    </div>
    <div ref="editorHost" class="code-editor__body" />
  </section>
</template>

<script setup lang="ts">
import { Close } from '@element-plus/icons-vue';
import * as monaco from 'monaco-editor';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { fetchCyHighlight } from '@/api/learn';
import { codeThemeCssVariables } from '@/editor/cyCodeTheme';
import { CY_LANGUAGE_ID, CY_THEME_ID, registerCyLanguage } from '@/editor/registerCyLanguage';
import type { HighlightResult, HighlightToken } from '@/types/learn';

interface EditorTabFile {
  path: string;
  source: string;
  defaultSource: string;
  isEntry?: boolean;
}

const props = defineProps<{
  modelValue: string;
  filename: string;
  files: EditorTabFile[];
  highlightFiles?: EditorTabFile[];
  activePath: string;
  dirty?: boolean;
}>();

const emit = defineEmits<{
  'update:modelValue': [value: string];
  'select-file': [path: string];
  'close-file': [path: string];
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

const duplicateFileNames = computed(() => {
  const counts = new Map<string, number>();
  for (const file of props.files) {
    const name = fileName(file.path);
    counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  return new Set([...counts.entries()].filter(([, count]) => count > 1).map(([name]) => name));
});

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
  semanticDecorations?.clear();
  editor?.setPosition({ lineNumber: 1, column: 1 });
  editor?.setScrollTop(0);
  editor?.setScrollLeft(0);
  scheduleHighlight(model?.getValue() ?? props.modelValue, 0);
});

function scheduleHighlight(source: string, delay = 350): void {
  window.clearTimeout(highlightTimer);
  const requestId = ++highlightRequestId;
  highlightTimer = window.setTimeout(() => {
    void requestHighlight(source, requestId);
  }, delay);
}

async function requestHighlight(source: string, requestId: number): Promise<void> {
  try {
    const result = await fetchCyHighlight({
      source,
      filename: props.filename,
      files: (props.highlightFiles ?? props.files).map((file) => ({
        path: file.path,
        source: file.path === props.activePath ? source : file.source,
        isEntry: file.isEntry
      }))
    });
    if (requestId !== highlightRequestId) {
      return;
    }
    applySemanticHighlight(result);
  } catch {
    // Keep the previous semantic layer on transient parser/API failures.
    // The local Monarch tokenizer still gives immediate lexical feedback while editing.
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

function fileName(path: string): string {
  return path.split('/').filter(Boolean).pop() ?? path;
}

function fileContext(path: string): string {
  const parts = path.split('/').filter(Boolean);
  if (parts.length <= 1) {
    return '';
  }
  return parts.slice(0, -1).join('/');
}

function isFileDirty(file: EditorTabFile): boolean {
  return file.source !== file.defaultSource;
}
</script>

<style scoped>
.code-editor {
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: var(--cy-code);
}

.code-editor__toolbar {
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  border-bottom: 1px solid var(--cy-line-soft);
  background: var(--cy-code-soft);
}

.code-editor__tabs {
  display: flex;
  flex: 1 1 auto;
  min-width: 0;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
}

.code-editor__tabs::-webkit-scrollbar {
  display: none;
}

.code-editor__tab {
  position: relative;
  display: inline-flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 7px;
  max-width: 220px;
  min-width: 112px;
  height: 38px;
  padding: 0 7px 0 12px;
  color: var(--cy-muted);
  border: 0;
  border-right: 1px solid rgba(148, 163, 184, 0.1);
  background: rgba(255, 255, 255, 0.015);
  font: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}

.code-editor__tab::before {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  height: 1px;
  background: transparent;
  content: '';
}

.code-editor__tab:hover {
  color: var(--cy-text);
  background: rgba(255, 255, 255, 0.04);
}

.code-editor__tab.is-active {
  color: var(--cy-text);
  background: var(--cy-code);
}

.code-editor__tab.is-active::before {
  background: var(--cy-accent);
}

.code-editor__tab.is-dirty .code-editor__tab-name::after {
  margin-left: 5px;
  color: var(--cy-accent);
  content: '•';
}

.code-editor__tab-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.code-editor__tab-context {
  overflow: hidden;
  max-width: 86px;
  color: var(--cy-subtle);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.code-editor__tab-close {
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
  width: 18px;
  height: 18px;
  padding: 0;
  color: var(--cy-subtle);
  border: 0;
  border-radius: 4px;
  background: transparent;
  cursor: pointer;
}

.code-editor__tab-close:hover {
  color: var(--cy-text);
  background: rgba(255, 255, 255, 0.08);
}

.code-editor__actions {
  display: flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 6px;
  padding: 4px 8px;
  border-left: 1px solid rgba(148, 163, 184, 0.1);
  background: rgba(255, 255, 255, 0.018);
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

:global(.cy-semantic-token--module) {
  color: var(--cy-code-module) !important;
}

:global(.cy-semantic-token--decorator) {
  color: var(--cy-code-decorator) !important;
}

:global(.cy-semantic-token--variable) {
  color: var(--cy-code-variable) !important;
}

@media (max-width: 760px) {
  .code-editor__toolbar {
    flex-direction: column;
  }

  .code-editor__actions {
    justify-content: flex-end;
    border-top: 1px solid rgba(148, 163, 184, 0.1);
    border-left: 0;
  }
}
</style>
