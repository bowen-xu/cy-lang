<template>
  <section class="source-panel">
    <button
      class="source-panel__trigger source-panel__hint"
      type="button"
      :aria-haspopup="'dialog'"
      :aria-controls="dialogId"
      :aria-label="`打开 ${reference.label} 源码`"
      data-hint="查看源码"
      @click="openModal"
    >
      <span class="source-panel__trigger-main">
        <span class="source-panel__label">{{ reference.label }}</span>
        <span class="source-panel__location cy-mono">
          {{ reference.path }}:{{ reference.startLine }}–{{ reference.endLine }}
        </span>
        <span class="source-panel__commit cy-mono">commit: {{ shortCommit }}</span>
      </span>
      <span class="source-panel__action" aria-hidden="true">
        <View />
      </span>
    </button>

    <Teleport to="body">
      <div v-if="open" class="source-modal" @click.self="closeModal">
        <section
          :id="dialogId"
          class="source-modal__dialog"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="`${dialogId}-title`"
        >
          <header class="source-modal__header">
            <div class="source-modal__identity">
              <strong :id="`${dialogId}-title`">{{ reference.label }}</strong>
              <code>{{ reference.path }}:{{ reference.startLine }}–{{ reference.endLine }}</code>
              <code>commit: {{ shortCommit }}</code>
            </div>
            <div class="source-modal__actions">
              <button
                class="source-modal__icon source-panel__hint"
                type="button"
                :aria-label="copied ? '引用已复制' : '复制源码引用'"
                :data-hint="copied ? '已复制' : '复制引用'"
                @click="copyReference"
              >
                <Check v-if="copied" />
                <CopyDocument v-else />
              </button>
              <a
                class="source-modal__icon source-panel__hint"
                :href="githubUrl"
                target="_blank"
                rel="noreferrer"
                aria-label="在 GitHub 查看源码"
                data-hint="在 GitHub 查看"
              >
                <TopRight />
              </a>
              <button
                class="source-modal__icon source-panel__hint"
                type="button"
                aria-label="关闭源码浮窗"
                data-hint="关闭"
                @click="closeModal"
              >
                <Close />
              </button>
            </div>
          </header>

          <div v-if="loading" class="source-modal__state">正在读取源码…</div>
          <div v-else-if="error" class="source-modal__state source-modal__state--error">
            {{ error }}
            <button type="button" @click="loadSnippet">重试</button>
          </div>
          <div v-else ref="editorHost" class="source-modal__editor" />
        </section>
      </div>
    </Teleport>
  </section>
</template>

<script setup lang="ts">
import { Check, Close, CopyDocument, TopRight, View } from '@element-plus/icons-vue';
import * as monaco from 'monaco-editor';
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution';
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';

import { loadSourceSnippet } from '@/api/compilerGuide';
import { CY_THEME_ID, registerCyLanguage } from '@/editor/registerCyLanguage';
import type { SourceReference, SourceSnippetResponse } from '@/types/compilerGuide';

const props = defineProps<{
  reference: SourceReference;
  repositoryUrl: string;
}>();

const open = ref(false);
const loading = ref(false);
const error = ref('');
const copied = ref(false);
const snippet = ref<SourceSnippetResponse | null>(null);
const editorHost = ref<HTMLElement | null>(null);
let editor: monaco.editor.IStandaloneCodeEditor | null = null;
let model: monaco.editor.ITextModel | null = null;

const dialogId = computed(() => `source-dialog-${props.reference.id}`);
const shortCommit = computed(() => props.reference.commit.slice(0, 12));
const githubUrl = computed(() => (
  `${props.repositoryUrl}/blob/${props.reference.commit}/${props.reference.path}`
  + `#L${props.reference.startLine}-L${props.reference.endLine}`
));

onMounted(() => {
  window.addEventListener('keydown', handleKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown);
  disposeEditor();
});

async function openModal(): Promise<void> {
  open.value = true;
  await nextTick();
  if (!snippet.value && !loading.value) {
    await loadSnippet();
    return;
  }
  mountEditor();
}

function closeModal(): void {
  open.value = false;
  disposeEditor();
}

async function loadSnippet(): Promise<void> {
  loading.value = true;
  error.value = '';
  try {
    snippet.value = await loadSourceSnippet(props.reference);
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '源码片段加载失败';
  } finally {
    loading.value = false;
  }
  if (snippet.value && open.value) {
    await nextTick();
    mountEditor();
  }
}

function mountEditor(): void {
  if (!open.value || !editorHost.value || !snippet.value || editor) {
    return;
  }
  registerCyLanguage();
  model = monaco.editor.createModel(snippet.value.source, 'python');
  editor = monaco.editor.create(editorHost.value, {
    model,
    theme: CY_THEME_ID,
    readOnly: true,
    domReadOnly: true,
    automaticLayout: true,
    minimap: { enabled: false },
    fontFamily: '"SFMono-Regular", "JetBrains Mono", "Cascadia Code", Consolas, monospace',
    fontSize: 13,
    lineHeight: 22,
    lineNumbers: (lineNumber) => String(props.reference.startLine + lineNumber - 1),
    lineNumbersMinChars: 4,
    folding: false,
    glyphMargin: false,
    renderLineHighlight: 'none',
    scrollBeyondLastLine: false,
    wordWrap: 'off',
    overviewRulerBorder: false,
    overviewRulerLanes: 0,
    scrollbar: {
      verticalScrollbarSize: 10,
      horizontalScrollbarSize: 10
    }
  });
}

function disposeEditor(): void {
  editor?.dispose();
  model?.dispose();
  editor = null;
  model = null;
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && open.value) {
    closeModal();
  }
}

async function copyReference(): Promise<void> {
  const value = `${props.reference.commit}:${props.reference.path}`
    + `#L${props.reference.startLine}-L${props.reference.endLine}`;
  await navigator.clipboard.writeText(value);
  copied.value = true;
  window.setTimeout(() => {
    copied.value = false;
  }, 1600);
}
</script>

<style scoped>
.source-panel {
  position: relative;
  overflow: visible;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(7, 12, 17, 0.72);
}

.source-panel + .source-panel {
  margin-top: 10px;
}

.source-panel__trigger {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  width: 100%;
  padding: 14px 16px;
  color: var(--cy-text);
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.source-panel__trigger:hover,
.source-panel__trigger:focus-visible {
  background: rgba(50, 211, 182, 0.045);
}

.source-panel__trigger-main,
.source-panel__label,
.source-panel__location,
.source-panel__commit {
  display: block;
}

.source-panel__trigger-main {
  flex: 1;
  min-width: 0;
}

.source-panel__label {
  margin-bottom: 4px;
  font-size: 14px;
  font-weight: 750;
}

.source-panel__location {
  max-width: 100%;
  overflow-wrap: anywhere;
  color: var(--cy-subtle);
  font-size: 12px;
  white-space: normal;
  word-break: break-word;
}

.source-panel__commit {
  margin-top: 3px;
  color: #586979;
  font-size: 10px;
}

.source-panel__action {
  position: relative;
  flex: none;
  width: 18px;
  height: 18px;
  color: var(--cy-accent);
}

.source-panel__action svg {
  width: 17px;
  height: 17px;
}

.source-panel__hint::after {
  position: absolute;
  z-index: 30;
  right: 0;
  bottom: calc(100% + 7px);
  width: max-content;
  max-width: 180px;
  padding: 5px 7px;
  color: #dce7ef;
  border: 1px solid var(--cy-line);
  border-radius: 4px;
  background: #17222c;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.3);
  content: attr(data-hint);
  font-size: 10px;
  line-height: 1;
  opacity: 0;
  pointer-events: none;
  transform: translateY(3px);
  transition: opacity 120ms ease, transform 120ms ease;
}

.source-panel__hint:hover::after,
.source-panel__hint:focus-visible::after {
  opacity: 1;
  transform: translateY(0);
}

.source-modal {
  position: fixed;
  z-index: 100;
  inset: 0;
  display: grid;
  place-items: center;
  padding: 28px;
  background: rgba(3, 7, 10, 0.78);
  backdrop-filter: blur(5px);
}

.source-modal__dialog {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  width: min(1120px, calc(100vw - 56px));
  height: min(760px, calc(100vh - 56px));
  overflow: hidden;
  border: 1px solid rgba(50, 211, 182, 0.38);
  border-radius: 10px;
  background: #080e14;
  box-shadow: 0 28px 90px rgba(0, 0, 0, 0.58);
}

.source-modal__header {
  position: relative;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  min-height: 66px;
  padding: 10px 14px 10px 18px;
  border-bottom: 1px solid var(--cy-line-soft);
  background: #101923;
}

.source-modal__identity {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
  overflow: hidden;
}

.source-modal__identity strong,
.source-modal__identity code {
  flex: none;
  white-space: nowrap;
}

.source-modal__identity strong {
  font-size: 14px;
}

.source-modal__identity code {
  min-width: 0;
  overflow: hidden;
  color: var(--cy-subtle);
  font-size: 10px;
  text-overflow: ellipsis;
}

.source-modal__identity code + code {
  color: #586979;
}

.source-modal__actions {
  display: flex;
  align-items: center;
  gap: 7px;
  flex: none;
}

.source-modal__icon {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  color: var(--cy-accent);
  border: 1px solid transparent;
  border-radius: 5px;
  background: transparent;
  cursor: pointer;
}

.source-modal__icon:hover,
.source-modal__icon:focus-visible {
  border-color: rgba(50, 211, 182, 0.3);
  background: rgba(50, 211, 182, 0.08);
}

.source-modal__icon svg {
  width: 16px;
  height: 16px;
}

.source-modal__icon.source-panel__hint::after {
  top: calc(100% + 7px);
  bottom: auto;
}

.source-modal__editor {
  min-width: 0;
  min-height: 0;
}

.source-modal__state {
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--cy-muted);
  font-size: 13px;
}

.source-modal__state--error {
  color: var(--cy-error);
}

.source-modal__state button {
  margin-left: 10px;
  padding: 0;
  color: var(--cy-accent);
  border: 0;
  background: transparent;
  cursor: pointer;
}

@media (max-width: 720px) {
  .source-modal {
    padding: 12px;
  }

  .source-modal__dialog {
    width: calc(100vw - 24px);
    height: calc(100vh - 24px);
  }
}
</style>
