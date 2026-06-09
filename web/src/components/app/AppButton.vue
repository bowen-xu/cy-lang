<template>
  <ElButton
    :type="type"
    :plain="plain"
    :loading="loading"
    :disabled="disabled"
    :size="size"
    class="app-button"
    @click="$emit('click')"
  >
    <ElIcon v-if="icon" class="app-button__icon">
      <component :is="icon" />
    </ElIcon>
    <slot />
  </ElButton>
</template>

<script setup lang="ts">
import type { Component } from 'vue';

withDefaults(defineProps<{
  type?: 'primary' | 'success' | 'warning' | 'danger' | 'info' | '';
  plain?: boolean;
  loading?: boolean;
  disabled?: boolean;
  size?: 'large' | 'default' | 'small';
  icon?: Component;
}>(), {
  type: '',
  plain: false,
  loading: false,
  disabled: false,
  size: 'default',
  icon: undefined
});

defineEmits<{
  click: [];
}>();
</script>

<style scoped>
.app-button {
  border-radius: 6px;
  font-weight: 700;
}

.app-button__icon {
  margin-right: 6px;
}
</style>
