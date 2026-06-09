<template>
  <section class="code-editor">
    <div class="code-editor__header">
      <div>
        <strong>{{ filename }}</strong>
        <span>{{ dirty ? '存在未保存修改' : '当前为示例原始内容' }}</span>
      </div>
      <slot name="actions" />
    </div>
    <div class="code-editor__body">
      <div class="code-editor__lines" aria-hidden="true">
        <span v-for="line in lineCount" :key="line">{{ line }}</span>
      </div>
      <textarea
        :value="modelValue"
        class="code-editor__input cy-mono"
        spellcheck="false"
        aria-label="Cy 代码编辑器"
        @input="emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = defineProps<{
  modelValue: string;
  filename: string;
  dirty?: boolean;
}>();

const emit = defineEmits<{
  'update:modelValue': [value: string];
}>();

const lineCount = computed(() => Math.max(props.modelValue.split('\n').length, 8));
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
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  min-height: 430px;
}

.code-editor__lines {
  padding: 14px 0;
  border-right: 1px solid var(--cy-line-soft);
  color: var(--cy-subtle);
  font-family: "SFMono-Regular", Consolas, monospace;
  font-size: 13px;
  line-height: 1.65;
  text-align: right;
  user-select: none;
}

.code-editor__lines span {
  display: block;
  padding-right: 12px;
}

.code-editor__input {
  width: 100%;
  min-height: 430px;
  padding: 18px 20px;
  resize: vertical;
  color: #e6edf3;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 14px;
  line-height: 1.7;
  tab-size: 4;
}

@media (max-width: 760px) {
  .code-editor__header {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
