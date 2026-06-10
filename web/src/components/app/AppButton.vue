<template>
  <ElButton
    :type="type"
    :plain="plain"
    :loading="!circle && loading"
    :disabled="disabled"
    :size="size"
    :circle="circle"
    :aria-label="ariaLabel"
    :class="['app-button', circle && 'app-button--icon-only', circle && loading && 'is-loading']"
    @click="handleClick"
  >
    <template v-if="circle">
      <span v-if="loading" class="app-button__spinner" aria-hidden="true" />
      <span v-else class="app-button__play" aria-hidden="true" />
    </template>
    <template v-else>
      <ElIcon v-if="icon && !loading" class="app-button__icon">
        <component :is="icon" />
      </ElIcon>
      <slot />
    </template>
  </ElButton>
</template>

<script setup lang="ts">
import type { Component } from 'vue';

const props = withDefaults(defineProps<{
  type?: 'primary' | 'success' | 'warning' | 'danger' | 'info' | '';
  plain?: boolean;
  loading?: boolean;
  disabled?: boolean;
  size?: 'large' | 'default' | 'small';
  icon?: Component;
  circle?: boolean;
  ariaLabel?: string;
}>(), {
  type: '',
  plain: false,
  loading: false,
  disabled: false,
  size: 'default',
  icon: undefined,
  circle: false,
  ariaLabel: undefined
});

const emit = defineEmits<{
  click: [];
}>();

function handleClick(): void {
  if (props.disabled || props.loading) {
    return;
  }
  emit('click');
}
</script>

<style scoped>
.app-button {
  border-radius: 6px;
  font-weight: 700;
}

.app-button__icon {
  margin-right: 6px;
}

.app-button--icon-only .app-button__icon {
  margin-right: 0;
}

.app-button--icon-only {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
}

.app-button--icon-only :deep(.el-icon) {
  margin: 0;
}

.app-button--icon-only :deep(> span) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.app-button__play {
  display: block;
  width: 0;
  height: 0;
  margin-left: 2px;
  border-top: 6px solid transparent;
  border-bottom: 6px solid transparent;
  border-left: 9px solid currentColor;
}

.app-button__spinner {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 16px;
  height: 16px;
  margin: -8px 0 0 -8px;
  border: 2px solid rgba(255, 255, 255, 0.42);
  border-top-color: currentColor;
  border-radius: 999px;
  animation: app-button-spin 0.8s linear infinite;
}

@keyframes app-button-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
