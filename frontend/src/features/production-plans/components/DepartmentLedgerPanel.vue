<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { HandoffTraceDialog } from '@/features/handoff-documents'
const traceNumber = ref<string>()
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import type { MaterialHistoryFilters } from '../api/plans'
import { formatBusinessDateTime, formatTimeCell } from '@/shared/format/dateTime'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryDepartmentLedger, type DepartmentLedgerMovement, type DepartmentLedgerRecord } from '../api/plans'
import ProductionDocumentPrintDialog from './ProductionDocumentPrintDialog.vue'
import IssuedDocumentsDialog from './IssuedDocumentsDialog.vue'
import { revokeOperation } from '../api/operations'
import type { DialogInstance } from 'element-plus'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ departmentCode?: string; active?: boolean; queryLedger?: typeof queryDepartmentLedger; workOrderId?: number; readonly?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const revokePermissions = {
  cleanup_receipt: 'revoke:transfer-receipt', frozen_receipt: 'revoke:transfer-receipt',
  qc_receipt: 'revoke:qc-receipt', qc_assignment: 'revoke:qc-assignment', assignment: 'revoke:grinding-assignment',
  manual_stock: 'revoke:manual-stock', inspection: 'revoke:inspection', rework: 'revoke:repair',
  warehouse: 'revoke:warehouse-issue', outsource: 'revoke:outsource', outsource_return: 'revoke:outsource-return',
  purchase: 'revoke:purchase', purchase_receipt: 'revoke:purchase-receipt', sales: '',
}
function canRevoke(row: DepartmentLedgerRecord) {
  const grant = row.kind === 'movement' ? `revoke:${row.movement?.direction}` : revokePermissions[row.kind]
  return !props.readonly && !!auth.user?.department_code && !!grant && auth.hasPermission(grant)
}
const rows = ref<DepartmentLedgerRecord[]>([])
const printRecord = ref<DepartmentLedgerMovement>()
const documentsVisible = ref(false)
const total = ref(0), page = ref(1), loading = ref(false), error = ref('')
const selected = ref<DepartmentLedgerRecord>(), reason = ref(''), saving = ref(false), saveError = ref('')
const planNo = ref('')
const appliedFilters = ref<MaterialHistoryFilters>({})
function search() {
  appliedFilters.value = { search: planNo.value.trim() }
  page.value = 1; void load()
}
function resetSearch() { planNo.value = ''; search() }
let active = true, revision = 0
defineExpose({ refresh: () => load() })
function print(row: DepartmentLedgerRecord) { if (row.movement && !row.revoked_at) printRecord.value = row.movement }
function rowKey(row: DepartmentLedgerRecord) { return `${row.kind}:${row.id}` }
function openRevoke(row: DepartmentLedgerRecord) {
  if (!canRevoke(row) || !row.can_revoke || saving.value) return
  selected.value = row; reason.value = ''; saveError.value = ''
}
function closeRevoke() { if (!saving.value) selected.value = undefined }
function visibilityChanged(value: boolean) { if (!value) closeRevoke() }
async function saveRevoke() {
  if (!selected.value || !selected.value.can_revoke || saving.value) return
  if (!reason.value.trim()) { saveError.value = '请填写撤回原因'; return }
  saving.value = true; saveError.value = ''
  try {
    await revokeOperation(selected.value, reason.value.trim())
    if (!active) return
    selected.value = undefined; emit('changed'); await load()
  } catch (cause) {
    if (active) {
      const detail = getApiErrorDetail(cause)
      saveError.value = detail?.message || '撤回失败'
      if (selected.value && ['operation_has_followup', 'revoke_plan_closed', 'revoke_department_denied', 'revoke_operator_required'].includes(detail?.code || '')) {
        selected.value.can_revoke = false; selected.value.revoke_blocker = saveError.value
        await load()
      }
    }
  }
  finally { if (active) saving.value = false }
}
async function load() {
  const current = ++revision
  loading.value = true; error.value = ''
  try {
    const result = await (props.queryLedger ?? queryDepartmentLedger)(page.value, props.departmentCode, undefined, props.workOrderId, { ...appliedFilters.value, ...timeQuery.value })
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value-1)*50) {
      page.value = Math.max(1,Math.ceil(result.total/50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
  } catch (cause) {
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '部门流水加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
onMounted(load)
watch(() => props.active, value => { if (value) void load() })
onBeforeUnmount(() => { active = false; revision += 1 })

const selectedType = ref<string>()
const typeFilters = computed(() => Array.from(new Set(rows.value.map(row => row.label)), label => ({ text: label, value: label })))
function filterType(filters: Record<string, string[]>) { selectedType.value = filters['类型']?.[0] }
const localRows = localComputed(() => localFilter(rows.value, planNo.value, ['order_no', 'plan_no', 'product', 'material'],
  row => !selectedType.value || row.label === selectedType.value))
</script>
<template>
  <DataTableCard class="ledger-card" v-model:search="planNo" search-placeholder="订单号 / 计划号 / 产品 / 配件" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>{{ workOrderId ? '工单物料与派工流水' : '部门物料流水' }}</template>
<template #actions><ElButton v-if="!workOrderId && auth.hasPermission('document:print')" @click="documentsVisible = true">交接单据</ElButton>
<ElButton :loading="loading" @click="load">刷新</ElButton></template>

<template #before-filters>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    </template>


    <ResizableTable :width-key="`planning.ledger.${workOrderId ? 'work-order' : 'department'}`" @sort-change="onTimeSort" @filter-change="filterType" v-loading="loading" :data="localRows" :row-key="rowKey" empty-text="暂无部门流水">
      <ElTableColumn label="类型" column-key="类型" width="120" :filters="typeFilters" :filter-multiple="false">
        <template #default="{ row }"><span>{{ row.label }}</span><ElTag v-if="row.revoked_at" class="revoked-tag" type="info" size="small">已撤回</ElTag></template>
      </ElTableColumn>
      <ElTableColumn label="交接" min-width="190">
        <template #default="{ row }">{{ row.handoff }}</template>
      </ElTableColumn>
      <ElTableColumn class-name="data-metric" prop="quantity" label="数量" width="90" />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>

      <ElTableColumn class-name="data-reference" label="订单号 / 计划号" min-width="160"><template #default="{ row }">{{ row.order_no || row.plan_no }}</template></ElTableColumn>
      <ElTableColumn prop="actor_username" label="操作人" width="120" />
      <ElTableColumn sortable class-name="data-secondary" prop="created_at" label="时间" width="160"  :formatter="formatTimeCell" />
      <ElTableColumn label="关联单号" width="180"><template #default="{ row }"><ElButton v-for="number in row.ticket_nos" :key="number" link type="primary" @click="traceNumber = number">{{ number }}</ElButton></template></ElTableColumn>
      <ElTableColumn label="操作" width="130"><template #default="{ row }">
        <ElButton v-if="auth.hasPermission('document:print') && !row.revoked_at && row.movement?.direction === 'issue' && (row.movement.ticket_no || row.movement.quality_status === 'scrap')" link type="primary" @click="print(row)">打印</ElButton>
        <ElButton v-else-if="auth.hasPermission('document:print') && row.kind === 'sales'" link type="primary" @click="traceNumber = row.ticket_nos[0]">打印</ElButton>
        <span v-if="canRevoke(row)" :title="row.revoke_blocker || ''"><ElButton link type="danger" :disabled="saving || !row.can_revoke" @click="openRevoke(row)">撤回</ElButton></span>
      </template></ElTableColumn>
      <ElTableColumn class-name="data-secondary" label="备注" min-width="240"><template #default="{ row }">{{ row.note }}<div v-if="row.revoked_at" class="revocation-meta"><strong>撤回：{{ row.revoke_reason }}</strong><div>{{ row.revoked_by }} · {{ formatBusinessDateTime(row.revoked_at) }}</div></div></template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="total" @current-change="load" :page-size="50" layout="prev, pager, next, total" />
    <ProductionDocumentPrintDialog v-if="printRecord" :document="{ kind: 'issue', record: printRecord }" @close="printRecord = undefined" />
    <IssuedDocumentsDialog v-if="documentsVisible" :department-code="departmentCode" @close="documentsVisible = false" />
    <ElDialog ref="modalDialog" :model-value="!!selected" title="撤回操作" width="min(480px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @update:model-value="visibilityChanged">
      <template v-if="selected"><div class="revoke-context"><strong>{{ selected.label }} · {{ selected.quantity }}</strong><div>{{ selected.product }}</div><div>{{ selected.material }} · {{ selected.plan_no }}</div></div>
        <ElForm label-position="top" :disabled="saving" @submit.prevent="saveRevoke"><ElFormItem label="撤回原因" required><ElInput v-model="reason" type="textarea" :rows="3" maxlength="1000" /></ElFormItem></ElForm>
        <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" show-icon />
      </template>
      <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton><ElButton type="danger" :loading="saving" :disabled="!selected?.can_revoke" @click="saveRevoke">确认撤回</ElButton></template>
    </ElDialog>

</DataTableCard>
<HandoffTraceDialog v-if="traceNumber" :key="traceNumber" :number="traceNumber" @close="traceNumber = undefined" />
</template>
<style scoped>

p { color: var(--erp-text-secondary); font-size: 14px; }
.el-pagination { margin-top: 16px; justify-content: flex-end; }
.revoked-tag { margin-left: 6px; }
.revocation-meta { color: var(--erp-text-secondary); font-size: 12px; margin-top: 6px; }
.revoke-context { display: grid; gap: 8px; margin-bottom: 20px; }
</style>
