<template>
  <ElDialog
    :model-value="modelValue"
    :title="title"
    width="min(520px, calc(100vw - 28px))"
    class="app-dialog-form"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <slot />
    <template #footer>
      <div class="app-dialog-form__footer">
        <AppButton @click="$emit('cancel')">取消</AppButton>
        <AppButton type="primary" :loading="confirmLoading" @click="$emit('confirm')">
          {{ confirmText }}
        </AppButton>
      </div>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
import AppButton from './AppButton.vue';

withDefaults(defineProps<{
  modelValue: boolean;
  title: string;
  confirmText?: string;
  confirmLoading?: boolean;
}>(), {
  confirmText: '确认',
  confirmLoading: false
});

defineEmits<{
  'update:modelValue': [value: boolean];
  cancel: [];
  confirm: [];
}>();
</script>

<style scoped>
.app-dialog-form__footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
</style>
