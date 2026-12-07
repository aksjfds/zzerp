<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import type { QcAssignment, QcReceipt } from './api'

defineProps<{ receipt: QcReceipt; canOperate: boolean; disabled: boolean }>()
const emit = defineEmits<{ inspect: [assignment: QcAssignment] }>()
</script>

<template>
  <section class="assignment-details" :aria-label="`${receipt.handoff_no} 的派工明细`">
    <h3>派工明细</h3>
    <ResizableTable width-key="qc.materials.assignments" :data="receipt.assignments" row-key="id" size="small">
      <ElTableColumn label="质检工人" prop="worker_name" min-width="140" />
      <ElTableColumn label="检验工艺" prop="process_name" min-width="120" />
      <ElTableColumn label="质检数量" prop="quantity" min-width="110" />
      <ElTableColumn label="操作" min-width="105">
        <template #default="{ row }">
          <ElTag v-if="row.inspected" type="success" size="small">已质检</ElTag>
          <ElButton v-else-if="canOperate" type="primary" link :disabled="disabled" @click="emit('inspect', row)">质检</ElButton>
          <ElTag v-else type="warning" size="small">待质检</ElTag>
        </template>
      </ElTableColumn>
    </ResizableTable>
  </section>
</template>

<style scoped>
.assignment-details {
  padding: 12px 16px 16px;
  background: var(--erp-surface);
  text-align: start;
}
.assignment-details h3 {
  margin: 0 0 8px;
  color: var(--erp-text);
  font-size: 18px;
  font-weight: 700;
}
</style>
