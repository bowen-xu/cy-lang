<template>
  <div class="app-search-form">
    <ElInput
      :model-value="modelValue"
      :prefix-icon="Search"
      clearable
      :placeholder="placeholder"
      @update:model-value="$emit('update:modelValue', String($event))"
    />
    <slot />
  </div>
</template>

<script setup lang="ts">
import { Search } from '@element-plus/icons-vue';

withDefaults(defineProps<{
  modelValue: string;
  placeholder?: string;
}>(), {
  placeholder: '搜索'
});

defineEmits<{
  'update:modelValue': [value: string];
}>();
</script>

<style scoped>
.app-search-form {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
}
</style>
