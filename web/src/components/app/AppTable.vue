<template>
  <ElTable
    :data="data"
    :border="border"
    :height="height"
    class="app-table"
    empty-text="暂无数据"
  >
    <slot />
  </ElTable>
</template>

<script setup lang="ts">
withDefaults(defineProps<{
  data: Record<string, unknown>[];
  border?: boolean;
  height?: string | number;
}>(), {
  border: false,
  height: undefined
});
</script>

<style scoped>
.app-table {
  --el-table-bg-color: var(--cy-panel);
  --el-table-tr-bg-color: var(--cy-panel);
  --el-table-header-bg-color: var(--cy-panel-strong);
  --el-table-border-color: var(--cy-line-soft);
  overflow: hidden;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
}
</style>
