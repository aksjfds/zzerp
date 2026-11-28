<script setup lang="ts">
defineProps<{ embedded?: boolean; search?: string; searchPlaceholder?: string; searchLoading?: boolean; searchDisabled?: boolean; searchMaxlength?: number }>()
defineEmits<{ 'update:search': [value: string]; search: []; 'reset-search': [] }>()
</script>

<template>
  <section class="data-table-card" :class="{ 'is-embedded': embedded, 'card-motion': !embedded }">
    <header v-if="$slots.title || $slots.actions" class="data-table-card__header">
      <div class="data-table-card__heading"><h2 v-if="$slots.title"><slot name="title" /></h2><slot name="summary" /></div>
      <div v-if="$slots.actions" class="data-table-card__actions"><slot name="actions" /></div>
    </header>
    <slot name="before-filters" />
    <ElForm v-if="search !== undefined" class="data-table-card__filters" :disabled="searchDisabled" role="search" @submit.prevent>
      <ElInput :model-value="search" :placeholder="searchPlaceholder" :aria-label="searchPlaceholder || '搜索'" clearable :maxlength="searchMaxlength ?? 200" @update:model-value="$emit('update:search', $event)" />
      <slot name="filters" />
    </ElForm>
    <slot v-else name="filters" />
    <div class="data-table-card__body"><slot /></div>
  </section>
</template>

<style scoped>
.data-table-card { min-width: 0; padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.data-table-card__header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 24px; }
.data-table-card__heading { min-width: 0; }
h2 { margin: 0; color: var(--erp-text); font-size: 20px; font-weight: 700; line-height: 1.4; }
.data-table-card__actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
.data-table-card__actions :deep(.el-button) { margin: 0; }
.data-table-card__heading :deep(.result-count) { color: var(--erp-text-secondary); font-size: 13px; }
.data-table-card__body { min-width: 0; }
.data-table-card__filters { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 16px; }
.data-table-card__filters > .el-input { flex: 0 1 420px; min-width: 220px; }
.data-table-card__filters :deep(.el-form-item) { flex: 0 1 180px; margin: 0; min-width: 0; }
.data-table-card__filters :deep(.el-select) { width: 100%; }
.data-table-card__filters :deep(.el-select__wrapper) { min-height: var(--el-component-size); }
.data-table-card__body :deep(.el-table .cell) { padding-inline: 10px; line-height: 1.5; }
.data-table-card__body :deep(.el-table__cell) { padding-block: 8px; }
.data-table-card__body :deep(.el-table th .cell) { white-space: normal; word-break: normal; }
@media (max-width: 600px) { .data-table-card__filters > .el-input { flex-basis: 100%; min-width: 0; }.data-table-card__search-actions { margin-left: 0; } }
.data-table-card__body > :deep(.el-pagination) { margin-top: 20px; max-width: 100%; overflow-x: auto; }
.data-table-card.is-embedded { padding: 0; border: 0; border-radius: 0; background: transparent; }
@media (max-width: 760px) { .data-table-card { padding: 16px; }.data-table-card.is-embedded { padding: 0; } }
</style>
