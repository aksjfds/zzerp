<script setup lang="ts">
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { computed, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { SalesHandoffSheet } from '@/features/handoff-documents'
import { printElement } from '@/shared/printing/printElement'
import ProductionDocumentSheet from '@/shared/printing/ProductionDocumentSheet.vue'
import type { DepartmentLedgerMovement, HandoffTicket } from '../api/plans'
import type { WarehousePick } from '../api/warehouse'
import type { QualityRow } from '../api/quality'

const props = defineProps<{ inline?: boolean; document: { kind: 'handoff'; record: HandoffTicket } | { kind: 'quality'; record: QualityRow } | { kind: 'issue'; record: DepartmentLedgerMovement } | { kind: 'warehouse'; record: WarehousePick } }>()
const emit = defineEmits<{ close: [] }>()
const sheet = ref<HTMLElement>()
const printing = ref(false)
const sales = computed(() => props.document.kind === 'handoff' && props.document.record.kind === 'sales'
  ? props.document.record : undefined)
const title = computed(() => {
  const doc = props.document
  if (doc.kind === 'quality') return 'QC质检单'
  if (doc.kind === 'issue' && doc.record.output_material_node_id) return '物料交接单 - 配件转仓'
  if (doc.kind === 'issue' && doc.record.freeze_to_warehouse) return '物料交接单 - 冻结转仓'
  if (doc.kind === 'issue' && doc.record.quality_status === 'scrap') return '物料交接单 - 报废出料'
  const type = doc.kind === 'handoff'
    ? doc.record.document_type === 'piecework' ? '计件单' : { normal: '普通交接', rework: '返修交接', return: '返修回交', warehouse: '仓库出料', frozen: '冻结转仓', component: '配件转仓', scrap: '报废出料', terminal: '终端出料', sales: '销售出库' }[doc.record.kind]
    : doc.kind === 'warehouse' ? '仓库出料' : doc.record.document_type === 'piecework' ? '计件单' : '普通交接'
  return `物料交接单 - ${type}`
})
const number = computed(() => {
  const doc = props.document
  if (doc.kind === 'handoff' || doc.kind === 'issue') return doc.record.ticket_no
  return doc.kind === 'warehouse' ? doc.record.ticket_no : `QC-${String(doc.record.id).padStart(8, '0')}`
})
const fields = computed<[string, string | null][]>(() => {
  const doc = props.document
  if (doc.kind === 'issue') {
    const row = doc.record
    return [['产品', `${row.factory_code} · ${row.product_name}`],
      ...(row.assignment_id ? [['派工单', `PG-${String(row.assignment_id).padStart(8, '0')}`]] as [string, string][] : []),
      ...(row.assignment_id && row.document_type !== 'piecework' ? [['工人', row.assignment_worker_name], ['工艺', row.assignment_process_name]] as [string, string][] : []),
      ...(row.worker_name ? [['磨房工人', row.worker_name] as [string, string]] : []),
      ...(row.document_type === 'piecework' ? [['工艺', row.piecework_process] as [string, string]] : []),
      [row.is_finished ? '成品' : '配件', `${row.material_no} · ${row.material_name}`],
      ['交接', `${row.source_department || '—'} -> ${row.target_department || '—'}，出料 ${row.display_quantity}`],
      ...(row.processing_status ? [['加工状态', row.processing_status] as [string, string]] : []),
      ...(row.quantity !== row.display_quantity ? [['上游用量', String(row.quantity)] as [string, string]] : []),
      ['出料人', row.actor_username], ['备注', row.note]]
  }
  if (doc.kind === 'warehouse') {
    const row = doc.record
    return [['产品', row.product], ['配件', row.material],
      ['交接', `仓库部 -> ${row.department}，出料 ${row.quantity}`], ['出料人', row.actor_username], ['备注', row.note]]
  }
  if (doc.kind === 'handoff') {
    const row = doc.record
    return [
      ...(row.worker_name ? [['工人', row.worker_name] as [string, string]] : []),
      ...(row.document_type === 'piecework' ? [['工艺', row.piecework_process] as [string, string]] : []),
      ['产品', `${row.factory_code} · ${row.product_name}`], [row.is_finished ? '成品' : '配件', `${row.material_no} · ${row.material_name}`],
      ['交接', `${row.source_department} -> ${row.target_department}，出料 ${row.quantity}`], ['备注', row.note],
    ]
  }
  const row = doc.record
  return [
    ['来源单据', row.source_ref], ['产品', row.product], ['配件', row.material], ['计划号', row.plan_no],
    ['质检部门', row.department], ['质检数量', row.quantity], ['合格数量', row.good_quantity],
    ['报废数量', row.scrap_quantity], ['返修数量', row.rework_quantity], ['遗失数量', row.lost_quantity], ['返修部门', row.repair_department],
    ...(row.repair_kind ? [['返修类型', row.repair_kind === 'original' ? '原部门原工人' : '跨部门返修'], ['返修工人', row.repair_worker_name]] as [string, string][] : []),
    ['QC工人', row.qc_worker_name], ['操作人', row.actor_username], ['质检时间', formatBusinessDateTime(row.created_at)], ['备注', row.note],
  ]
})
let active = true
onBeforeUnmount(() => { active = false })
async function print() {
  if (!sheet.value || printing.value) return
  printing.value = true
  try { await printElement(sheet.value, `${title.value}-${number.value}`) }
  catch (cause) { if (active) ElMessage.error(cause instanceof Error ? cause.message : '打印失败，请重试') }
  finally { if (active) printing.value = false }
}
defineExpose({ print })
</script>

<template>
  <div v-if="inline" ref="sheet">
    <SalesHandoffSheet v-if="sales" :record="sales" />
    <ProductionDocumentSheet v-else :title="title" :number="number" :fields="fields" :time="document.kind === 'quality' ? undefined : document.record.created_at" :quality="document.kind === 'quality'" />
  </div>
  <ElDialog v-else :model-value="true" :title="title" width="min(760px, 96vw)" :close-on-click-modal="!printing" :close-on-press-escape="!printing" :show-close="!printing" @close="emit('close')">
    <div ref="sheet">
      <SalesHandoffSheet v-if="sales" :record="sales" />
      <ProductionDocumentSheet v-else :title="title" :number="number" :fields="fields" :time="document.kind === 'quality' ? undefined : document.record.created_at" :quality="document.kind === 'quality'" />
    </div>
    <template #footer><ElButton :disabled="printing" @click="emit('close')">关闭</ElButton><ElButton type="primary" :loading="printing" @click="print">打印</ElButton></template>
  </ElDialog>
</template>

