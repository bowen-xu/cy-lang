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

    <section v-loading="loading" class="learn-view__layout" @pointerdown="collapseOutput">
      <AppLessonNav
        :groups="store.groupedExamples"
        :selected-id="store.selectedExampleId"
        @select="handleSelect"
      />

      <main v-if="store.selectedExample" class="learn-view__content">
        <article class="learn-view__lesson">
          <div class="learn-view__lesson-meta">
            <ElTag effect="dark">{{ store.selectedExample.guideSection }}</ElTag>
            <span>{{ store.selectedExample.path }}</span>
          </div>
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
          <div class="learn-view__callout">
            示例文件：<code>web/examples/{{ store.selectedExample.path }}</code>。你可以修改右侧代码并运行；
            “还原示例”只恢复当前编辑器内容，不会改动已经保存到 <code>web/user-code</code> 的个人代码。
          </div>
        </article>
      </main>

      <section v-if="store.selectedExample" class="learn-view__lab" aria-label="代码实验区">
        <AppCodeEditor
          :key="store.selectedExample.id"
          v-model="store.editorSource"
          :filename="`web/examples/${store.selectedExample.path}`"
          :dirty="store.isDirty"
        >
          <template #actions>
            <div class="learn-view__actions">
              <AppButton :icon="RefreshLeft" @click="confirmRestore">还原示例</AppButton>
              <AppButton :icon="FolderChecked" @click="openSaveDialog">保存副本</AppButton>
              <AppButton
                type="primary"
                :icon="VideoPlay"
                :loading="store.runState === 'compiling' || store.runState === 'running'"
                @click="runAndReveal"
              >
                运行代码
              </AppButton>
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
import { FolderChecked, RefreshLeft, VideoPlay } from '@element-plus/icons-vue';
import { ElMessageBox } from 'element-plus';
import { nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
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
const loading = ref(false);
const saveDialogVisible = ref(false);
const outputExpanded = ref(false);
const headerOffset = ref(72);
const saveForm = reactive({
  path: 'basics/quick-start',
  filename: 'hello.cy'
});

onMounted(async () => {
  updateHeaderOffset();
  window.addEventListener('resize', updateHeaderOffset);
  loading.value = true;
  await store.loadExamples();
  const routeExampleId = route.params.exampleId;
  if (typeof routeExampleId === 'string') {
    store.selectExample(routeExampleId);
  }
  loading.value = false;
});

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateHeaderOffset);
});

watch(() => route.params.exampleId, (nextId) => {
  if (typeof nextId === 'string') {
    store.selectExample(nextId);
    outputExpanded.value = false;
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
  const example = store.selectedExample;
  if (!example) {
    return;
  }

  const pathParts = example.path.split('/');
  saveForm.filename = pathParts.pop() ?? 'snippet.cy';
  saveForm.path = pathParts.join('/');
  saveDialogVisible.value = true;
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
  padding: 0 20px 0 18px;
  border-left: 1px solid var(--cy-line-soft);
}

.learn-view__lesson {
  min-width: 0;
  padding: 0 0 140px;
}

.learn-view__lesson-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.learn-view__lesson-meta span {
  overflow: hidden;
  color: var(--cy-subtle);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.learn-view__lesson h2 {
  margin: 18px 0 12px;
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

.learn-view__callout {
  margin-top: 22px;
  padding: 14px 16px;
  color: #d8eee9;
  border: 1px solid rgba(50, 211, 182, 0.22);
  border-radius: 8px;
  background: rgba(50, 211, 182, 0.08);
  line-height: 1.62;
}

.learn-view__callout code {
  color: #d8eee9;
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
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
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
