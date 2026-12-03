<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryGrindingRecords, type GrindingRecord } from '@/features/grinding'
import { materialIdentity } from '@/shared/format/materialIdentity'
import { useAuthStore } from '@/stores/auth'
import type { HandoffTicket } from '../api/plans'
import { saveRework, type ReworkInput } from '../api/quality'
import ActualReceiptSheet from './ActualReceiptSheet.vue'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ ticket: HandoffTicket }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const auth = useAuthStore()
const workerId = ref<number>(), workerChoices = ref<GrindingRecord[]>([]), workerLoading = ref(false)
const chooseWorker = computed(() => returning && auth.user?.department_code === 'grinding')
let workerSequence = 0

async function findOriginalWorker(name: string, current: number) {
  let seen = 0
  for (let page = 1; active && current === workerSequence; page += 1) {
    const result = await queryGrindingRecords('workers', page, name, true)
    const match = result.data.find(worker => worker.enabled && worker.name === name)
    seen += result.data.length
    if (match || !result.data.length || seen >= result.total) return match
  }
}

async function loadWorkers(keyword = '') {
  const current = ++workerSequence
  workerLoading.value = true
  const originalName = keyword ? '' : props.ticket.worker_name.trim()
  try {
    const result = await queryGrindingRecords('workers', 1, keyword, true)
    if (!active || current !== workerSequence) return
    workerChoices.value = result.data
    if (!originalName || workerId.value !== undefined) return
    const original = result.data.find(worker => worker.enabled && worker.name === originalName)
      ?? (result.total > result.data.length ? await findOriginalWorker(originalName, current) : undefined)
    if (!original || !active || current !== workerSequence || workerId.value !== undefined) return
    if (result.data.every(worker => worker.id !== original.id)) workerChoices.value = [original, ...result.data]
    workerId.value = original.id
  } catch {
    if (active && current === workerSequence) ElMessage.warning('工人列表加载失败，请重新搜索或关闭后重试')
  } finally {
    if (active && current === workerSequence) workerLoading.value = false
  }
}
onMounted(() => { if (chooseWorker.value) void loadWorkers() })
const returning = props.ticket.action === 'rework_return'
const transferToWarehouse = computed(() => props.ticket.plan_status === 'completed' || props.ticket.frozen_product)
const dialogTitle = computed(() => returning ? (transferToWarehouse.value ? '转入仓库' : '回交 QC') : '物料交接单')
const material = computed(() => materialIdentity(props.ticket))
const formId = useId()
const received = BigInt(props.ticket.received_quantity)
const limit = returning ? Number(received) : props.ticket.quantity
const quantity = ref(props.ticket.quantity), repaired = ref(0), unrepaired = ref(0), note = ref(''), saving = ref(false)
const partial = computed(() => !returning && quantity.value < props.ticket.quantity)
const returnBalance = computed(() => {
  const counts = [repaired.value, unrepaired.value]
  if (counts.some(value => !Number.isSafeInteger(value) || value < 0)) return undefined
  return received - BigInt(repaired.value) - BigInt(unrepaired.value)
})
const balanceLabel = computed(() => {
  const balance = returnBalance.value
  if (balance === undefined) return '请补齐数量'
  if (balance === 0n) return '数量已核对'
  return balance > 0n ? `未填写 ${balance}` : `超出 ${-balance}`
})
const requestId = crypto.randomUUID()
let active = true
onBeforeUnmount(() => { active = false })
async function save() {
  if (saving.value) return
  if (returning) {
    if (returnBalance.value !== 0n) {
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
    if (active) { ElMessage.success(returning ? '交接票已创建，请到物料交接确认' : '返修到料已登记'); emit('saved') }
  } catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '返修登记失败') }
  finally { if (active) saving.value = false }
}
</script>
<template>
  <ElDialog ref="modalDialog" :class="{ 'handoff-document-dialog': !returning }" :model-value="true" :title="dialogTitle"
    :width="returning ? 'min(540px, 94vw)' : 'min(760px, 96vw)'" align-center :close-on-click-modal="!saving"
    :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <div v-if="returning" class="rework-summary">
      <div class="rework-material">
        <strong>{{ material.factoryCode }} · {{ material.name }} · {{ material.version }}</strong>
        <div class="rework-meta">
          <span>{{ ticket.plan_no }}</span>
          <span v-if="ticket.worker_name">原加工工人 {{ ticket.worker_name }}</span>
        </div>
      </div>
      <div class="rework-received"><span>实际接收</span><strong>{{ limit }}</strong></div>
      <p v-if="ticket.note" class="rework-source-note">原质检备注：{{ ticket.note }}</p>
    </div>
    <ElForm :id="formId" :class="{ 'rework-form': returning }" label-position="top" :disabled="saving" @submit.prevent="save">
      <template v-if="returning">
        <ElFormItem v-if="chooseWorker" label="返修工人" required>
          <ElSelect v-model="workerId" filterable remote :remote-method="loadWorkers" :loading="workerLoading" placeholder="选择实际返修工人">
            <ElOption v-for="item in workerChoices" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <div class="rework-counts">
          <ElFormItem label="修好数量" required><ElInputNumber v-model="repaired" :min="0" :max="limit" :precision="0" /></ElFormItem>
          <ElFormItem label="未修好数量" required><ElInputNumber v-model="unrepaired" :min="0" :max="limit" :precision="0" /></ElFormItem>
        </div>
        <p class="rework-balance" role="status" :class="{ balanced: returnBalance === 0n, exceeded: returnBalance !== undefined && returnBalance < 0n }">{{ balanceLabel }}</p>
        <ElFormItem class="rework-note" label="备注"><ElInput v-model="note" type="textarea" :rows="2" maxlength="2000" /></ElFormItem>
      </template>
      <ActualReceiptSheet v-else :ticket="ticket" :quantity="quantity" v-model:note="note" :disabled="saving" @update:quantity="quantity = $event ?? 0" />
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="modalDialog?.handleClose()">{{ returning ? '取消' : '关闭' }}</ElButton>
      <ElButton v-if="returning" type="primary" native-type="submit" :form="formId" :loading="saving">创建交接票</ElButton>
      <ElButton v-else type="primary" :loading="saving" @click="save">登记到料</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.rework-summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px 16px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--erp-surface-muted);
}
.rework-material { flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
.rework-material > strong { font-size: 16px; }
.rework-meta { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 4px; color: var(--erp-text-secondary); font-size: 13px; }
.rework-received { display: grid; justify-items: end; color: var(--erp-text-secondary); font-size: 13px; }
.rework-received strong { color: var(--erp-primary-strong); font-size: 24px; font-variant-numeric: tabular-nums; }
.rework-source-note { flex: 0 0 100%; margin: 0; color: var(--erp-text-secondary); font-size: 13px; white-space: pre-wrap; overflow-wrap: anywhere; }
.rework-form { margin-top: 16px; }
.rework-counts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.rework-counts .el-form-item, .rework-note { margin-bottom: 0; }
.rework-counts .el-input-number { width: 100%; }
.rework-balance { margin: 8px 0 14px; color: var(--erp-text-secondary); font-weight: 600; }
.rework-balance.balanced { color: var(--erp-success-strong); }
.rework-balance.exceeded { color: var(--erp-danger-strong); }
</style>
