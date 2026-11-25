<script setup lang="ts">
import { computed } from 'vue'
import type { HandoffTicket } from '../api/plans'
import ProductionDocumentSheet from './ProductionDocumentSheet.vue'
const props = defineProps<{ ticket: HandoffTicket; quantity: number | undefined; note: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:quantity': [value: number | undefined]; 'update:note': [value: string] }>()
const changed = computed(() => props.quantity !== undefined && props.quantity !== props.ticket.quantity)
const title = computed(() => `物料交接单 - ${props.ticket.document_type === 'piecework' ? '计件单' : { normal: '普通交接', warehouse: '仓库出料', rework: '返修交接', return: '返修回交', frozen: '冻结转仓', scrap: '报废出料', terminal: '终端出料' }[props.ticket.kind]}`)
const fields = computed<[string, string | null, string?][]>(() => [
  ...(props.ticket.worker_name ? [['工人', props.ticket.worker_name] as [string, string | null, string?]] : []),
  ...(props.ticket.piecework_process ? [['工艺', props.ticket.piecework_process] as [string, string | null, string?]] : []),
  ['产品', `${props.ticket.factory_code} · ${props.ticket.product_name}`],
  ['物料', props.ticket.material_name],
  ['交接', '', 'handoff'],
  ['备注', '', 'note'],
])
</script>
<template>
  <ProductionDocumentSheet :title="title" :number="ticket.ticket_no" :fields="fields">
    <template #handoff>
      <div class="receipt-quantity">
        <span>{{ ticket.source_department }} -&gt; {{ ticket.target_department }}，</span>
        <ElInputNumber :model-value="quantity" :min="1" :max="ticket.quantity" :precision="0" :disabled="disabled" aria-label="实际到料数量" @update:model-value="emit('update:quantity', $event)" />
      </div>
    </template>
    <template #note><ElInput :model-value="note" :disabled="disabled" type="textarea" :rows="3" maxlength="1000" show-word-limit aria-label="接收备注" :placeholder="changed ? '已修改数量，请填写原因（必填）' : ''" @update:model-value="emit('update:note', $event)" /></template>
  </ProductionDocumentSheet>
</template>
<style scoped>
.receipt-quantity { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
</style>
