<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryGrindingRecords, type GrindingRecord } from '@/features/grinding'
import { useAuthStore } from '@/stores/auth'
import type { HandoffTicket } from '../api/plans'
import { saveRework, type ReworkInput } from '../api/quality'
import ActualReceiptSheet from './ActualReceiptSheet.vue'

const props = defineProps<{ ticket: HandoffTicket }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const auth = useAuthStore()
const workerId = ref<number>(), workerChoices = ref<GrindingRecord[]>([]), workerLoading = ref(false)
const chooseWorker = computed(() => returning && auth.user?.department_code === 'grinding')
let workerSequence = 0
async function loadWorkers(keyword = '') {
  const current = ++workerSequence; workerLoading.value = true
  try { const result = await queryGrindingRecords('workers', 1, keyword, true); if (active && current === workerSequence) workerChoices.value = result.data }
  catch { if (active && current === workerSequence) ElMessage.warning('工人列表加载失败，请重新搜索或关闭后重试') }
  finally { if (active && current === workerSequence) workerLoading.value = false }
}
onMounted(() => { if (chooseWorker.value) void loadWorkers() })
const returning = props.ticket.action === 'rework_return'
const received = BigInt(props.ticket.received_quantity)
const limit = returning ? Number(received) : props.ticket.quantity
const quantity = ref(props.ticket.quantity), repaired = ref(0), unrepaired = ref(0), note = ref(''), saving = ref(false)
const partial = computed(() => !returning && quantity.value < props.ticket.quantity)
const summary = computed(() => `返修情况：修好 ${repaired.value}，未修好 ${unrepaired.value}`)
const requestId = crypto.randomUUID()
let active = true
onBeforeUnmount(() => { active = false })
async function save() {
  if (saving.value) return
  if (returning) {
    if ([repaired.value, unrepaired.value].some(value => !Number.isSafeInteger(value) || value < 0)
      || BigInt(repaired.value) + BigInt(unrepaired.value) !== received) {
      ElMessage.warning('修好数与未修好数之和必须等于实际接收数量'); return
    }
  } else if (!Number.isSafeInteger(quantity.value) || quantity.value < 1 || quantity.value > limit) {
    ElMessage.warning('接收数量须为不超过票面数量的正整数'); return
  }
  if (partial.value && !note.value.trim()) { ElMessage.warning('接收数量小于票面数量，必须填写备注'); return }
  if (chooseWorker.value && !workerId.value) { ElMessage.warning('请选择本次返修工人'); return }
  const input: ReworkInput = { action: returning ? 'return' : 'receive', request_id: requestId, note: note.value.trim(), worker_id: chooseWorker.value ? workerId.value ?? null : null }
  if (returning) { input.repaired_quantity = repaired.value; input.unrepaired_quantity = unrepaired.value }
  else input.quantity = quantity.value
  saving.value = true
  try {
    await saveRework(props.ticket.source_record_id!, input)
    if (active) { ElMessage.success(returning ? '回交票已创建，请到物料交接确认' : '返修到料已登记'); emit('saved') }
  } catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '返修登记失败') }
  finally { if (active) saving.value = false }
}
</script>
<template>
  <ElDialog :class="{ 'handoff-document-dialog': !returning }" :model-value="true" :title="returning ? (ticket.plan_status === 'completed' || ticket.frozen_product) ? '转入仓库' : '回交QC' : '物料交接单'" :width="returning ? 'min(560px, 94vw)' : 'min(760px, 96vw)'" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @close="emit('close')">
    <template v-if="returning">
    <p>{{ ticket.plan_no }} · {{ ticket.factory_code }} · {{ ticket.product_name }}</p>
    <p>{{ ticket.material_no }} · {{ ticket.material_name }}</p>
    <p v-if="ticket.worker_name">{{ returning ? '原加工工人' : '返修工人' }}：{{ ticket.worker_name }}</p>
    <p v-if="ticket.note">备注：{{ ticket.note }}</p>
    <p>{{ returning ? '实际接收数量' : '返修票数量' }}：{{ limit }}</p>
    </template>
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <template v-if="returning">
        <ElFormItem v-if="chooseWorker" label="返修工人" required><ElSelect v-model="workerId" filterable remote :remote-method="loadWorkers" :loading="workerLoading" maxlength="100"><ElOption v-for="item in workerChoices" :key="item.id" :label="item.name" :value="item.id" /></ElSelect></ElFormItem>
        <ElFormItem label="修好数量" required><ElInputNumber v-model="repaired" :min="0" :max="limit" :precision="0" /></ElFormItem>
        <ElFormItem label="未修好数量" required><ElInputNumber v-model="unrepaired" :min="0" :max="limit" :precision="0" /></ElFormItem>
      </template>
      <ActualReceiptSheet v-else :ticket="ticket" :quantity="quantity" v-model:note="note" :disabled="saving" @update:quantity="quantity = $event ?? 0" />
      <ElFormItem v-if="returning" label="备注"><ElInput v-model="note" type="textarea" maxlength="2000" /></ElFormItem>
      <p v-if="returning">{{ summary }}</p>
      <ElButton v-if="returning" type="primary" native-type="submit" :loading="saving">{{ (ticket.plan_status === 'completed' || ticket.frozen_product) ? '转入仓库' : '回交QC' }}</ElButton>
    </ElForm>
    <template v-if="!returning" #footer><ElButton :disabled="saving" @click="emit('close')">关闭</ElButton><ElButton type="primary" :loading="saving" @click="save">登记到料</ElButton></template>
  </ElDialog>
</template>
