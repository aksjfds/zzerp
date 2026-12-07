<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date())
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { useCompactViewport } from '@/shared/layout/useCompactViewport'

import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import WorkshopAssignmentDialog from './WorkshopAssignmentDialog.vue'
import HandoffTicketsPanel from './HandoffTicketsPanel.vue'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'
import DepartmentLedgerPanel from './DepartmentLedgerPanel.vue'
import { queryProductionDepartments, type ProductionDepartment } from '@/features/production-departments'
import { queryDepartmentWorkOrders, type WorkshopAssignment, type DepartmentWorkOrder, type WorkOrderComponent } from '../api/plans'

const compact = useCompactViewport()
defineExpose({ refresh: () => load() })
const props = defineProps<{ planId?: number; departmentCode?: string; requiresInspection?: boolean; isWarehouse?: boolean; queryOrders?: typeof queryDepartmentWorkOrders; hideHandoffs?: boolean; hideIssue?: boolean; readonlyOperations?: boolean }>()
const qcSchedule = computed(() => props.departmentCode === 'qc' || !!props.requiresInspection)
const authStore = useAuthStore()
const movementDirection = ref<'receipt' | 'issue'>()
const movementOrder = ref<DepartmentWorkOrder | null>(null)
const movementComponent = ref<WorkOrderComponent>()
const movementAssignment = ref<WorkshopAssignment>()
const assigning = ref<DepartmentWorkOrder>()
const ledgerOrder = ref<DepartmentWorkOrder>()
function assignmentSaved() { assigning.value = undefined; movementChanged() }
const ticketsPanel = ref<InstanceType<typeof HandoffTicketsPanel>>()
function movementChanged() { void load(); void ticketsPanel.value?.refresh() }
function canOperate(order: DepartmentWorkOrder, permission: string) {
  const user = authStore.user
  return !!user?.operation_codes.includes(order.department_code)
    && (!user.execution_target_codes || user.execution_target_codes.includes(order.execution_target_code))
    && authStore.hasPermission(permission)
}
function issuePermission(row: WorkOrderRow) {
  if (row.is_frozen || row.plan_status === 'completed') return 'transfer:create'
  return row.assignment ? 'grinding:assignment-issue' : 'handoff:create'
}
function openMovement(order: DepartmentWorkOrder, direction?: 'receipt' | 'issue', component?: WorkOrderComponent, assignment?: WorkshopAssignment) {
  if (!direction && !component && !assignment) { ledgerOrder.value = order; return }
  movementOrder.value = order
  movementDirection.value = direction
  movementComponent.value = component
  movementAssignment.value = assignment
}
const departments = ref<ProductionDepartment[]>([])
const rows = ref<DepartmentWorkOrder[]>([])
type WorkOrderRow = DepartmentWorkOrder & { row_key: string; component?: WorkOrderComponent; assignment?: WorkshopAssignment; children?: WorkOrderRow[] }
const tableRows = computed<WorkOrderRow[]>(() => rows.value.map(order => ({
  ...order, row_key: `order:${order.id}`,
  children: order.department_code === 'grinding' ? undefined : order.assignments.length ? order.assignments.map(assignment => ({
    ...order, row_key: `order:${order.id}:assignment:${assignment.id}`, assignment,
  })) : order.components.length ? order.components.map(component => ({
    ...order, row_key: `order:${order.id}:part:${component.material_node_id}`, component,
  })) : undefined,
})))
function compareIssueCompletion(left: WorkOrderRow, right: WorkOrderRow) {
  const difference = BigInt(left.issued_quantity) * BigInt(right.plan_quantity)
    - BigInt(right.issued_quantity) * BigInt(left.plan_quantity)
  return difference < 0n ? -1 : difference > 0n ? 1 : 0
}
function handleSortChange(event: Parameters<typeof onTimeSort>[0]) {
  onTimeSort(event.prop === 'issue_completion' ? { order: null } : event)
}
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const departmentError = ref('')
const departmentLoading = ref(false)
const filters = reactive({ department_code: '', plan_no: '' })
let active = true
let revision = 0

async function loadDepartments() {
  departmentLoading.value = true
  departmentError.value = ''
  try {
    const result = await queryProductionDepartments()
    if (active) departments.value = result.filter(item => !item.is_warehouse)
  } catch (cause) {
    if (active) departmentError.value = getApiErrorDetail(cause)?.message || '生产部门加载失败'
  } finally { if (active) departmentLoading.value = false }
}
async function load() {
  const current = ++revision
  loading.value = true
  error.value = ''
  try {
    const result = await (props.queryOrders ?? queryDepartmentWorkOrders)({
      page: page.value, department_code: props.departmentCode || filters.department_code || undefined,
      plan_id: props.planId, search: filters.plan_no.trim() || undefined, ...timeQuery.value,
    })
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50))
      await load()
      return
    }
    rows.value = result.data
    total.value = result.total
  } catch (cause) {
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '生产安排加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
function search() { page.value = 1; void load() }
function clear() {
  Object.assign(filters, { department_code: '', plan_no: '' })
  search()
}
onMounted(() => { if (!props.departmentCode) void loadDepartments(); void load() })
watch(() => props.departmentCode, () => { rows.value = []; total.value = 0; search() })
onBeforeUnmount(() => { active = false; revision += 1 })

const localRows = localComputed(() => localFilter(tableRows.value, filters.plan_no, ['plan_no', 'factory_code', 'product_name', 'part_name', 'part_no'], row => !filters.department_code || !!departments.value.find(dept => dept.code === filters.department_code)?.operation_codes.includes(row.department_code)))
function workOrderIdentity(row: WorkOrderRow) {
  if (row.assignment) return undefined
  return { ...row, part_no: row.component?.part_no ?? row.part_no, part_name: row.component?.part_name ?? row.part_name, is_finished: row.department_code === 'finished' }
}
</script>

<template>
  <div class="department-panels">
    <HandoffTicketsPanel v-if="!planId && !hideHandoffs" ref="ticketsPanel" :department-code="departmentCode" @changed="load" />
  <DataTableCard class="work-orders-card" v-model:search="filters.plan_no" search-placeholder="计划号 / 产品 / 配件" @search="search" @reset-search="clear" :search-loading="loading">
<template #title>生产安排</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>

<template #before-filters>

    <LoadErrorAlert :message="departmentError" :loading="departmentLoading" @retry="loadDepartments" />
    </template>
<template #filters><ElFormItem v-if="!departmentCode" ><ElSelect aria-label="部门" v-model="filters.department_code" clearable placeholder="部门" :loading="departmentLoading" :disabled="departmentLoading || !!departmentError" ><ElOption v-for="department in departments" :key="department.code" :label="department.name" :value="department.code" /></ElSelect></ElFormItem></template>

    <LoadErrorAlert v-if="error" :message="error" :loading="loading" @retry="load" />
    <ResizableTable width-key="planning.department-work-orders" @sort-change="handleSortChange" v-loading="loading" :data="localRows" row-key="row_key" default-expand-all stripe empty-text="暂无生产安排">
      <ElTableColumn class-name="data-reference" prop="plan_no" label="计划号" width="160">
        <template #default="{ row }"><span>{{ row.component || row.assignment ? '' : row.plan_no }}</span></template>
      </ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          <template v-if="field.key === 'name'">{{ materialIdentity(workOrderIdentity(materialRow)).name }}<span v-if="materialRow.assignment">派工单 PG-{{ String(materialRow.assignment.id).padStart(8, '0') }}</span><span v-else-if="!materialRow.component && materialRow.department_occurrence > 1"> · 第{{ materialRow.department_occurrence }}次</span></template>
          <template v-else>{{ materialIdentity(workOrderIdentity(materialRow))[field.key] }}</template>
        </template>
      </ElTableColumn>

      <ElTableColumn label="已出料/计划数" prop="issue_completion" sortable :sort-method="compareIssueCompletion" width="180">
        <template #default="{ row }">
          <ElTooltip placement="top" effect="light">
            <template #content>
              <div>已到料 {{ row.assignment || (!row.component && row.components.length && !(qcSchedule && row.requires_inspection)) ? '—' : row.component?.received_quantity ?? row.received_quantity }}</div>
              <div v-if="qcSchedule && row.requires_inspection" class="quality-counts" :aria-label="`合格 ${row.good_quantity}，报废 ${row.scrap_quantity}，返修 ${row.rework_quantity}，遗失 ${row.lost_quantity}`">
                <span class="quality-good">合格 {{ row.good_quantity }}</span><span class="quality-divider">/</span>
                <span class="quality-scrap">报废 {{ row.scrap_quantity }}</span><span class="quality-divider">/</span>
                <span class="quality-rework">返修 {{ row.rework_quantity }}</span><span class="quality-divider">/</span>
                <span class="quality-scrap">遗失 {{ row.lost_quantity }}</span>
              </div>
            </template>
            <span class="movement-counts">
              <span class="issue-count">{{ row.assignment ? row.assignment.issued_quantity : row.component ? '—' : row.issued_quantity }}</span>
              <span class="count-divider">/</span>
              <span class="plan-count">{{ row.assignment ? '—' : row.component?.required_quantity ?? row.plan_quantity }}</span>
            </span>
          </ElTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn sortable prop="scheduled_date" label="交料日期" width="120"><template #default="{ row }">
        <ElTag v-if="!row.component && !row.assignment && row.is_frozen" type="danger" size="small">冻结</ElTag>
        <span v-else>{{ row.assignment ? `工艺${row.assignment.process_name}` : row.component ? '' : row.scheduled_date || '' }}<ElTag v-if="!row.component && !row.assignment && !row.scheduled_date" type="warning" size="small">未安排</ElTag><ElTag v-if="!row.component && !row.assignment && row.scheduled_date && row.scheduled_date < today && BigInt(row.requires_inspection ? row.good_quantity : row.issued_quantity) < BigInt(row.plan_quantity)" type="danger" size="small">逾期</ElTag></span>
      </template></ElTableColumn>
      <ElTableColumn label="工序" prop="department_name" min-width="90"><template #default="{ row }">{{ !row.assignment && !row.component ? row.department_name : '' }}</template></ElTableColumn>
      <ElTableColumn label="上游/下游" min-width="220"><template #default="{ row }"><span v-if="row.assignment">{{ row.assignment.workshop_name }} · 工人{{ row.assignment.worker_name }}</span><span v-else-if="row.department_code === 'assembly'">{{ (row.component ? row.component.upstream_departments : row.downstream_departments).join('、') || '—' }}</span><span v-else-if="!row.component">{{ row.upstream_departments.join('、') || '—' }} / {{ row.downstream_departments.join('、') || '—' }}</span></template></ElTableColumn>
      <ElTableColumn v-if="!qcSchedule && rows.some(row => row.requires_inspection)" label="合格/报废/返修/遗失" min-width="220"><template #default="{ row }"><span v-if="row.requires_inspection" class="quality-counts" :aria-label="`合格 ${row.good_quantity}，报废 ${row.scrap_quantity}，返修 ${row.rework_quantity}，遗失 ${row.lost_quantity}`"><span class="quality-good" title="合格">{{ row.good_quantity }}</span><span class="quality-divider">/</span><span class="quality-scrap" title="报废">{{ row.scrap_quantity }}</span><span class="quality-divider">/</span><span class="quality-rework" title="返修">{{ row.rework_quantity }}</span><span class="quality-divider">/</span><span class="quality-scrap" title="遗失">{{ row.lost_quantity }}</span></span></template></ElTableColumn>

      <ElTableColumn label="操作" width="190" :fixed="compact ? false : 'right'"><template #default="{ row }">
        <ElButton v-if="!readonlyOperations && !row.component && !row.assignment && row.supports_workshop_assignment && canOperate(row, 'grinding:assign')" link type="primary" :disabled="row.plan_status !== 'confirmed' || row.is_frozen" @click="assigning = row">派工</ElButton>
        <ElButton v-if="!readonlyOperations && !hideIssue && !row.component && canOperate(row, issuePermission(row)) && row.can_issue" link type="primary" :disabled="!['confirmed', 'completed'].includes(row.plan_status) || (row.assignment && BigInt(row.assignment.remaining_quantity) <= 0n)" @click="openMovement(row, 'issue', undefined, row.assignment)">出料</ElButton>
        <ElButton v-if="authStore.hasPermission('ledger:view')" link type="primary" @click="openMovement(row, undefined, row.component, row.assignment)">{{ readonlyOperations ? '流水' : row.component ? '到料流水' : '流水' }}</ElButton>
      </template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" class="pagination" layout="prev, pager, next, total" :total="total" @current-change="load" :page-size="50" />
    <WorkshopAssignmentDialog v-if="assigning" :order="assigning" @close="assigning = undefined" @saved="assignmentSaved" />
    <ElDialog v-if="ledgerOrder" :model-value="true" title="工单流水" width="min(1100px, 96vw)" align-center @closed="ledgerOrder = undefined">
      <DepartmentLedgerPanel :department-code="ledgerOrder.department_code" :work-order-id="ledgerOrder.id" readonly />
    </ElDialog>
    <DepartmentMovementDialog v-if="movementOrder" :key="`${movementOrder.id}:${movementDirection}:${movementComponent?.material_node_id || ''}:${movementAssignment?.id || ''}`" :order="movementOrder" :direction="movementDirection" :component="movementComponent" :assignment="movementAssignment" @close="movementOrder = null" @changed="movementChanged" />

</DataTableCard>
  </div>
</template>

<style scoped>
.department-panels { display: grid; gap: 24px; min-width: 0; }

.pagination { display: flex; justify-content: flex-end; margin-top: 16px; }
.quality-counts { display: inline-flex; flex-wrap: wrap; align-items: baseline; gap: 6px; font-size: 16px; font-weight: 700; font-variant-numeric: tabular-nums; }
.quality-good { color: var(--erp-success-strong); }
.quality-scrap { color: var(--erp-danger-strong); }
.quality-rework { color: var(--erp-warning-strong); }
.quality-divider { color: var(--erp-text-muted); font-size: 13px; font-weight: 400; }
.movement-counts { display: inline-flex; align-items: baseline; gap: 8px; font-variant-numeric: tabular-nums; }
.plan-count { color: var(--erp-primary); font-size: 17px; font-weight: 650; }
.issue-count { color: var(--erp-success-strong); font-size: 19px; font-weight: 750; }
.count-divider { color: var(--erp-text-muted); font-size: 13px; font-weight: 400; }

</style>
