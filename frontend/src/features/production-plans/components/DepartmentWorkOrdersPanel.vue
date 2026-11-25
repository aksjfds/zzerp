<script setup lang="ts">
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
const filters = reactive({ department_code: '', order_no: '', product_keyword: '' })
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
      plan_id: props.planId, order_no: filters.order_no.trim() || undefined,
      product_keyword: filters.product_keyword.trim() || undefined,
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
  Object.assign(filters, { department_code: '', order_no: '', product_keyword: '' })
  search()
}
onMounted(() => { if (!props.departmentCode) void loadDepartments(); void load() })
watch(() => props.departmentCode, search)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>

<template>
  <div class="department-panels">
    <HandoffTicketsPanel v-if="!planId && !hideHandoffs" ref="ticketsPanel" :department-code="departmentCode" @changed="load" />
  <section class="work-orders-card">
    <div class="collection-heading"><div><h2>部门生产安排</h2></div><ElButton :loading="loading" @click="load">刷新工单</ElButton></div>
    <LoadErrorAlert :message="departmentError" :loading="departmentLoading" @retry="loadDepartments" />
    <ElForm class="query-toolbar" label-position="top" inline @submit.prevent="search">
      <ElFormItem v-if="!departmentCode" label="部门"><ElSelect v-model="filters.department_code" clearable placeholder="全部部门" :loading="departmentLoading" :disabled="departmentLoading || !!departmentError" style="width: 150px"><ElOption v-for="department in departments" :key="department.code" :label="department.name" :value="department.code" /></ElSelect></ElFormItem>
      <ElFormItem label="订单号"><ElInput v-model="filters.order_no" clearable maxlength="200" /></ElFormItem>
      <ElFormItem label="产品"><ElInput v-model="filters.product_keyword" clearable placeholder="厂编或产品名称" maxlength="200" /></ElFormItem>
      <ElFormItem><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="clear">清空</ElButton></ElFormItem>
    </ElForm>
    <LoadErrorAlert v-if="error" :message="error" :loading="loading" @retry="load" />
    <ElTable v-if="!error" v-table-column-widths="'planning.department-work-orders'" v-loading="loading" :data="tableRows" row-key="row_key" default-expand-all stripe table-layout="auto" empty-text="暂无部门生产安排">
      <ElTableColumn class-name="data-primary" label="产品" min-width="220">
        <template #default="{ row }"><span>{{ row.component || row.assignment ? '' : `${row.factory_code} · ${row.product_name}` }}</span></template>
      </ElTableColumn>
      <ElTableColumn class-name="data-primary" label="配件/装配体" min-width="260">
        <template #default="{ row }">{{ row.assignment ? `派工单 PG-${String(row.assignment.id).padStart(8, '0')}` : row.component?.part_name ?? row.part_name }}</template>
      </ElTableColumn>
      <ElTableColumn class-name="data-reference" prop="order_no" label="订单号" min-width="160">
        <template #default="{ row }"><span>{{ row.component || row.assignment ? '' : row.order_no }}</span></template>
      </ElTableColumn>
      <ElTableColumn label="上游/下游" min-width="220"><template #default="{ row }"><span v-if="row.assignment">工人{{ row.assignment.worker_name }}</span><span v-else-if="row.department_code === 'assembly'">{{ (row.component ? row.component.upstream_departments : row.downstream_departments).join('、') || '—' }}</span><span v-else-if="!row.component">{{ row.upstream_departments.join('、') || '—' }} / {{ row.downstream_departments.join('、') || '—' }}</span></template></ElTableColumn>
      <ElTableColumn label="交料日期" min-width="140"><template #default="{ row }"><span>{{ row.assignment ? `工艺${row.assignment.process_name}` : row.component ? '' : row.scheduled_date || '未安排' }}</span></template></ElTableColumn>
      <ElTableColumn class-name="data-metric" label="任务数量" min-width="110" align="right">
        <template #default="{ row }">{{ row.assignment ? '—' : row.component?.required_quantity ?? row.task_quantity }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="requiresInspection || rows.some(row => row.requires_inspection)" :label="qcSchedule ? '合格/报废/返修/遗失 - 累计到料/累计出料' : '合格/报废/返修/遗失'" :min-width="qcSchedule ? 410 : 220"><template #default="{ row }"><span v-if="row.requires_inspection" class="quality-counts" :aria-label="`合格 ${row.good_quantity}，报废 ${row.scrap_quantity}，返修 ${row.rework_quantity}，遗失 ${row.lost_quantity}`"><span class="quality-good" title="合格">{{ row.good_quantity }}</span><span class="quality-divider">/</span><span class="quality-scrap" title="报废">{{ row.scrap_quantity }}</span><span class="quality-divider">/</span><span class="quality-rework" title="返修">{{ row.rework_quantity }}</span><span class="quality-divider">/</span><span class="quality-scrap" title="遗失">{{ row.lost_quantity }}</span></span><span v-if="qcSchedule" class="movement-counts"><span class="count-divider"> - </span><span class="receipt-count" title="累计到料">{{ row.received_quantity }}</span><span class="count-divider">/</span><span class="issue-count" title="累计出料">{{ row.issued_quantity }}</span></span></template></ElTableColumn>
      <ElTableColumn v-if="!qcSchedule" :label="isWarehouse ? '累计入库/累计领用' : '累计到料/累计出料'" min-width="170" align="right">
        <template #default="{ row }"><span class="movement-counts">
          <span class="receipt-count" title="累计到料">{{ row.assignment || (!row.component && row.components.length) ? '—' : row.component?.received_quantity ?? row.received_quantity }}</span>
          <span class="count-divider">/</span>
          <span class="issue-count" title="累计出料">{{ row.assignment ? row.assignment.issued_quantity : row.component ? '—' : row.issued_quantity }}</span>
        </span></template>
      </ElTableColumn>
      <ElTableColumn label="操作" min-width="190" :fixed="compact ? false : 'right'"><template #default="{ row }">
        <ElButton v-if="!readonlyOperations && !row.component && !row.assignment && row.department_code === 'grinding' && canOperate(row)" link type="primary" :disabled="row.plan_status !== 'confirmed'" @click="assigning = row">派工</ElButton>
        <ElButton v-if="!readonlyOperations && !hideIssue && !row.component && canOperate(row) && row.can_issue" link type="primary" :disabled="row.plan_status !== 'confirmed' || (row.assignment && BigInt(row.assignment.remaining_quantity) <= 0n)" @click="openMovement(row, 'issue', undefined, row.assignment)">出料</ElButton>
        <ElButton link type="primary" @click="openMovement(row, undefined, row.component, row.assignment)">{{ readonlyOperations ? '流水' : row.component ? '到料流水' : '流水' }}</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <ElPagination v-if="!error" v-model:current-page="page" class="pagination" layout="prev, pager, next, total" :total="total" :page-size="50" @current-change="load" />
    <GrindingAssignmentDialog v-if="assigning" :order="assigning" @close="assigning = undefined" @saved="assignmentSaved" />
    <ElDialog v-if="ledgerOrder" :model-value="true" title="工单流水" width="min(1100px, 96vw)" align-center @close="ledgerOrder = undefined">
      <DepartmentLedgerPanel :department-code="ledgerOrder.department_code" :work-order-id="ledgerOrder.id" readonly />
    </ElDialog>
    <DepartmentMovementDialog v-if="movementOrder" :key="`${movementOrder.id}:${movementDirection}:${movementComponent?.material_node_id || ''}:${movementAssignment?.id || ''}`" :order="movementOrder" :direction="movementDirection" :component="movementComponent" :assignment="movementAssignment" @close="movementOrder = null" @changed="movementChanged" />
  </section>
  </div>
</template>

<style scoped>
.department-panels { display: grid; gap: 24px; min-width: 0; }
.work-orders-card { min-width: 0; padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
@media (max-width: 760px) { .work-orders-card { padding: 16px; } }
.pagination { display: flex; justify-content: flex-end; margin-top: 16px; }
.quality-counts { display: inline-flex; flex-wrap: wrap; align-items: baseline; gap: 6px; font-size: 16px; font-weight: 700; font-variant-numeric: tabular-nums; }
.quality-good { color: var(--erp-success-strong); }
.quality-scrap { color: var(--erp-danger-strong); }
.quality-rework { color: var(--erp-warning-strong); }
.quality-divider { color: var(--erp-text-muted); font-size: 13px; font-weight: 400; }
.movement-counts { display: inline-flex; align-items: baseline; gap: 8px; font-variant-numeric: tabular-nums; }
.receipt-count { color: var(--erp-primary); font-size: 17px; font-weight: 650; }
.issue-count { color: var(--erp-success-strong); font-size: 19px; font-weight: 750; }
.count-divider { color: var(--erp-text-muted); font-size: 13px; font-weight: 400; }

</style>
