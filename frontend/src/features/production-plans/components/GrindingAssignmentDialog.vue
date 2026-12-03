<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryGrindingRecords, type GrindingRecord } from '@/features/grinding'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { createGrindingAssignment, queryHandoffOptions, type DepartmentWorkOrder } from '../api/plans'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ order: DepartmentWorkOrder }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const workers = ref<GrindingRecord[]>([]), processes = ref<GrindingRecord[]>([])
const workerId = ref<number>(), processId = ref<number>(), quantity = ref<number>(), note = ref('')
const available = ref(0), loading = ref(false), saving = ref(false), error = ref('')
let active = true, workerSequence = 0, processSequence = 0
let pending: Parameters<typeof createGrindingAssignment>[1] | undefined
async function searchWorkers(keyword = '') {
  const current = ++workerSequence
  const result = await queryGrindingRecords('workers', 1, keyword, true)
  if (active && current === workerSequence) workers.value = result.data
}
async function searchProcesses(keyword = '') {
  const current = ++processSequence
  const result = await queryGrindingRecords('processes', 1, keyword, true)
  if (active && current === processSequence) processes.value = result.data
}
async function load() {
  loading.value = true; error.value = ''
  try {
    const [options] = await Promise.all([queryHandoffOptions(props.order.id), searchWorkers(), searchProcesses()])
    if (active) {
      const value = BigInt(options.available_issue_quantity || '0')
      available.value = Number(value < 0n ? 0n : value > BigInt(Number.MAX_SAFE_INTEGER) ? BigInt(Number.MAX_SAFE_INTEGER) : value)
    }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '派工资料加载失败' }
  finally { if (active) loading.value = false }
}
async function search(kind: 'workers' | 'processes', keyword: string) {
  try { await (kind === 'workers' ? searchWorkers(keyword) : searchProcesses(keyword)) }
  catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '档案搜索失败，请重试') }
}
async function save() {
  if (saving.value || loading.value || error.value) return
  if (!workerId.value || !processId.value || !Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1 || quantity.value > available.value) {
    ElMessage.warning('请选择工人和工艺，填写不超过可派工数量的正整数领料数'); return
  }
  const value = { worker_id: workerId.value, process_id: processId.value, quantity: quantity.value, note: note.value.trim() }
  if (!pending || JSON.stringify({ ...pending, request_id: undefined }) !== JSON.stringify(value)) pending = { ...value, request_id: crypto.randomUUID() }
  saving.value = true
  try { await createGrindingAssignment(props.order.id, pending); if (active) { ElMessage.success('派工已登记'); emit('saved') } }
  catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '派工失败，请刷新数量后重试') }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; workerSequence += 1; processSequence += 1 })
</script>
<template>
  <ElDialog ref="modalDialog" :model-value="true" title="磨房派工" width="min(520px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <p>{{ order.factory_code }} · {{ order.product_name }} · {{ order.part_name }}</p>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElForm label-position="top" :disabled="saving || loading" @submit.prevent="save">
      <ElFormItem label="工人" required><ElSelect v-model="workerId" filterable remote :remote-method="(keyword: string) => search('workers', keyword)" placeholder="选择工人"><ElOption v-for="item in workers" :key="item.id" :value="item.id" :label="item.name" /></ElSelect></ElFormItem>
      <ElFormItem label="工艺" required><ElSelect v-model="processId" filterable remote :remote-method="(keyword: string) => search('processes', keyword)" placeholder="选择工艺"><ElOption v-for="item in processes" :key="item.id" :value="item.id" :label="item.name" /></ElSelect></ElFormItem>
      <ElFormItem label="领料数量" required><ElInputNumber v-model="quantity" :min="1" :max="Math.max(1, available)" :precision="0" :disabled="available < 1" /><span class="available">可派工 {{ available }}</span><ElButton text :loading="loading" @click="load">刷新</ElButton></ElFormItem>
      <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" /></ElFormItem>
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="loading || !!error || available < 1" @click="save">派工</ElButton></template>
  </ElDialog>
</template>
<style scoped>
.available { margin-left: 12px; color: var(--erp-text-secondary); font-variant-numeric: tabular-nums; }
</style>
