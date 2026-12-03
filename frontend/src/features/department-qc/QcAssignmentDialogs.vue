<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { QcInspectionDialog, type InspectionBatch } from '@/features/production-plans'
import type { QcAssignment as Assignment, QcReceipt as Receipt } from './api'
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const writable = computed(() => auth.user?.department_code === 'qc' && auth.hasPermission('qc:assign'))
const error = ref(''), saving = ref(false)
const selected = ref<Receipt>()
const workers = ref<{ id: number; name: string; enabled: boolean }[]>([])
const workerId = ref<number>(), quantity = ref<number | undefined>(), note = ref('')
const inspection = ref<InspectionBatch>()
let active = true, openingRevision = 0, requestId = ''
async function assign(receipt: Receipt) {
  if (receipt.available_quantity <= 0 || !writable.value) return
  const current = ++openingRevision
  error.value = ''
  try {
    const { data } = await service.get<{ data: typeof workers.value }>('/departments/qc/workers')
    if (!active || current !== openingRevision) return
    workers.value = data.data.filter(worker => worker.enabled)
    selected.value = receipt
    workerId.value = undefined; quantity.value = receipt.available_quantity; note.value = ''; requestId = crypto.randomUUID()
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
function inspect(row: Receipt, assignment: Assignment) {
  if (!auth.hasPermission(row.source_kind === 'return' ? 'qc:reinspect' : 'qc:inspect') || assignment.inspected) return
  inspection.value = { id: row.source_id, source_kind: row.source_kind, assignment_id: assignment.id,
    work_order_id: row.work_order_id, plan_no: row.plan_no, product: `${row.factory_code} · ${row.product_name}`,
    material: row.material_name, quantity: String(assignment.quantity) }
}
function changed() { inspection.value = undefined; emit('changed') }
defineExpose({ assign, inspect })
onBeforeUnmount(() => { active = false; openingRevision += 1 })
</script>
<template>
    <ElAlert v-if="error && !selected" :title="error" type="error" :closable="false" />
    <ElDialog :model-value="!!selected" title="QC派工" width="min(460px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @closed="selected = undefined">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <ElForm :disabled="saving" label-position="top" @submit.prevent="save">
        <ElFormItem v-if="selected" label="来料交接票"><ElInput :model-value="`${selected.handoff_no} · 未派 ${selected.available_quantity}`" readonly /></ElFormItem>
        <ElFormItem label="QC工人" required><ElSelect v-model="workerId" filterable placeholder="选择启用工人"><ElOption v-for="worker in workers" :key="worker.id" :value="worker.id" :label="worker.name" /></ElSelect></ElFormItem><ElFormItem label="派工数量" required><ElInputNumber v-model="quantity" :min="1" :max="selected?.available_quantity || 1" :precision="0" /></ElFormItem><ElFormItem label="备注"><ElInput v-model="note" type="textarea" maxlength="2000" /></ElFormItem><ElButton native-type="submit" type="primary" :loading="saving">派工</ElButton></ElForm>
    </ElDialog>
    <QcInspectionDialog v-if="inspection" :batch="inspection" @close="inspection = undefined" @saved="changed" />
</template>
