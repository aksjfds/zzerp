<script setup lang="ts">
import { computed } from 'vue'
import ProductionDocumentSheet from '@/shared/printing/ProductionDocumentSheet.vue'
import type { SalesHandoffLine } from './api'

const props = defineProps<{ record: {
  ticket_no: string; order_no?: string | null; status: string; source_department: string; target_department: string
  sales_lines?: SalesHandoffLine[]; note?: string
  issued_at?: string | null; created_at?: string
} }>()
const statuses: Record<string, string> = { pending: '待出库', received: '已出库', cancelled: '已取消' }
const fields = computed<[string, string | null][]>(() => [
  ['交接', `${props.record.source_department} → ${props.record.target_department}`],
  ['客户订单号', props.record.order_no ?? null],
  ['状态', statuses[props.record.status] ?? props.record.status],
  ['备注', props.record.note ?? null],
])
</script>

<template>
  <ProductionDocumentSheet title="物料交接单 - 销售出库" :number="record.ticket_no" :fields="fields" :time="record.issued_at ?? record.created_at">
    <template #details>
      <table class="sales-materials">
        <caption>物料清单</caption>
        <thead><tr><th scope="col">厂编</th><th scope="col">产品</th><th scope="col">版本</th><th scope="col">数量（件）</th><th scope="col">状态</th></tr></thead>
        <tbody>
          <tr v-for="line in record.sales_lines" :key="`${line.product_id}:${line.status}`">
            <td>{{ line.factory_code }}</td><td>{{ line.product_name }}</td><td>{{ line.version_value || '—' }}</td>
            <td>{{ line.quantity }}</td><td>{{ statuses[line.status] }}</td>
          </tr>
        </tbody>
      </table>
    </template>
  </ProductionDocumentSheet>
</template>

<style scoped>
.sales-materials { width: 100%; margin-top: 16px; border-collapse: collapse; font-size: 14px; }
caption { padding-bottom: 8px; font-weight: 600; text-align: left; }
th, td { border: 1px solid #333; padding: 9px 12px; text-align: center; overflow-wrap: anywhere; }
tr { break-inside: avoid; }
</style>
