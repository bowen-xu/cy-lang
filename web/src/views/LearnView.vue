<template>
  <div
    :class="['learn-view', outputExpanded && 'learn-view--output-expanded']"
    :style="{ '--learn-header-offset': `${headerOffset}px` }"
  >
    <ElAlert
      v-if="store.loadError"
      class="learn-view__alert"
      :title="store.loadError"
      type="warning"
      show-icon
      :closable="false"
    />

    <section class="learn-view__layout" @pointerdown="collapseOutput">
      <AppLessonNav
        :groups="store.groupedExamples"
        :selected-id="store.selectedExampleId"
        @select="handleSelect"
      />

      <main v-if="store.lessonLoading && !store.selectedExample" class="learn-view__content">
        <div class="learn-view__loading">正在加载当前章节...</div>
      </main>

      <main v-if="store.selectedExample" class="learn-view__content">
        <article class="learn-view__lesson">
          <h2>{{ store.selectedExample.title }}</h2>
          <p v-if="store.selectedExample.summary" class="learn-view__summary">
            {{ store.selectedExample.summary }}
          </p>
          <AppMarkdown
            v-if="store.selectedExample.markdown"
            :source="store.selectedExample.markdown"
            :code-fence-highlights="store.selectedExample.codeFenceHighlights"
          />
          <section
            v-if="store.selectedExample.concepts.length > 0"
            class="learn-view__concepts"
            aria-label="本节要点"
          >
            <h3>本节要点</h3>
            <div v-for="concept in store.selectedExample.concepts" :key="concept">
              {{ concept }}
            </div>
          </section>
        </article>
      </main>

      <section v-if="store.selectedExample" class="learn-view__lab" aria-label="代码实验区">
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
            <div class="learn-view__actions">
              <AppButton
                type="primary"
                :loading="store.lessonLoading || store.runState === 'compiling' || store.runState === 'running'"
                :disabled="store.lessonLoading"
                circle
                aria-label="运行代码"
                title="运行代码"
                @click="runAndReveal"
              />
              <ElDropdown
                trigger="click"
                placement="bottom-end"
                :disabled="store.lessonLoading"
                @command="handleEditorCommand"
              >
                <button class="learn-view__more-button" type="button" aria-label="更多编辑器操作">
                  <ElIcon>
                    <MoreFilled />
                  </ElIcon>
                </button>
                <template #dropdown>
                  <ElDropdownMenu>
                    <ElDropdownItem command="restore">还原示例</ElDropdownItem>
                    <ElDropdownItem command="save">保存副本</ElDropdownItem>
                    <ElDropdownItem command="create">创建页面</ElDropdownItem>
                    <ElDropdownItem command="open" :disabled="store.closedEditorFiles.length === 0">打开页面</ElDropdownItem>
                    <ElDropdownItem
                      v-for="file in store.closedEditorFiles"
                      :key="file.path"
                      :command="`open:${file.path}`"
                    >
                      打开 {{ fileName(file.path) }}
                    </ElDropdownItem>
                  </ElDropdownMenu>
                </template>
              </ElDropdown>
            </div>
          </template>
        </AppCodeEditor>
      </section>
    </section>

    <section
      v-if="store.selectedExample"
      :class="['learn-view__output-dock', outputExpanded ? 'is-expanded' : 'is-collapsed']"
      aria-label="运行输出面板"
      @pointerdown.stop
      @click="outputExpanded = true"
    >
      <AppRunOutput
        :state="store.runState"
        :result="store.runResult"
        :stale="store.isResultStale"
      />
    </section>

    <AppDialogForm
      v-model="saveDialogVisible"
      title="保存个人示例"
      confirm-text="保存副本"
      :confirm-loading="store.saveState === 'saving'"
      @cancel="saveDialogVisible = false"
      @confirm="submitSave"
    >
      <ElForm label-position="top" class="learn-view__save-form">
        <ElFormItem label="目标根目录">
          <ElInput model-value="web/user-code/" disabled />
        </ElFormItem>
        <ElFormItem label="细分路径">
          <ElInput v-model="saveForm.path" placeholder="basics/quick-start" />
        </ElFormItem>
        <ElFormItem label="文件名">
          <ElInput v-model="saveForm.filename" placeholder="hello.cy" />
        </ElFormItem>
      </ElForm>
      <ElAlert
        title="保存路径会被限制在 web/user-code 内，文件名必须使用 .cy 扩展名。"
        type="info"
        show-icon
        :closable="false"
      />
    </AppDialogForm>
  </div>
</template>

<script setup lang="ts">
import { MoreFilled } from '@element-plus/icons-vue';
import { ElMessageBox } from 'element-plus';
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import AppButton from '@/components/app/AppButton.vue';
import AppCodeEditor from '@/components/app/AppCodeEditor.vue';
import AppDialogForm from '@/components/app/AppDialogForm.vue';
import AppLessonNav from '@/components/app/AppLessonNav.vue';
import AppMarkdown from '@/components/app/AppMarkdown.vue';
import AppRunOutput from '@/components/app/AppRunOutput.vue';
import { useLearnStore } from '@/stores/learn';

const route = useRoute();
const router = useRouter();
const store = useLearnStore();
const saveDialogVisible = ref(false);
const outputExpanded = ref(false);
const headerOffset = ref(72);
const saveForm = reactive({
  path: 'basics/quick-start',
  filename: 'hello.cy'
});
const activeEditorFilename = computed(() => {
  return store.activeEditorFile ? `web/examples/${store.activeEditorFile.path}` : 'web/examples/snippet.cy';
});

onMounted(async () => {
  updateHeaderOffset();
  window.addEventListener('resize', updateHeaderOffset);
  await store.loadExamples();
  const routeExampleId = normalizedRouteExampleId();
  if (routeExampleId) {
    await store.selectExample(routeExampleId);
  } else if (!store.selectedExample && store.examples.length > 0) {
    await store.selectExample(store.examples[0].id);
  }
});

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateHeaderOffset);
});

watch(() => route.params.exampleId, () => {
  const nextId = normalizedRouteExampleId();
  if (nextId) {
    void store.selectExample(nextId);
    outputExpanded.value = false;
    return;
  }
  if (!store.selectedExample && store.examples.length > 0) {
    void store.selectExample(store.examples[0].id);
  }
});

watch(() => store.runState, (state) => {
  if (state !== 'idle') {
    outputExpanded.value = true;
  }
});

async function handleSelect(id: string): Promise<void> {
  outputExpanded.value = false;
  await router.push({ name: 'learn', params: { exampleId: id } });
  await nextTick();
  window.scrollTo({ top: 0, behavior: 'auto' });
}

function collapseOutput(): void {
  outputExpanded.value = false;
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

function normalizedRouteExampleId(): string {
  const value = route.params.exampleId;
  if (Array.isArray(value)) {
    return value.filter(Boolean).join('/').trim();
  }
  return typeof value === 'string' ? value.trim() : '';
}

async function runAndReveal(): Promise<void> {
  outputExpanded.value = true;
  await store.runCurrentCode();
}

async function confirmRestore(): Promise<void> {
  if (store.isDirty) {
    await ElMessageBox.confirm('还原示例会替换当前编辑器内容，未保存的修改将不会保留。', '还原示例代码', {
      confirmButtonText: '还原示例',
      cancelButtonText: '取消',
      type: 'warning'
    });
  }
  store.restoreDefault();
}

function openSaveDialog(): void {
  const activeFile = store.activeEditorFile;
  if (!activeFile) {
    return;
  }

  const pathParts = activeFile.path.split('/');
  saveForm.filename = pathParts.pop() ?? 'snippet.cy';
  saveForm.path = pathParts.join('/');
  saveDialogVisible.value = true;
}

async function handleEditorCommand(command: string | number | object): Promise<void> {
  const value = String(command);
  if (value === 'restore') {
    await confirmRestore();
    return;
  }
  if (value === 'save') {
    openSaveDialog();
    return;
  }
  if (value === 'create') {
    store.createFile();
    return;
  }
  if (value === 'open') {
    const file = store.closedEditorFiles[0];
    if (file) {
      store.openFile(file.path);
    }
    return;
  }
  if (value.startsWith('open:')) {
    store.openFile(value.slice('open:'.length));
  }
}

function fileName(path: string): string {
  return path.split('/').filter(Boolean).pop() ?? path;
}

async function submitSave(): Promise<void> {
  const result = await store.saveCurrentCode(saveForm.path, saveForm.filename);
  if (result) {
    saveDialogVisible.value = false;
  }
}
</script>

<style scoped>
:global(.app-shell__main:has(.learn-view)) {
  padding-bottom: 0;
}

:global(.app-shell:has(.learn-view) .app-shell__header) {
  position: sticky;
  top: 0;
}

.learn-view {
  --learn-output-collapsed-height: 32px;
  --learn-output-bottom-gap: 12px;
  --learn-output-editor-gap: 10px;
  width: 100%;
  min-height: calc(100svh - var(--learn-header-offset, 72px));
  padding: 10px 0 120px;
}

.learn-view__alert {
  margin: 0 16px 14px;
}

.learn-view__layout {
  display: grid;
  grid-template-columns: 15vw 45vw;
  align-items: start;
  width: 60vw;
  min-height: calc(100svh - var(--learn-header-offset, 72px) - 10px);
}

.learn-view__content {
  min-width: 0;
  padding: 18px 20px 0 18px;
  border-left: 1px solid var(--cy-line-soft);
}

.learn-view__loading {
  margin: 24px 0;
  padding: 14px 16px;
  color: var(--cy-muted);
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.035);
  font-size: 14px;
}

.learn-view__lesson {
  min-width: 0;
  padding: 0 0 140px;
}

.learn-view__lesson h2 {
  margin: 0 0 12px;
  font-size: clamp(28px, 3vw, 42px);
  letter-spacing: 0;
  line-height: 1.08;
}

.learn-view__summary {
  margin: 0;
  margin-bottom: 20px;
  color: var(--cy-muted);
  line-height: 1.72;
}

.learn-view__concepts {
  display: grid;
  gap: 8px;
  margin-top: 18px;
}

.learn-view__concepts h3 {
  margin: 0 0 2px;
  color: var(--cy-text);
  font-size: 15px;
}

.learn-view__concepts div {
  padding: 10px 12px;
  color: var(--cy-muted);
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
}

.learn-view__lab {
  position: fixed;
  z-index: 10;
  top: calc(var(--learn-header-offset, 72px) + 10px);
  right: 0;
  bottom: calc(
    var(--learn-output-bottom-gap) +
    var(--learn-output-collapsed-height) +
    var(--learn-output-editor-gap)
  );
  width: 40vw;
  padding: 0 16px 0 14px;
  background: linear-gradient(90deg, rgba(8, 13, 18, 0.72), var(--cy-bg) 18px);
}

.learn-view__lab :deep(.code-editor) {
  display: flex;
  flex-direction: column;
  height: 100%;
  max-height: none;
}

.learn-view__lab :deep(.code-editor__body) {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.learn-view__actions {
  display: flex;
  align-items: center;
  gap: 6px;
  justify-content: flex-end;
}

.learn-view__more-button {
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

.learn-view__more-button:hover {
  color: var(--cy-text);
  border-color: rgba(50, 211, 182, 0.36);
  background: rgba(50, 211, 182, 0.08);
}

.learn-view__more-button .el-icon {
  transform: rotate(90deg);
}

.learn-view__save-form {
  margin-bottom: 14px;
}

.learn-view__output-dock {
  position: fixed;
  z-index: 30;
  right: 16px;
  bottom: var(--learn-output-bottom-gap);
  left: 16px;
  transition:
    transform 0.22s ease,
    opacity 0.22s ease;
}

.learn-view__output-dock.is-collapsed {
  transform: translateY(calc(100% - 32px));
  opacity: 0.96;
  cursor: pointer;
}

.learn-view__output-dock.is-expanded {
  transform: translateY(0);
}

.learn-view__output-dock :deep(.run-output) {
  max-height: min(38svh, 300px);
  overflow: hidden;
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.36);
}

.learn-view__output-dock :deep(.run-output__body) {
  max-height: calc(min(38svh, 300px) - 36px);
  overflow: auto;
}

.learn-view__output-dock.is-collapsed :deep(.run-output__body) {
  display: none;
}

@media (max-width: 720px) {
  .learn-view {
    --learn-output-bottom-gap: 10px;
  }

  .learn-view__output-dock {
    right: 10px;
    left: 10px;
  }
}
</style>
