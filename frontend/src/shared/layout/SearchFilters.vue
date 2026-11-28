<script setup lang="ts">
defineEmits<{ submit: [event: Event] }>()
</script>

<template>
  <ElForm class="search-filters" label-position="top" role="search" @submit.prevent="$emit('submit', $event)">
    <slot />
  </ElForm>
</template>

<style scoped>
.search-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 16px;
  min-width: 0;
  margin-bottom: 20px;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}
.search-filters :deep(.el-form-item) { flex: 1 1 200px; min-width: 0; max-width: 100%; margin: 0; }
.search-filters :deep(.el-form-item:has(.el-date-editor--daterange)) { flex-basis: 300px; }
.search-filters :deep(.el-form-item__label) { display: none; }
.search-filters :deep(.el-form-item__content) { min-width: 0; gap: 8px; }
.search-filters :deep(.el-input),
.search-filters :deep(.el-select),
.search-filters :deep(.el-date-editor) { width: 100%; min-width: 0; max-width: 100%; }
.search-filters :deep(.el-input__wrapper),
.search-filters :deep(.el-select__wrapper),
.search-filters :deep(.el-range-editor) { min-height: max(40px, var(--el-component-size)); border-radius: 8px; }
.search-filters :deep(.el-range-input) { min-width: 0; }
.search-filters :deep(.search-actions) { display: flex; flex: 0 1 auto; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 0 auto; }
.search-filters :deep(.el-button) { min-height: 40px; margin: 0; }
@media (max-width: 600px) {
  .search-filters { gap: 12px; }
  .search-filters :deep(.el-form-item), .search-filters :deep(.el-form-item:has(.el-date-editor--daterange)) { flex-basis: 100%; width: 100%; }
  .search-filters :deep(.search-actions) { flex: 1 1 100%; margin-left: 0; }
  .search-filters :deep(.el-button) { min-height: 44px; }
}
</style>
