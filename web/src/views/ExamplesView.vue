<template>
  <div class="examples-view page-section">
    <div class="examples-view__head">
      <div>
        <p class="cy-eyebrow">Examples</p>
        <h1>示例索引</h1>
        <p>`web/examples` 中的 `.cy` 文件会自动生成示例索引。每个示例都可以进入学习页编辑和运行。</p>
      </div>
      <AppSearchForm v-model="keyword" placeholder="搜索示例" />
    </div>

    <AppTable :data="filteredExamples">
      <ElTableColumn prop="title" label="示例" min-width="180" />
      <ElTableColumn prop="section" label="章节" width="140" />
      <ElTableColumn prop="path" label="文件" min-width="220" />
      <ElTableColumn prop="summary" label="说明" min-width="260" />
      <ElTableColumn label="操作" width="120" fixed="right">
        <template #default="{ row }">
          <AppButton size="small" type="primary" @click="router.push(`/learn/${row.id}`)">
            学习
          </AppButton>
        </template>
      </ElTableColumn>
    </AppTable>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';

import AppButton from '@/components/app/AppButton.vue';
import AppSearchForm from '@/components/app/AppSearchForm.vue';
import AppTable from '@/components/app/AppTable.vue';
import { useLearnStore } from '@/stores/learn';

const router = useRouter();
const store = useLearnStore();
const keyword = ref('');

onMounted(async () => {
  if (store.examples.length === 0) {
    await store.loadExamples();
  }
});

const filteredExamples = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  if (!query) {
    return store.examples;
  }

  return store.examples.filter((item) => {
    return [item.title, item.section, item.path, item.summary].some((text) => text.toLowerCase().includes(query));
  });
});
</script>

<style scoped>
.examples-view {
  padding-top: 38px;
}

.examples-view__head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(260px, 360px);
  gap: 24px;
  align-items: end;
  margin-bottom: 20px;
}

.examples-view__head h1 {
  margin: 0;
  font-size: clamp(32px, 5vw, 58px);
  letter-spacing: 0;
}

.examples-view__head p {
  max-width: 740px;
  margin: 12px 0 0;
  color: var(--cy-muted);
  line-height: 1.7;
}

@media (max-width: 780px) {
  .examples-view__head {
    grid-template-columns: 1fr;
  }
}
</style>
