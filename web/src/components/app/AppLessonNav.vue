<template>
  <aside class="lesson-nav">
    <AppSearchForm v-model="keyword" placeholder="搜索章节或示例" />
    <div class="lesson-nav__list">
      <div v-for="[section, items] in filteredGroups" :key="section" class="lesson-nav__section">
        <p>{{ section }}</p>
        <button
          v-for="item in items"
          :key="item.id"
          :class="['lesson-nav__item', item.id === selectedId && 'is-active']"
          type="button"
          @click="$emit('select', item.id)"
        >
          <span>{{ item.title }}</span>
          <small>{{ item.path }}</small>
        </button>
      </div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';

import AppSearchForm from './AppSearchForm.vue';
import type { LessonExample } from '@/types/learn';

const props = defineProps<{
  groups: Record<string, LessonExample[]>;
  selectedId: string;
}>();

defineEmits<{
  select: [id: string];
}>();

const keyword = ref('');

const filteredGroups = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return Object.entries(props.groups)
    .map(([section, items]) => [
      section,
      query
        ? items.filter((item) => {
          return [item.title, item.summary, item.path, item.guideSection].some((text) => {
            return text.toLowerCase().includes(query);
          });
        })
        : items
    ] as [string, LessonExample[]])
    .filter(([, items]) => items.length > 0);
});
</script>

<style scoped>
.lesson-nav {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 0 14px 140px 16px;
  border-right: 1px solid var(--cy-line-soft);
  background: transparent;
}

.lesson-nav__list {
  margin-top: 14px;
}

.lesson-nav__section {
  margin-top: 20px;
}

.lesson-nav__section p {
  margin: 0 0 10px;
  color: var(--cy-subtle);
  font-size: 12px;
  font-weight: 800;
}

.lesson-nav__item {
  display: block;
  width: 100%;
  margin: 0 0 8px;
  padding: 12px 13px;
  text-align: left;
  color: var(--cy-muted);
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
}

.lesson-nav__item:hover,
.lesson-nav__item.is-active {
  color: var(--cy-text);
  border-color: rgba(50, 211, 182, 0.35);
  background: rgba(50, 211, 182, 0.08);
}

.lesson-nav__item span,
.lesson-nav__item small {
  display: block;
}

.lesson-nav__item span {
  font-size: 14px;
  font-weight: 800;
  line-height: 1.35;
}

.lesson-nav__item small {
  margin-top: 4px;
  overflow: hidden;
  color: var(--cy-subtle);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

</style>
