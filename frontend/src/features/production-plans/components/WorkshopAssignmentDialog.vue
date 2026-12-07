<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { WorkshopAssignmentFields } from '@/features/workshop-catalog'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { createWorkshopAssignment, queryAssignmentOptions, type DepartmentWorkOrder } from '../api/plans'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ order: DepartmentWorkOrder }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const workshops = ref<{ code: string; name: string }[]>([])
const workshop = ref<string>()
const workerId = ref<number>(), processId = ref<number>(), quantity = ref<number>(), note = ref('')
const available = ref(0), loading = ref(false), saving = ref(false), error = ref('')
let active = true
let pending: Parameters<typeof createWorkshopAssignment>[1] | undefined
async function load() {
  loading.value = true; error.value = ''
  try {
    const options = await queryAssignmentOptions(props.order.id)
    if (active) {
      workshops.value = options.workshops
      if (!options.workshops.some(item => item.code === workshop.value)) workshop.value = options.workshops.length === 1 ? options.workshops[0]?.code : undefined
      if (!options.workshops.length) error.value = '没有可派工的车间'
      const value = BigInt(options.available_quantity)
      available.value = Number(value < 0n ? 0n : value > BigInt(Number.MAX_SAFE_INTEGER) ? BigInt(Number.MAX_SAFE_INTEGER) : value)
    }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '派工资料加载失败' }
  finally { if (active) loading.value = false }
}
async function save() {
  if (saving.value || loading.value || error.value) return
  if (!workshop.value || !workerId.value || !processId.value || !Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1 || quantity.value > available.value) {
    ElMessage.warning('请选择车间、工人和工艺，并填写有效的领料数量'); return
  }
  const value = { workshop_code: workshop.value, worker_id: workerId.value, process_id: processId.value, quantity: quantity.value, note: note.value.trim() }
  if (!pending || JSON.stringify({ ...pending, request_id: undefined }) !== JSON.stringify(value)) pending = { ...value, request_id: crypto.randomUUID() }
  saving.value = true
  try { await createWorkshopAssignment(props.order.id, pending); if (active) { ElMessage.success('派工已登记'); emit('saved') } }
  catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '派工失败，请刷新数量后重试') }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false })
</script>
<template>
  <ElDialog ref="modalDialog" :model-value="true" title="车间派工" width="min(520px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <p>{{ order.factory_code }} · {{ order.product_name }} · {{ order.part_name }}</p>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElForm label-position="top" :disabled="saving || loading" @submit.prevent="save">
      <WorkshopAssignmentFields v-model:workshop="workshop" v-model:worker="workerId" v-model:process="processId" :workshops="workshops" />
      <ElFormItem label="领料数量" required><ElInputNumber v-model="quantity" :min="1" :max="Math.max(1, available)" :precision="0" :disabled="available < 1" /><span class="available">可派工 {{ available }}</span><ElButton text :loading="loading" @click="load">刷新</ElButton></ElFormItem>
      <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" /></ElFormItem>
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="loading || !!error || available < 1" @click="save">派工</ElButton></template>
  </ElDialog>
</template>
<style scoped>
.available { margin-left: 12px; color: var(--erp-text-secondary); font-variant-numeric: tabular-nums; }
</style>
