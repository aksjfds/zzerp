<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { dispatchWarehouse, queryDispatchPlans, queryDispatchTargets, type WarehouseStock, type WarehouseDispatchPlan, type WarehouseDispatchTarget } from '../api/warehouse'
import { dispatchPurchase, queryPurchaseDispatchTargets } from '../api/purchasing'
import type { DepartmentWorkOrder } from '../api/plans'
import { useAuthStore } from '@/stores/auth'
import { printElement } from '@/shared/printing/printElement'
import ProductionDocumentSheet from '@/shared/printing/ProductionDocumentSheet.vue'
import type { DocumentScanField } from '@/shared/printing/documentScanText'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ stock?: WarehouseStock; purchaseOrder?: DepartmentWorkOrder }>()
const auth = useAuthStore()
const emit = defineEmits<{ close: []; saved: [] }>()
const planId = ref<number>(), targetId = ref<string>()
const plans = ref<WarehouseDispatchPlan[]>([]), targets = ref<WarehouseDispatchTarget[]>([])
const planLoading = ref(false), targetLoading = ref(false), saving = ref(false), error = ref('')
const quantity = ref<number>(), note = ref('')
function targetKey(item: WarehouseDispatchTarget) { return `${item.warehouse_order_id}:${item.target_order_id}` }
const target = computed(() => targets.value.find(item => targetKey(item) === targetId.value))
function targetLabel(item: WarehouseDispatchTarget) {
  return `${item.department} · 可出 ${item.available_quantity}`
}
const limit = computed(() => Math.min(Number(target.value?.available_quantity || 0),
  Math.floor(Number.MAX_SAFE_INTEGER / (props.purchaseOrder ? 1 : target.value?.source_units_per_item || 1))))
const quantityPlaceholder = computed(() => target.value
  ? `可出料 ${limit.value}${target.value.is_finished ? ' 件成品' : ''}` : '')
const requestId = crypto.randomUUID()
const saved = ref(false)
const printing = ref(false)
const draftSheet = ref<InstanceType<typeof ProductionDocumentSheet>>()
const productLabel = computed(() => props.purchaseOrder
  ? `${props.purchaseOrder.factory_code} · ${props.purchaseOrder.product_name}` : props.stock?.product || '—')
const materialLabel = computed(() => target.value?.is_finished ? '成品' : props.purchaseOrder?.part_name || props.stock?.material || '—')
const documentFields = computed<[string, string | null, string?][]>(() => [
  ['产品', productLabel.value], ['配件', materialLabel.value],
  ['交接', null, 'handoff'], ['备注', null, 'note'],
])
const draftFields = computed<[string, string | null][]>(() => [
  ['产品', productLabel.value], ['配件', materialLabel.value],
  ['交接', `${target.value?.source_department || '仓库部'} -> ${target.value?.department || '—'}，出料 ${quantity.value ?? ''}`], ['备注', note.value.trim()],
])
const scanFields = computed<DocumentScanField[]>(() => [
  ['计划号', props.purchaseOrder?.plan_no ?? plans.value.find(plan => plan.id === planId.value)?.plan_no],
  ['版本', props.purchaseOrder?.version_value ?? props.stock?.version_value], ...draftFields.value,
])
let active = true, planSequence = 0, targetSequence = 0
function close() { if (saved.value) emit('saved'); else emit('close') }
async function printDraft() {
  if (!auth.hasPermission('document:print') || printing.value || saving.value || !draftSheet.value?.element) return
  if (!target.value || !quantity.value || !Number.isSafeInteger(quantity.value) || quantity.value < 1) {
    ElMessage.warning('请选择接收部门并填写正整数数量'); return
  }
  printing.value = true
  try {
    await printElement(draftSheet.value.element, '物料交接单 - 仓库出料')
  } catch (cause) { if (active) ElMessage.error(cause instanceof Error ? cause.message : '打印失败，请重试') }
  finally { if (active) printing.value = false }
}
async function loadPlans(keyword = '') {
  const current = ++planSequence, selected = props.stock
  if (!selected) return
  planLoading.value = true; error.value = ''
  try { const result = await queryDispatchPlans(selected.id, keyword); if (active && current === planSequence) plans.value = result }
  catch (cause) { if (active && current === planSequence) error.value = getApiErrorDetail(cause)?.message || '目标计划加载失败' }
  finally { if (active && current === planSequence) planLoading.value = false }
}
async function loadTargets() {
  const current = ++targetSequence, selected = props.stock, plan = planId.value, purchase = props.purchaseOrder
  targets.value = []; targetId.value = undefined
  targetLoading.value = true; error.value = ''
  try {
    const result = purchase ? await queryPurchaseDispatchTargets(purchase.id)
      : selected && plan ? await queryDispatchTargets(selected.id, plan) : []
    if (!active || current !== targetSequence) return
    targets.value = result
    if (purchase && result.length === 1) targetId.value = targetKey(result[0]!)
  }
  catch (cause) { if (active && current === targetSequence) error.value = getApiErrorDetail(cause)?.message || '下游工单加载失败' }
  finally { if (active && current === targetSequence) targetLoading.value = false }
}
async function save() {
  if (saving.value || printing.value || saved.value) return
  if (planLoading.value || targetLoading.value || error.value) return
  const destination = target.value
  if (!destination || !quantity.value || !Number.isSafeInteger(quantity.value) || quantity.value < 1 || quantity.value > limit.value) {
    ElMessage.warning('请选择下游工单，填写不超过可出数量的正整数'); return
  }
  saving.value = true
  try {
    let ticketCount = 1
    if (props.purchaseOrder) {
      const result = await dispatchPurchase(props.purchaseOrder.id, destination, {
        quantity: quantity.value, request_id: requestId, note: note.value.trim(),
      })
      ticketCount = result.ticket_count
    } else if (props.stock) {
      await dispatchWarehouse(props.stock, destination, quantity.value, requestId, note.value.trim())
    } else return
    if (active) {
      saved.value = true
      ElMessage.success(`已创建 ${ticketCount} 张交接票，请在物料交接确认出料`)
      emit('saved')
    }
  } catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '出料失败，请刷新库存后重试') }
  finally { if (active) saving.value = false }
}
onMounted(() => { if (props.purchaseOrder) void loadTargets(); else void loadPlans() })
onBeforeUnmount(() => { active = false; planSequence += 1; targetSequence += 1 })
</script>
<template>
  <ElDialog ref="modalDialog" class="handoff-document-dialog" align-center :model-value="true" title="物料交接单" width="min(760px, 96vw)" :close-on-click-modal="!saving && !printing" :close-on-press-escape="!saving && !printing" :show-close="!saving && !printing" @closed="close">
    <LoadErrorAlert :message="error" :loading="planLoading || targetLoading" @retry="purchaseOrder || planId ? loadTargets() : loadPlans()" />
    <ElForm label-position="top" :disabled="saving || printing || saved" @submit.prevent="save()">
      <ElFormItem v-if="!purchaseOrder" label="目标计划" required><ElSelect v-model="planId" filterable remote :remote-method="loadPlans" :loading="planLoading" :disabled="!stock" placeholder="搜索已确认计划号" @change="loadTargets"><ElOption v-for="item in plans" :key="item.id" :value="item.id" :label="item.plan_no" /></ElSelect></ElFormItem>
      <ProductionDocumentSheet title="物料交接单 - 仓库出料" :fields="documentFields" :scan-fields="scanFields">
        <template #handoff><div class="handoff-inputs"><span>{{ target?.source_department || '仓库部' }} -&gt;</span>
          <span v-if="purchaseOrder && targets.length === 1">{{ target?.department }}</span>
          <ElSelect v-else v-model="targetId" aria-label="接收部门" :loading="targetLoading" :disabled="(!purchaseOrder && !planId) || targetLoading"
            placeholder="选择接收部门" no-data-text="此计划无匹配的下游工单">
            <ElOption v-for="item in targets" :key="targetKey(item)" :value="targetKey(item)" :label="item.department"
              :disabled="item.available_quantity === '0'"><span>{{ targetLabel(item) }}</span></ElOption>
          </ElSelect><span>，出料</span>
          <ElInputNumber v-model="quantity" aria-label="出料数量" :placeholder="quantityPlaceholder"
            :min="1" :max="Math.max(1, limit)" :precision="0" :disabled="!target || limit < 1" />
        </div></template>
        <template #note><ElInput v-model="note" aria-label="备注" type="textarea" :rows="3" maxlength="1000" show-word-limit /></template>
      </ProductionDocumentSheet>
    </ElForm>
    <div hidden><ProductionDocumentSheet ref="draftSheet" title="物料交接单 - 仓库出料" :fields="draftFields" :scan-fields="scanFields" /></div>
    <template #footer><ElButton :disabled="saving || printing" @click="modalDialog?.handleClose()">关闭</ElButton><ElButton :loading="saving" :disabled="printing || !target || limit < 1 || planLoading || targetLoading || !!error" @click="save()">生成交接票</ElButton><ElButton v-if="auth.hasPermission('document:print')" type="primary" :loading="printing" :disabled="saving || !target || planLoading || targetLoading || !!error" @click="printDraft">打印</ElButton></template>
  </ElDialog>
</template>
<style scoped>
.handoff-inputs { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.handoff-inputs .el-select { flex: 1 1 150px; min-width: 130px; }
.handoff-inputs .el-input-number { width: 240px; }
</style>
