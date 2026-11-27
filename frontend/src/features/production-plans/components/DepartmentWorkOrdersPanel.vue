<script setup lang="ts">
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date())
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { useCompactViewport } from '@/shared/layout/useCompactViewport'

import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import GrindingAssignmentDialog from './GrindingAssignmentDialog.vue'
import HandoffTicketsPanel from './HandoffTicketsPanel.vue'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'
import DepartmentLedgerPanel from './DepartmentLedgerPanel.vue'
import { queryProductionDepartments, type ProductionDepartment } from '@/features/production-departments'
import { queryDepartmentWorkOrders, type GrindingAssignment, type DepartmentWorkOrder, type WorkOrderComponent } from '../api/plans'

const compact = useCompactViewport()
defineExpose({ refresh: () => load() })
const props = defineProps<{ planId?: number; departmentCode?: string; requiresInspection?: boolean; isWarehouse?: boolean; queryOrders?: typeof queryDepartmentWorkOrders; hideHandoffs?: boolean; hideIssue?: boolean; readonlyOperations?: boolean }>()
const qcSchedule = computed(() => props.departmentCode === 'qc' || !!props.requiresInspection)
const authStore = useAuthStore()
const movementDirection = ref<'receipt' | 'issue'>()
const movementOrder = ref<DepartmentWorkOrder | null>(null)
const movementComponent = ref<WorkOrderComponent>()
const movementAssignment = ref<GrindingAssignment>()
const assigning = ref<DepartmentWorkOrder>()
const ledgerOrder = ref<DepartmentWorkOrder>()
function assignmentSaved() { assigning.value = undefined; movementChanged() }
const ticketsPanel = ref<InstanceType<typeof HandoffTicketsPanel>>()
function movementChanged() { void load(); void ticketsPanel.value?.refresh() }
function canOperate(order: DepartmentWorkOrder) {
  return authStore.user?.department_code === order.department_code
    && authStore.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)
}
function openMovement(order: DepartmentWorkOrder, direction?: 'receipt' | 'issue', component?: WorkOrderComponent, assignment?: GrindingAssignment) {
  if (!direction && ['grinding', 'qc'].includes(order.department_code)) { ledgerOrder.value = order; return }
  movementOrder.value = order
  movementDirection.value = direction
  movementComponent.value = component
  movementAssignment.value = assignment
}
const departments = ref<ProductionDepartment[]>([])
const rows = ref<DepartmentWorkOrder[]>([])
type WorkOrderRow = DepartmentWorkOrder & { row_key: string; component?: WorkOrderComponent; assignment?: GrindingAssignment; children?: WorkOrderRow[] }
const tableRows = computed<WorkOrderRow[]>(() => rows.value.map(order => ({
  ...order, row_key: `order:${order.id}`,
  children: order.department_code === 'grinding' ? undefined : order.assignments.length ? order.assignments.map(assignment => ({
    ...order, row_key: `order:${order.id}:assignment:${assignment.id}`, assignment,
  })) : order.components.length ? order.components.map(component => ({
    ...order, row_key: `order:${order.id}:part:${component.material_node_id}`, component,
  })) : undefined,
})))
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const departmentError = ref('')
const departmentLoading = ref(false)
const dates = ref<[string, string]>()
const filters = reactive({ department_code: '', plan_no: '', product_keyword: '' })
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
  rows.value = []
  loading.value = true
  error.value = ''
  try {
    const result = await (props.queryOrders ?? queryDepartmentWorkOrders)({
      page: page.value, department_code: props.departmentCode || filters.department_code || undefined,
      plan_id: props.planId, plan_no: filters.plan_no.trim() || undefined,
      product_keyword: filters.product_keyword.trim() || undefined, date_from: dates.value?.[0], date_to: dates.value?.[1],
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
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '部门生产安排加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
function search() { page.value = 1; void load() }
function clear() {
  dates.value = undefined
  Object.assign(filters, { department_code: '', plan_no: '', product_keyword: '' })
  search()
}
onMounted(() => { if (!props.departmentCode) void loadDepartments(); void load() })
watch(() => props.departmentCode, search)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>

<template>
  <div class="department-panels">
    <HandoffTicketsPanel v-if="!planId && !hideHandoffs" ref="ticketsPanel" :department-code="departmentCode" @changed="load" />
  <DataTableCard class="work-orders-card">
<template #title>部门生产安排</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>

<template #before-filters>

    <LoadErrorAlert :message="departmentError" :loading="departmentLoading" @retry="loadDepartments" />
    </template>
<template #filters><SearchFilters @submit.prevent="search">
      <ElFormItem><ElInput aria-label="计划号" v-model="filters.plan_no" clearable maxlength="200" placeholder="计划号" /></ElFormItem>
      <ElFormItem><ElInput aria-label="产品" v-model="filters.product_keyword" clearable placeholder="产品 / 配件" maxlength="200" /></ElFormItem>
      <ElFormItem><ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" clearable /></ElFormItem>
      <ElFormItem v-if="!departmentCode" ><ElSelect aria-label="部门" v-model="filters.department_code" clearable placeholder="部门" :loading="departmentLoading" :disabled="departmentLoading || !!departmentError" ><ElOption v-for="department in departments" :key="department.code" :label="department.name" :value="department.code" /></ElSelect></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="clear">重置</ElButton></ElFormItem>
    </SearchFilters></template>

    <LoadErrorAlert v-if="error" :message="error" :loading="loading" @retry="load" />
    <ElTable v-if="!error" v-table-column-widths="'planning.department-work-orders'" v-loading="loading" :data="tableRows" row-key="row_key" default-expand-all stripe table-layout="auto" empty-text="暂无部门生产安排">
      <ElTableColumn class-name="data-reference" prop="plan_no" label="计划号" min-width="160">
        <template #default="{ row }"><span>{{ row.component || row.assignment ? '' : row.plan_no }}</span></template>
      </ElTableColumn>
      <ElTableColumn class-name="data-primary" label="产品" min-width="220">
        <template #default="{ row }"><span>{{ row.component || row.assignment ? '' : `${row.factory_code} · ${row.product_name} · ${row.version_value}` }}</span></template>
      </ElTableColumn>
      <ElTableColumn class-name="data-primary" label="配件" min-width="260">
        <template #default="{ row }">{{ row.assignment ? `派工单 PG-${String(row.assignment.id).padStart(8, '0')}` : row.component?.part_name ?? row.part_name }}<span v-if="!row.component && !row.assignment && row.department_occurrence > 1"> · 第{{ row.department_occurrence }}次</span></template>
      </ElTableColumn>
      <ElTableColumn class-name="data-metric" label="计划数" min-width="110" align="right">
        <template #default="{ row }">{{ row.assignment ? '—' : row.component?.required_quantity ?? row.plan_quantity }}</template>
      </ElTableColumn>
      <ElTableColumn :label="isWarehouse ? '累计入库/累计领用' : '累计到料/累计出料'" min-width="170" align="right">
        <template #default="{ row }">
          <ElTooltip v-if="qcSchedule && row.requires_inspection" trigger="click" placement="top" effect="light">
            <template #content>
              <div class="quality-counts" :aria-label="`合格 ${row.good_quantity}，报废 ${row.scrap_quantity}，返修 ${row.rework_quantity}，遗失 ${row.lost_quantity}`">
                <span class="quality-good">合格 {{ row.good_quantity }}</span><span class="quality-divider">/</span>
                <span class="quality-scrap">报废 {{ row.scrap_quantity }}</span><span class="quality-divider">/</span>
                <span class="quality-rework">返修 {{ row.rework_quantity }}</span><span class="quality-divider">/</span>
                <span class="quality-scrap">遗失 {{ row.lost_quantity }}</span>
              </div>
            </template>
            <button type="button" class="movement-counts quality-trigger" aria-label="查看合格、报废、返修及遗失数量">
              <span class="receipt-count">{{ row.received_quantity }}</span><span class="count-divider">/</span><span class="issue-count">{{ row.issued_quantity }}</span>
            </button>
          </ElTooltip>
          <span v-else class="movement-counts">
          <span class="receipt-count" title="累计到料">{{ row.assignment || (!row.component && row.components.length) ? '—' : row.component?.received_quantity ?? row.received_quantity }}</span>
          <span class="count-divider">/</span>
          <span class="issue-count" title="累计出料">{{ row.assignment ? row.assignment.issued_quantity : row.component ? '—' : row.issued_quantity }}</span>
        </span></template>
      </ElTableColumn>
      <ElTableColumn label="交料日期" min-width="140"><template #default="{ row }"><span>{{ row.assignment ? `工艺${row.assignment.process_name}` : row.component ? '' : row.scheduled_date || '' }}<ElTag v-if="!row.component && !row.assignment && !row.scheduled_date" type="warning" size="small">未安排</ElTag><ElTag v-if="!row.component && !row.assignment && row.scheduled_date && row.scheduled_date < today && BigInt(row.requires_inspection ? row.good_quantity : row.issued_quantity) < BigInt(row.plan_quantity)" type="danger" size="small">逾期</ElTag></span></template></ElTableColumn>
      <ElTableColumn label="上游/下游" min-width="220"><template #default="{ row }"><span v-if="row.assignment">工人{{ row.assignment.worker_name }}</span><span v-else-if="row.department_code === 'assembly'">{{ (row.component ? row.component.upstream_departments : row.downstream_departments).join('、') || '—' }}</span><span v-else-if="!row.component">{{ row.upstream_departments.join('、') || '—' }} / {{ row.downstream_departments.join('、') || '—' }}</span></template></ElTableColumn>
      <ElTableColumn v-if="!qcSchedule && rows.some(row => row.requires_inspection)" label="合格/报废/返修/遗失" min-width="220"><template #default="{ row }"><span v-if="row.requires_inspection" class="quality-counts" :aria-label="`合格 ${row.good_quantity}，报废 ${row.scrap_quantity}，返修 ${row.rework_quantity}，遗失 ${row.lost_quantity}`"><span class="quality-good" title="合格">{{ row.good_quantity }}</span><span class="quality-divider">/</span><span class="quality-scrap" title="报废">{{ row.scrap_quantity }}</span><span class="quality-divider">/</span><span class="quality-rework" title="返修">{{ row.rework_quantity }}</span><span class="quality-divider">/</span><span class="quality-scrap" title="遗失">{{ row.lost_quantity }}</span></span></template></ElTableColumn>
      
      <ElTableColumn label="操作" min-width="190" :fixed="compact ? false : 'right'"><template #default="{ row }">
        <ElButton v-if="!readonlyOperations && !row.component && !row.assignment && row.department_code === 'grinding' && canOperate(row)" link type="primary" :disabled="row.plan_status !== 'confirmed'" @click="assigning = row">派工</ElButton>
        <ElButton v-if="!readonlyOperations && !hideIssue && !row.component && canOperate(row) && row.can_issue" link type="primary" :disabled="!['confirmed', 'completed'].includes(row.plan_status) || (row.assignment && BigInt(row.assignment.remaining_quantity) <= 0n)" @click="openMovement(row, 'issue', undefined, row.assignment)">出料</ElButton>
        <ElButton link type="primary" @click="openMovement(row, undefined, row.component, row.assignment)">{{ readonlyOperations ? '流水' : row.component ? '到料流水' : '流水' }}</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <ElPagination v-if="!error" v-model:current-page="page" class="pagination" layout="prev, pager, next, total" :total="total" :page-size="50" @current-change="load" />
    <GrindingAssignmentDialog v-if="assigning" :order="assigning" @close="assigning = undefined" @saved="assignmentSaved" />
    <ElDialog v-if="ledgerOrder" :model-value="true" title="工单流水" width="min(1100px, 96vw)" align-center @close="ledgerOrder = undefined">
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
.quality-trigger { padding: 0; border: 0; background: transparent; cursor: pointer; font: inherit; }
.quality-trigger:focus-visible { outline: 2px solid var(--erp-primary); outline-offset: 4px; }
.receipt-count { color: var(--erp-primary); font-size: 17px; font-weight: 650; }
.issue-count { color: var(--erp-success-strong); font-size: 19px; font-weight: 750; }
.count-divider { color: var(--erp-text-muted); font-size: 13px; font-weight: 400; }

</style>
