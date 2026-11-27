<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { QcInspectionDialog, type InspectionBatch } from '@/features/production-plans'
import type { QcAssignment as Assignment, QcReceipt as Receipt } from './api'
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const writable = computed(() => auth.user?.department_code === 'qc' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE))
const error = ref(''), saving = ref(false)
const availableReceipts = ref<Receipt[]>([])
const receiptId = ref<number>()
const selected = computed(() => availableReceipts.value.find(row => row.id === receiptId.value))
const workers = ref<{ id: number; name: string; enabled: boolean }[]>([])
const workerId = ref<number>(), quantity = ref<number | undefined>(), note = ref(''), inspection = ref<InspectionBatch>()
let active = true, openingRevision = 0, requestId = ''
async function assign(receipts: Receipt[]) {
  const current = ++openingRevision
  try {
    const { data } = await service.get<{ data: typeof workers.value }>('/departments/qc/workers')
    if (!active || current !== openingRevision) return
    workers.value = data.data.filter(worker => worker.enabled); error.value = ''
    availableReceipts.value = receipts.filter(row => row.available_quantity > 0); receiptId.value = availableReceipts.value[0]?.id
    workerId.value = undefined; quantity.value = selected.value?.available_quantity; note.value = ''; requestId = crypto.randomUUID()
  } catch (cause) { if (active && current === openingRevision) error.value = getApiErrorDetail(cause)?.message || '工人加载失败' }
}
async function save() {
  if (!selected.value || !workerId.value || !quantity.value || saving.value || !writable.value) return
  saving.value = true
  try {
    await service.post(`/departments/qc/receipts/${selected.value.id}/assignments`, { worker_id: workerId.value, quantity: quantity.value, note: note.value.trim(), request_id: requestId })
    if (active) { availableReceipts.value = []; changed() }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '派工失败' }
  finally { saving.value = false }
}
function inspect(row: Receipt, assignment: Assignment) {
  inspection.value = { id: row.source_id, source_kind: row.source_kind, assignment_id: assignment.id,
    work_order_id: row.work_order_id, plan_no: row.plan_no, product: `${row.factory_code} · ${row.product_name}`,
    material: row.material_name, quantity: String(assignment.quantity) }
}
function changed() { inspection.value = undefined; emit('changed') }
function selectReceipt() { quantity.value = selected.value?.available_quantity }
defineExpose({ assign, inspect })
onBeforeUnmount(() => { active = false; openingRevision += 1 })
</script>
<template>
    <ElAlert v-if="error && !selected" :title="error" type="error" :closable="false" />
    <ElDialog :model-value="!!selected" title="QC派工" width="min(460px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @close="availableReceipts = []">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <ElForm :disabled="saving" label-position="top" @submit.prevent="save">
        <ElFormItem label="来料交接票" required><ElSelect v-model="receiptId" @change="selectReceipt"><ElOption v-for="receipt in availableReceipts" :key="receipt.id" :value="receipt.id" :label="`${receipt.handoff_no} · 未派 ${receipt.available_quantity}`" /></ElSelect></ElFormItem><ElFormItem label="QC工人" required><ElSelect v-model="workerId" filterable placeholder="选择启用工人"><ElOption v-for="worker in workers" :key="worker.id" :value="worker.id" :label="worker.name" /></ElSelect></ElFormItem><ElFormItem label="派工数量" required><ElInputNumber v-model="quantity" :min="1" :max="selected?.available_quantity || 1" :precision="0" /></ElFormItem><ElFormItem label="备注"><ElInput v-model="note" type="textarea" maxlength="2000" /></ElFormItem><ElButton native-type="submit" type="primary" :loading="saving">派工</ElButton></ElForm>
    </ElDialog>
    <QcInspectionDialog v-if="inspection" :batch="inspection" @close="inspection = undefined" @saved="changed" />
</template>
