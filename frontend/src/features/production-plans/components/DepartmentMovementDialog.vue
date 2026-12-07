<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { HandoffTraceDialog } from '@/features/handoff-documents'
const traceNumber = ref<string>()
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatTimeCell } from '@/shared/format/dateTime'
import { createHandoff } from '../api/handoffs'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import ProductionDocumentPrintDialog from './ProductionDocumentPrintDialog.vue'
import ProductionDocumentSheet from '@/shared/printing/ProductionDocumentSheet.vue'
import ActualReceiptSheet from './ActualReceiptSheet.vue'
import { printElement } from '@/shared/printing/printElement'
import type { DocumentScanField } from '@/shared/printing/documentScanText'
import {
  queryDepartmentMovements, recordDepartmentMovement,
  queryHandoffOptions, type HandoffOptions, type HandoffTicket,
  type WorkshopAssignment, type DepartmentMovement, type DepartmentLedgerMovement, type DepartmentMovementInput, type DepartmentWorkOrder, type WorkOrderComponent,
} from '../api/plans'

const props = defineProps<{ order: DepartmentWorkOrder; direction?: 'receipt' | 'issue'; ticket?: HandoffTicket; component?: WorkOrderComponent; assignment?: WorkshopAssignment; initialQualityStatus?: 'good' | 'scrap'; lockQualityStatus?: boolean }>()
const auth = useAuthStore()
const emit = defineEmits<{ close: []; changed: [] }>()
const visible = ref(true)
const quantity = ref<number | undefined>(props.direction === 'receipt' ? props.ticket?.quantity : undefined)
watch([() => props.direction, () => props.ticket?.id], () => {
  if (props.direction === 'receipt') quantity.value = props.ticket?.quantity
})
const note = ref('')
const processingStatus = ref('')
const qualitySourceCode = ref<string>()
const saving = ref(false)
const saveError = ref('')
const rows = ref<DepartmentMovement[]>([])
const selectedType = ref<string>()
const typeFilters = [
  { text: '到料', value: 'receipt' },
  { text: '出料', value: 'issue' },
]
function filterType(filters: Record<string, string[]>) { selectedType.value = filters['类型']?.[0] }
const filteredRows = computed(() => selectedType.value ? rows.value.filter(row => row.direction === selectedType.value) : rows.value)
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const title = computed(() => props.direction === 'receipt' ? '物料交接单' : props.direction === 'issue' ? '物料交接单' : props.assignment ? '派工出料流水' : props.component ? '配件到料流水' : '到料／出料流水')
let active = true
let revision = 0
let pending: DepartmentMovementInput | undefined
const options = ref<HandoffOptions>()
const optionError = ref('')
const optionLoading = ref(false)
const target = ref<number>()
const qualityStatus = ref<'good' | 'scrap'>(props.initialQualityStatus ?? 'good')
const scrapIssue = computed(() => qualityStatus.value === 'scrap')
watch(qualityStatus, () => { quantity.value = undefined; saveError.value = ''; if (scrapIssue.value) target.value = undefined; else if (options.value?.targets.length === 1) target.value = options.value.targets[0]!.id })
const selectedTarget = computed(() => scrapIssue.value ? undefined : options.value?.targets.find(item => item.id === target.value))
const warehouseSources = computed(() => options.value?.warehouse_quality_sources ?? [])
const freezeTransfer = computed(() => props.direction === 'issue' && !scrapIssue.value && !!options.value?.freeze_to_warehouse)
const issueGrant = computed(() => props.component ? 'transfer:component' : scrapIssue.value ? 'qc:scrap-issue'
  : freezeTransfer.value ? 'transfer:create' : props.assignment ? 'grinding:assignment-issue'
    : props.order.requires_inspection ? 'qc:good-issue' : 'handoff:create')
const requiresQualitySource = computed(() => props.direction === 'issue' && props.order.requires_inspection && !scrapIssue.value)
const requiresProcessing = computed(() => freezeTransfer.value || !!selectedTarget.value?.is_warehouse)
const qualitySource = computed(() => warehouseSources.value.find(item => item.code === qualitySourceCode.value)
  ?? (warehouseSources.value.length === 1 ? warehouseSources.value[0] : undefined))
function qualitySourceName(name: string) { return freezeTransfer.value ? `${name}QC` : name }
const transferringToWarehouse = computed(() => freezeTransfer.value || !!selectedTarget.value?.is_warehouse)
const issueDestination = computed(() => freezeTransfer.value ? '仓库部 · 半成品仓' :
  scrapIssue.value ? '报废仓' : selectedTarget.value?.department_name || '终端出料')
const sourceUnits = computed(() => props.direction === 'issue' ? selectedTarget.value?.source_units_per_item ?? 1 : 1)
const issueMaterial = computed(() => props.component ? `${props.component.part_no} · ${props.component.part_name}` : selectedTarget.value?.is_finished ? `${props.order.factory_code} · 成品` : `${props.order.part_no} · ${props.order.part_name}`)
watch(target, () => { if (props.direction !== 'issue') return; quantity.value = undefined; qualitySourceCode.value = undefined; processingStatus.value = '' })
const documentType = computed(() => props.assignment && selectedTarget.value?.can_piecework ? 'piecework' : 'normal')
const workerName = computed(() => props.assignment?.worker_name || '')
const pieceworkProcess = computed(() => props.assignment?.process_name || '')
const documentTitle = computed(() => props.component && props.direction === 'issue' ? '物料交接单 - 配件转仓' : freezeTransfer.value ? props.order.plan_status === 'completed' ? '物料交接单 - 完成转仓' : '物料交接单 - 冻结转仓' :
  scrapIssue.value ? '物料交接单 - 报废出料' : documentType.value === 'piecework' ? '物料交接单 - 计件单' : '物料交接单 - 普通交接')
const printMovement = ref<DepartmentLedgerMovement>()
const saved = ref(false)
const draftSheet = ref<InstanceType<typeof ProductionDocumentSheet>>()
const printing = ref(false)
const issueFields = computed<[string, string | null, string?][]>(() => [
  ...(props.order.requires_inspection && !freezeTransfer.value ? [[
    '出料类型', props.lockQualityStatus ? (scrapIssue.value ? '报废料' : '合格料') : null,
    props.lockQualityStatus ? undefined : 'qualityStatus',
  ] as [string, string | null, string?]] : []),
  ...(props.assignment ? [['工人', workerName.value], ['工艺', pieceworkProcess.value]] as [string, string | null, string?][] : []),
  ['产品', `${props.order.factory_code} · ${props.order.product_name}`],
  ['物料', issueMaterial.value],
  ...(sourceUnits.value > 1 ? [['上游用量', `${(quantity.value || 0) * sourceUnits.value}（每件 ${sourceUnits.value}）`] as [string, string | null, string?]] : []),
  ['交接', null, 'handoff'],
  ...(transferringToWarehouse.value ? [['加工状态', null, 'processingStatus'] as [string, string | null, string?]] : []),
  ...(requiresQualitySource.value ? [['来源部门', null, 'qualitySource'] as [string, string | null, string?]] : []),
  ['备注', null, 'note'],
])
const draftFields = computed<[string, string | null][]>(() => [
  ...(props.order.requires_inspection ? [['出料类型', scrapIssue.value ? '报废料' : '合格料'] as [string, string | null]] : []),
  ...(props.assignment ? [['磨房工人', workerName.value.trim()] as [string, string | null]] : []),
  ...(props.assignment ? [['工艺', pieceworkProcess.value.trim()] as [string, string | null]] : []),
  ['产品', `${props.order.factory_code} · ${props.order.product_name}`],
  ['物料', issueMaterial.value],
  ['交接', `${props.order.department_name} -> ${issueDestination.value}，出料 ${quantity.value ?? ''}`],
  ...(sourceUnits.value > 1 ? [['上游用量', `${(quantity.value || 0) * sourceUnits.value}（每件 ${sourceUnits.value}）`] as [string, string | null]] : []),
  ...(transferringToWarehouse.value ? [['加工状态', processingStatus.value.trim()] as [string, string | null]] : []),
  ...(requiresQualitySource.value ? [['来源部门', qualitySource.value ? qualitySourceName(qualitySource.value.name) : ''] as [string, string | null]] : []),
  ['备注', note.value.trim()],
])
const scanFields = computed<DocumentScanField[]>(() => [
  ['计划号', props.order.plan_no], ['版本', props.order.version_value], ...draftFields.value,
])
function validateProcessing() {
  if (requiresProcessing.value && !processingStatus.value.trim()) { saveError.value = '请填写加工状态'; return false }
  if (requiresQualitySource.value && !qualitySource.value) { saveError.value = '请选择有可追溯余量的来源部门'; return false }
  return true
}
async function printDraft() {
  if (!auth.hasPermission('document:print') || printing.value || saving.value || !draftSheet.value?.element) return
  if (!Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1
    || (!scrapIssue.value && options.value?.targets.length && !target.value)) {
    saveError.value = '请选择交接去向并输入正整数数量'; return
  }
  if (!validateProcessing()) return
  printing.value = true
  try { await printElement(draftSheet.value.element, documentTitle.value) }
  catch (cause) { if (active) ElMessage.error(cause instanceof Error ? cause.message : '打印失败，请重试') }
  finally { if (active) printing.value = false }
}
function openPrint(movement: DepartmentMovement) {
  if (movement.direction !== 'issue' || (!movement.ticket_no && movement.quality_status !== 'scrap')) return
  printMovement.value = { ...movement, plan_no: props.order.plan_no, factory_code: props.order.factory_code,
    product_name: props.order.product_name, department_name: props.order.department_name }
}
function closePrint() { printMovement.value = undefined; if (props.direction) visible.value = false }
const noteRequired = computed(() => props.direction === 'receipt' && props.ticket !== undefined
  && quantity.value !== undefined && quantity.value < props.ticket.quantity)
const quantityMax = computed(() => {
  let available: bigint | undefined
  if (props.direction === 'receipt' && props.ticket) available = BigInt(props.ticket.quantity)
  if (props.direction === 'issue' && options.value) {
    const remaining = scrapIssue.value ? options.value.available_scrap_quantity : options.value.available_issue_quantity
    available = remaining === null ? BigInt(Number.MAX_SAFE_INTEGER) : BigInt(remaining)
    if (requiresQualitySource.value && qualitySource.value) {
      const sourceQuantity = BigInt(qualitySource.value.available_quantity)
      if (sourceQuantity < available) available = sourceQuantity
    }
    available = (available > BigInt(Number.MAX_SAFE_INTEGER) ? BigInt(Number.MAX_SAFE_INTEGER) : available) / BigInt(sourceUnits.value)
  }
  if (available === undefined) return 0
  return Number(available < 0n ? 0n : available > BigInt(Number.MAX_SAFE_INTEGER) ? BigInt(Number.MAX_SAFE_INTEGER) : available)
})
const issueQuantityPlaceholder = computed(() => {
  if (!options.value || optionLoading.value || optionError.value) return ''
  const available = !scrapIssue.value && options.value.available_issue_quantity === null ? '不限' : quantityMax.value
  return `可出料 ${available}${selectedTarget.value?.is_finished ? ' 件成品' : ''}`
})
async function loadOptions() {
  optionLoading.value = true; optionError.value = ''
  try {
    const result = await queryHandoffOptions(props.order.id, props.assignment?.id, props.direction === 'issue' ? props.component?.material_node_id : undefined)
    if (!active) return
    options.value = result
    if (result.freeze_to_warehouse && props.direction === 'issue') {
      target.value = undefined
    }
    if (props.direction === 'issue' && !scrapIssue.value && result.targets.length === 1) target.value = result.targets[0]!.id
  } catch (cause) {
    if (active) optionError.value = getApiErrorDetail(cause)?.message || '来料及去向加载失败'
  } finally { if (active) optionLoading.value = false }
}

async function load() {
  const current = ++revision
  loading.value = true
  error.value = ''
  try {
    const result = await queryDepartmentMovements(props.order.id, page.value, props.component?.material_node_id, props.assignment?.id, timeQuery.value)
    if (!active || current !== revision) return
    rows.value = result.data
    total.value = result.total
  } catch (cause) {
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '流水加载失败'
  } finally { if (active && current === revision) loading.value = false }
}

async function save() {
  if (props.direction === 'issue' && !auth.hasPermission(issueGrant.value)) return
  if (saving.value || printing.value || saved.value || !props.direction) return
  if (!options.value || optionLoading.value || optionError.value) return
  if (props.direction === 'receipt' && (!props.ticket || !props.ticket.can_receive)) { saveError.value = '到料必须通过发给本部门的可接收交接票登记'; return }
  if (!Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value <= 0) {
    saveError.value = '请输入正整数数量'
    return
  }
  if (props.direction === 'receipt' && props.ticket && BigInt(props.ticket.received_quantity) > 0n) {
    saveError.value = '此交接票已登记到料，不能再次登记'
    return
  }
  if (quantity.value > quantityMax.value) {
    saveError.value = props.direction === 'issue' ? `出料数量不能超过可出料数量 ${quantityMax.value}` : `到料数量不能超过票面数量 ${quantityMax.value}`
    return
  }
  if (noteRequired.value && !note.value.trim()) {
    saveError.value = '登记到料数量小于交接票数量，必须填写备注'
    return
  }
  if (props.direction === 'issue' && !scrapIssue.value && options.value.targets.length && !target.value) { saveError.value = '请选择出料去向'; return }
  if (!validateProcessing()) return
  const value: Omit<DepartmentMovementInput, 'request_id'> = {
    processing_status: transferringToWarehouse.value ? processingStatus.value.trim() || null : null,
    freeze_to_warehouse: freezeTransfer.value,
    source_department_code: requiresQualitySource.value ? qualitySource.value?.code ?? null : null,
    assignment_id: props.direction === 'issue' ? props.assignment?.id ?? null : null,
    quality_status: qualityStatus.value,
    direction: props.direction, quantity: quantity.value * sourceUnits.value, note: note.value.trim(),
    receipt_source: props.direction === 'receipt' ? (props.ticket?.kind === 'warehouse' ? 'warehouse' : 'ticket') : null,
    ticket_id: props.direction === 'receipt' && props.ticket?.kind !== 'warehouse' ? props.ticket?.id ?? null : null,
    warehouse_pick_id: props.direction === 'receipt' && props.ticket?.kind === 'warehouse' ? props.ticket.source_record_id! : null,
    input_material_node_id: null,
    output_material_node_id: props.direction === 'issue' ? props.component?.material_node_id ?? null : null,
    target_work_order_id: props.direction === 'issue' && !scrapIssue.value ? target.value ?? null : null,
  }
  if (!pending || JSON.stringify({ ...pending, request_id: undefined }) !== JSON.stringify(value)) {
    pending = { ...value, request_id: crypto.randomUUID() }
  }
  saving.value = true
  saveError.value = ''
  try {
    const result = props.direction === 'issue'
      ? await createHandoff(props.order.id, pending)
      : await recordDepartmentMovement(props.order.id, pending)
    if (!active) return
    saved.value = true
    ElMessage.success(props.direction === 'issue' ? `交接票 ${result.ticket_no} 已创建，请到物料交接确认` : '到料已登记')
    emit('changed')
    visible.value = false
  } catch (cause) {
    if (active) saveError.value = getApiErrorDetail(cause)?.message || '登记失败，请重试；相同内容重试不会重复记账'
  } finally { if (active) saving.value = false }
}

function beforeClose(done: () => void) { if (!saving.value && !printing.value) done() }
onMounted(() => { if (props.direction) void loadOptions(); else void load() })
onBeforeUnmount(() => { active = false; revision += 1 })
function movementIdentity(row: DepartmentMovement) { return { ...row, factory_code: props.order.factory_code, product_name: props.order.product_name } }
</script>

<template>
  <ElDialog :class="{ 'handoff-document-dialog': !!direction }" v-model="visible" :title="title" :width="direction ? 'min(760px, 96vw)' : 'min(1000px, 96vw)'" align-center :before-close="beforeClose" :close-on-click-modal="!saving && !printing" :close-on-press-escape="!saving && !printing" :show-close="!saving && !printing" @closed="emit('close')">
<div v-if="!direction" class="movement-context card-motion"><span>当前工单</span><h3>{{ order.part_name }}</h3><p><strong>{{ order.plan_no }}</strong><span>{{ order.department_name }}</span></p></div>
    <p v-if="assignment">派工单 PG-{{ String(assignment.id).padStart(8, '0') }} · 工人{{ assignment.worker_name }} · 工艺{{ assignment.process_name }}</p>
    <p v-if="component && !direction">配件：{{ component.part_no }} · {{ component.part_name }}</p>
    <template v-if="direction === 'issue'">
      <ElForm :disabled="saving || printing" @submit.prevent="save()">
        <LoadErrorAlert :message="optionError" :loading="optionLoading" @retry="loadOptions" />
        <ProductionDocumentSheet :title="documentTitle" :fields="issueFields" :scan-fields="scanFields">
          <template #qualityStatus><ElRadioGroup v-model="qualityStatus"><ElRadioButton value="good">合格料</ElRadioButton><ElRadioButton value="scrap">报废料</ElRadioButton></ElRadioGroup></template>
          <template #handoff>
            <div class="handoff-inputs"><span>{{ order.department_name }} -&gt;</span>
              <span v-if="freezeTransfer || scrapIssue">{{ issueDestination }}</span>
              <ElSelect v-else-if="options?.targets.length" v-model="target" aria-label="接收部门" :disabled="optionLoading" placeholder="选择接收部门"><ElOption v-for="item in options.targets" :key="item.id" :label="item.department_name" :value="item.id"><span>{{ item.label }}</span></ElOption></ElSelect>
              <span v-else>{{ optionLoading || !options ? '加载中' : '终端出料' }}</span><span>，出料</span>
              <ElInputNumber v-model="quantity" aria-label="出料数量" :placeholder="issueQuantityPlaceholder"
                :min="1" :max="Math.max(1, quantityMax)" :precision="0" :disabled="quantityMax <= 0" />
            </div>
          </template>
          <template #processingStatus><ElInput v-model="processingStatus" aria-label="加工状态" maxlength="100" /></template>
          <template #qualitySource>
            <span v-if="warehouseSources.length === 1">{{ qualitySource ? qualitySourceName(qualitySource.name) : '—' }}</span>
            <ElSelect v-else-if="warehouseSources.length" v-model="qualitySourceCode" aria-label="来源部门" placeholder="选择实际来料部门">
              <ElOption v-for="source in warehouseSources" :key="source.code" :value="source.code" :label="`${qualitySourceName(source.name)} · 可用 ${source.available_quantity}`" />
            </ElSelect>
            <span v-else>暂无可追溯余量</span>
          </template>
          <template #note><ElInput v-model="note" aria-label="备注" type="textarea" :rows="3" maxlength="1000" show-word-limit /></template>
        </ProductionDocumentSheet>
        <LoadErrorAlert :message="saveError" title="登记未完成" retry-text="重试" :loading="saving" @retry="save()" />
      </ElForm>
      <div hidden><ProductionDocumentSheet ref="draftSheet" :title="documentTitle" :fields="draftFields" :scan-fields="scanFields" /></div>
    </template>
    <ElForm v-else-if="direction === 'receipt'" label-position="top" :disabled="saved" @submit.prevent="save()">
      <LoadErrorAlert :message="optionError" :loading="optionLoading" @retry="loadOptions" />
      <ActualReceiptSheet v-if="ticket" :ticket="ticket" v-model:quantity="quantity" v-model:note="note" :disabled="saving || saved" />
      <LoadErrorAlert :message="saveError" title="登记未完成" retry-text="重试保存" :loading="saving" @retry="save()" />
    </ElForm>
    <DataTableCard v-if="!direction" embedded>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ResizableTable width-key="planning.work-order-movements" @sort-change="onTimeSort" @filter-change="filterType" v-loading="loading" :data="filteredRows" empty-text="暂无到料或出料流水">
      <ElTableColumn label="类型" column-key="类型" width="90" :filters="typeFilters" :filter-multiple="false"><template #default="{ row }">{{ row.direction === 'receipt' ? '到料' : '出料' }}</template></ElTableColumn>
      <ElTableColumn label="交接" min-width="190"><template #default="{ row }">{{ row.direction === 'receipt' ? `${row.source_department || '无来源到料'} → ${order.department_name}` : `${order.department_name} → ${row.target_department || '终端出料'}` }}</template></ElTableColumn>
      <ElTableColumn prop="display_quantity" label="数量" width="140" />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(movementIdentity(materialRow))[field.key] }}
        </template>
      </ElTableColumn>
      <ElTableColumn prop="actor_username" label="操作人" width="120" />
      <ElTableColumn sortable prop="created_at" label="时间" width="160"  :formatter="formatTimeCell" />
      <ElTableColumn prop="note" label="备注" min-width="180" />

      <ElTableColumn label="关联单号" width="180"><template #default="{ row }"><ElButton v-if="row.ticket_no" link type="primary" @click="traceNumber = row.ticket_no">{{ row.ticket_no }}</ElButton></template></ElTableColumn>
      <ElTableColumn label="操作" width="90"><template #default="{ row }"><ElButton v-if="auth.hasPermission('document:print') && row.direction === 'issue' && (row.ticket_no || row.quality_status === 'scrap')" link type="primary" @click="openPrint(row)">打印</ElButton></template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" layout="prev, pager, next, total" :total="total" @current-change="load" :page-size="50" />
    </DataTableCard>
    <template #footer><ElButton :disabled="saving || printing" @click="visible = false">关闭</ElButton><template v-if="direction === 'issue'"><ElButton v-if="auth.hasPermission(issueGrant)" :disabled="printing || optionLoading || !!optionError || !options || quantityMax <= 0" :loading="saving" @click="save()">创建交接票</ElButton><ElButton v-if="auth.hasPermission('document:print')" type="primary" :disabled="saving || optionLoading || !!optionError || !options" :loading="printing" @click="printDraft">打印</ElButton></template><ElButton v-if="direction === 'receipt'" type="primary" :disabled="saving || saved || optionLoading || !!optionError || !options || quantityMax <= 0" :loading="saving" @click="save()">登记到料</ElButton></template>
  </ElDialog>
  <ProductionDocumentPrintDialog v-if="printMovement && direction !== 'issue'" :document="{ kind: 'issue', record: printMovement }" @close="closePrint" />
<HandoffTraceDialog v-if="traceNumber" :key="traceNumber" :number="traceNumber" @close="traceNumber = undefined" />
</template>

<style scoped>

.el-pagination { margin-top: 16px; justify-content: flex-end; }
.handoff-inputs { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.handoff-inputs .el-select { flex: 1 1 150px; min-width: 130px; }
.handoff-inputs .el-input-number { width: 240px; }
.movement-context { padding: 20px; margin-bottom: 24px; border: 1px solid var(--erp-border); border-radius: 8px; background: var(--erp-surface-muted); }.movement-context > span { font-size: 11px; color: var(--erp-text-muted); }.movement-context h3 { margin: 8px 0; font-size: 20px; font-weight: 600; }.movement-context p { display: flex; flex-wrap: wrap; gap: 16px; margin: 0; font-size: 13px; color: var(--erp-text-secondary); }.movement-context strong { font-weight: 500; }
</style>
