<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { getApiErrorDetail } from '@/api/request'
import { printElement } from '@/shared/printing/printElement'
import ProductionDocumentSheet from '@/shared/printing/ProductionDocumentSheet.vue'
import { dispatchOutsource, returnOutsource, type OutsourceReceipt, type OutsourceDispatch, type OutsourceProcess } from '../api/outsourcing'

const props = defineProps<{
  context: { product: string; material: string; plan_no: string; plan_status: string }
  receipts: OutsourceReceipt[]
  dispatch?: OutsourceDispatch
}>()
const emit = defineEmits<{ close: []; saved: [] }>()
const auth = useAuthStore()
const availableReceipts = computed(() => props.receipts.filter(row => BigInt(row.quantity) > BigInt(row.dispatched_quantity)))
const receiptId = ref(availableReceipts.value[0]?.id)
const receipt = computed(() => availableReceipts.value.find(row => row.id === receiptId.value))
const quantity = ref<number>(), selectedProcess = ref<OutsourceProcess>('etching'), vendor = ref(''), note = ref('')
const requiredProcess = computed(() => receipt.value?.required_process)
const process = computed(() => requiredProcess.value ?? selectedProcess.value)
const processName = computed(() => process.value === 'etching' ? '蚀字' : '电镀')
const saving = ref(false), printing = ref(false), error = ref('')
const sheet = ref<InstanceType<typeof ProductionDocumentSheet>>()
const limit = computed(() => props.dispatch
  ? Number(BigInt(props.dispatch.quantity) - BigInt(props.dispatch.returned_quantity))
  : receipt.value ? Number(BigInt(receipt.value.quantity) - BigInt(receipt.value.dispatched_quantity)) : 0)
const canOperate = computed(() => auth.user?.department_code === 'outsource'
  && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE) && (props.context.plan_status === 'confirmed' || (props.context.plan_status === 'completed' && !!props.dispatch)))
const fields = computed<[string, string | null, string?][]>(() => [
  ['产品', props.context.product], ['配件', props.context.material],
  ['委外工艺', null, 'process'], ['加工厂商', null, 'vendor'],
  ['外发数量', null, 'quantity'], ['备注', null, 'note'],
])
const draftFields = computed<[string, string | null][]>(() => [
  ['产品', props.context.product], ['配件', props.context.material],
  ['委外工艺', processName.value], ['加工厂商', vendor.value.trim()],
  ['外发数量', String(quantity.value ?? '')], ['备注', note.value.trim()],
])
let active = true
let pending: { signature: string; requestId: string } | undefined
function validate() {
  if (!canOperate.value) { error.value = '当前计划不可操作'; return false }
  if (!Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1 || quantity.value > limit.value) {
    error.value = `请输入 1 至 ${limit.value} 的整数数量`; return false
  }
  if (!props.dispatch && (!receipt.value || !vendor.value.trim())) { error.value = '请选择来料并填写加工厂商'; return false }
  error.value = ''; return true
}
async function print() {
  if (saving.value || printing.value || props.dispatch || !sheet.value?.element || !validate()) return
  printing.value = true
  try { await printElement(sheet.value.element, '外发单据') }
  catch (cause) { if (active) error.value = cause instanceof Error ? cause.message : '打印失败，请重试' }
  finally { if (active) printing.value = false }
}
async function save() {
  if (saving.value || printing.value || !validate() || quantity.value === undefined) return
  const values = props.dispatch ? { dispatch_id: props.dispatch.id, quantity: quantity.value, note: note.value.trim() }
    : { receipt_id: receipt.value!.id, quantity: quantity.value, note: note.value.trim(), process: process.value, vendor: vendor.value.trim() }
  const signature = JSON.stringify(values)
  if (!pending || pending.signature !== signature) pending = { signature, requestId: crypto.randomUUID() }
  saving.value = true
  try {
    const input = { quantity: quantity.value, note: note.value.trim(), request_id: pending.requestId }
    if (props.dispatch) await returnOutsource(props.dispatch.id, input)
    else await dispatchOutsource({ ...input, receipt_id: receipt.value!.id, process: process.value, vendor: vendor.value.trim() })
    if (active) emit('saved')
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '登记失败，请刷新后重试' }
  finally { if (active) saving.value = false }
}
function close() { if (!saving.value && !printing.value) emit('close') }
onBeforeUnmount(() => { active = false })
</script>
<template>
  <ElDialog :model-value="true" :title="dispatch ? '登记外发到料' : '外发单据'" :width="dispatch ? 'min(560px, 94vw)' : 'min(760px, 96vw)'"
    align-center :close-on-click-modal="false" :close-on-press-escape="!saving && !printing" :show-close="!saving && !printing" @close="close">
    <ElForm label-position="top" :disabled="saving || printing || !canOperate" @submit.prevent="save">
      <template v-if="dispatch">
        <p><strong>{{ context.product }}</strong> · {{ context.material }}</p>
        <p>{{ context.plan_no }} · 外发 #{{ dispatch.id }} · {{ dispatch.process === 'etching' ? '蚀字' : '电镀' }}/{{ dispatch.vendor }}</p>
        <ElFormItem :label="`到料数量（待回料 ${limit}）`" required><ElInputNumber v-model="quantity" :min="1" :max="Math.max(1, limit)" :precision="0" :disabled="limit <= 0" /></ElFormItem>
        <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" /></ElFormItem>
      </template>
      <template v-else>
        <ElFormItem v-if="availableReceipts.length > 1" label="来料" required>
          <ElSelect v-model="receiptId" @change="quantity = undefined">
            <ElOption v-for="row in availableReceipts" :key="row.id" :value="row.id" :label="`到料 #${row.id} · 可外发 ${BigInt(row.quantity) - BigInt(row.dispatched_quantity)}`" />
          </ElSelect>
        </ElFormItem>
        <ProductionDocumentSheet title="外发单据" number="未外发" :fields="fields">
          <template #process>
            <span v-if="requiredProcess">{{ processName }}</span>
            <ElRadioGroup v-else v-model="selectedProcess" aria-label="委外工艺"><ElRadioButton value="etching">蚀字</ElRadioButton><ElRadioButton value="plating">电镀</ElRadioButton></ElRadioGroup>
          </template>
          <template #vendor><ElInput v-model="vendor" aria-label="加工厂商" maxlength="100" /></template>
          <template #quantity><ElInputNumber v-model="quantity" aria-label="外发数量" :min="1" :max="Math.max(1, limit)" :precision="0" :disabled="limit <= 0" /><span class="available">可外发：{{ limit }}</span></template>
          <template #note><ElInput v-model="note" aria-label="备注" type="textarea" :rows="3" maxlength="1000" /></template>
        </ProductionDocumentSheet>
      </template>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    </ElForm>
    <div hidden aria-hidden="true"><ProductionDocumentSheet ref="sheet" title="外发单据" number="未外发" :fields="draftFields" /></div>
    <template #footer>
      <ElButton :disabled="saving || printing" @click="close">取消</ElButton>
      <ElButton v-if="!dispatch" :loading="printing" :disabled="saving || !canOperate || limit <= 0" @click="print">打印</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="printing || !canOperate || limit <= 0" @click="save">{{ dispatch ? '登记外发到料' : '确认外发' }}</ElButton>
    </template>
  </ElDialog>
</template>
<style scoped>
.available { margin-left: 12px; font-size: 13px; color: var(--erp-text-secondary); }
:deep(.production-document-sheet .el-input-number) { max-width: 100%; }
</style>
