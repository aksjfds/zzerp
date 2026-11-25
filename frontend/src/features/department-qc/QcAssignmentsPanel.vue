<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { QcInspectionDialog, type InspectionBatch } from '@/features/production-plans'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
type Assignment = { id: number; worker_name: string; quantity: number; inspected: boolean; created_at: string }
type Receipt = { id: number; work_order_id: number; factory_code: string; product_name: string; material_name: string; order_no: string; handoff_no: string; quantity: number; available_quantity: number; plan_status: string; source_kind: 'handoff' | 'warehouse' | 'return'; source_id: number; assignments: Assignment[]; created_at: string }
type Row = Receipt & { key: string; assignment?: Assignment; children?: Row[] }
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const writable = computed(() => auth.user?.department_code === 'qc' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE))
const rows = ref<Receipt[]>([]), total = ref(0), page = ref(1), loading = ref(false), error = ref(''), saving = ref(false)
const tableRows = computed<Row[]>(() => rows.value.map(row => ({ ...row, key: `receipt:${row.id}`, children: row.assignments.map(assignment => ({ ...row, assignment, key: `assignment:${assignment.id}` })) })))
const workers = ref<{ id: number; name: string; enabled: boolean }[]>([])
const selected = ref<Receipt>(), workerId = ref<number>(), quantity = ref<number | undefined>(), note = ref(''), inspection = ref<InspectionBatch>()
let active = true, revision = 0, openingRevision = 0, requestId = ''
async function refresh() {
  const current = ++revision; loading.value = true
  try {
    const { data } = await service.get<{ data: Receipt[]; total: number }>('/departments/qc/receipts', { params: { page: page.value } })
    if (active && current === revision) {
      const lastPage = Math.max(1, Math.ceil(data.total / 50))
      if (page.value > lastPage) { page.value = lastPage; await refresh(); return }
      rows.value = data.data; total.value = data.total; error.value = ''
    }
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '来料加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function assign(row: Receipt) {
  const current = ++openingRevision
  try {
    const { data } = await service.get<{ data: typeof workers.value }>('/departments/qc/workers')
    if (!active || current !== openingRevision) return
    workers.value = data.data.filter(worker => worker.enabled); error.value = ''
    selected.value = row; workerId.value = undefined; quantity.value = row.available_quantity; note.value = ''; requestId = crypto.randomUUID()
  } catch (cause) { if (active && current === openingRevision) error.value = getApiErrorDetail(cause)?.message || '工人加载失败' }
}
async function save() {
  if (!selected.value || !workerId.value || !quantity.value || saving.value || !writable.value) return
  saving.value = true
  try {
    await service.post(`/departments/qc/receipts/${selected.value.id}/assignments`, { worker_id: workerId.value, quantity: quantity.value, note: note.value.trim(), request_id: requestId })
    if (active) { selected.value = undefined; changed() }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '派工失败' }
  finally { saving.value = false }
}
function inspect(row: Row) {
  if (!row.assignment) return
  inspection.value = { id: row.source_id, source_kind: row.source_kind, assignment_id: row.assignment.id,
    work_order_id: row.work_order_id, order_no: row.order_no, product: `${row.factory_code} · ${row.product_name}`,
    material: row.material_name, quantity: String(row.assignment.quantity) }
}
function changed() { inspection.value = undefined; emit('changed'); void refresh() }
defineExpose({ refresh })
onMounted(refresh)
onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <section class="qc-assignments">
    <header><h2>质检派工</h2><ElButton :loading="loading" @click="refresh">刷新</ElButton></header>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <ElTable :data="tableRows" row-key="key" default-expand-all v-loading="loading">
      <ElTableColumn label="产品" min-width="170"><template #default="{ row }">{{ row.assignment ? '' : `${row.factory_code} · ${row.product_name}` }}</template></ElTableColumn>
      <ElTableColumn label="配件/装配体" min-width="150"><template #default="{ row }">{{ row.assignment ? `QC工人 · ${row.assignment.worker_name}` : row.material_name }}</template></ElTableColumn>
      <ElTableColumn label="订单号" min-width="130"><template #default="{ row }">{{ row.assignment ? '' : row.order_no }}</template></ElTableColumn>
      <ElTableColumn label="来料单号" min-width="135" prop="handoff_no" />
      <ElTableColumn label="数量/未派" min-width="110"><template #default="{ row }">{{ row.assignment ? row.assignment.quantity : `${row.quantity} / ${row.available_quantity}` }}</template></ElTableColumn>
      <ElTableColumn label="状态" width="100"><template #default="{ row }">{{ row.assignment ? row.assignment.inspected ? '已质检' : '待质检' : row.available_quantity > 0 ? '待派工' : '已派工' }}</template></ElTableColumn>
      <ElTableColumn label="时间" min-width="150"><template #default="{ row }">{{ formatBusinessDateTime(row.assignment?.created_at || row.created_at) }}</template></ElTableColumn>
      <ElTableColumn v-if="writable" label="操作" width="100"><template #default="{ row }"><ElButton v-if="!row.assignment" link type="primary" :disabled="loading || row.available_quantity <= 0 || row.plan_status !== 'confirmed'" @click="assign(row)">派工</ElButton><ElButton v-else link type="primary" :disabled="loading || row.assignment.inspected || row.plan_status !== 'confirmed'" @click="inspect(row)">质检</ElButton></template></ElTableColumn>
    </ElTable>
    <ElPagination v-if="total > 50" v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="refresh" />
    <ElDialog :model-value="!!selected" title="QC派工" width="min(460px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @close="selected = undefined">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <ElForm :disabled="saving" label-position="top" @submit.prevent="save"><ElFormItem label="QC工人" required><ElSelect v-model="workerId" filterable placeholder="选择启用工人"><ElOption v-for="worker in workers" :key="worker.id" :value="worker.id" :label="worker.name" /></ElSelect></ElFormItem><ElFormItem label="派工数量" required><ElInputNumber v-model="quantity" :min="1" :max="selected?.available_quantity || 1" :precision="0" /></ElFormItem><ElFormItem label="备注"><ElInput v-model="note" type="textarea" maxlength="2000" /></ElFormItem><ElButton native-type="submit" type="primary" :loading="saving">派工</ElButton></ElForm>
    </ElDialog>
    <QcInspectionDialog v-if="inspection" :batch="inspection" @close="inspection = undefined" @saved="changed" />
  </section>
</template>
<style scoped>
.qc-assignments { padding: 24px; min-width: 0; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; } h2 { margin: 0; font-size: 20px; }
</style>
