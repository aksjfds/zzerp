<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { outsourcePermission, outsourceProcessNames } from '@/shared/outsourcing/processes'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'
import WorkshopAssignmentDialog from './WorkshopAssignmentDialog.vue'
import QcReworkDialog from './QcReworkDialog.vue'
import OutsourceMaterialDialog from './OutsourceMaterialDialog.vue'
import OutsourceReworkDialog from './OutsourceReworkDialog.vue'
import WarehouseDispatchDialog from './WarehouseDispatchDialog.vue'
import type { OutsourceReceipt, OutsourceDispatch } from '../api/outsourcing'
import type { DepartmentWorkOrder, WorkshopAssignment, HandoffTicket, WorkOrderComponent } from '../api/plans'

const props = defineProps<{ departmentCode: string }>()
const emit = defineEmits<{ changed: [] }>()
type HeldComponent = WorkOrderComponent & { held_quantity: string; transfer_quantity: string }
type MaterialRow = {
  order: DepartmentWorkOrder | null; held_quantity: string; repair?: HandoffTicket; can_return?: boolean
  can_transfer_components?: boolean; components?: HeldComponent[]
  can_outsource?: boolean; outsource_receipts?: OutsourceReceipt[]; outsource_dispatches?: OutsourceDispatch[]
  available_quantity?: string
}
type TableRow = MaterialRow & {
  key: string; dispatch?: OutsourceDispatch; assignment?: WorkshopAssignment; component?: HeldComponent; children?: TableRow[]
}
const auth = useAuthStore()
const canViewOutsourcing = computed(() => auth.hasPermission('outsource:view'))
const rows = ref<MaterialRow[]>([])
function materialChildren(row: MaterialRow): TableRow[] {
  if (props.departmentCode === 'outsource') {
    return canViewOutsourcing.value ? (row.outsource_dispatches || []).map(dispatch => ({ ...row, dispatch, key: `outsource:${dispatch.id}` })) : []
  }
  if ((props.departmentCode === 'assembly' || props.departmentCode === 'laser') && row.components?.length) {
    return row.components.map(component => ({
      ...row, component, held_quantity: component.held_quantity, key: `component:${row.order!.id}:${component.material_node_id}`,
    }))
  }
  return (row.order?.assignments || []).filter(assignment => BigInt(assignment.remaining_quantity) > 0n).map(assignment => ({
    ...row, assignment, held_quantity: assignment.remaining_quantity, key: `assignment:${assignment.id}`,
  }))
}
const tableRows = computed<TableRow[]>(() => rows.value.map(row => ({
  ...row, key: row.order ? `order:${row.order.id}` : `repair:${row.repair!.id}`, children: materialChildren(row),
})))
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const issuing = ref<TableRow>()
const purchaseDispatch = ref<DepartmentWorkOrder>()
const assigning = ref<DepartmentWorkOrder>()
const returning = ref<HandoffTicket>()
const outsourcing = ref<TableRow>()
const vendorRework = ref<TableRow>()
const outsourceContext = computed(() => ({
  product: outsourcing.value?.order ? `${outsourcing.value.order.factory_code} · ${outsourcing.value.order.product_name}`
    : `${outsourcing.value?.repair?.factory_code} · ${outsourcing.value?.repair?.product_name}`,
  material: outsourcing.value?.order?.part_name || outsourcing.value?.repair?.material_name || '',
  plan_no: outsourcing.value?.order?.plan_no || outsourcing.value?.repair?.plan_no || '',
  plan_status: outsourcing.value?.order?.plan_status || outsourcing.value?.repair?.plan_status || '',
}))
function canDispatch(row: TableRow) {
  return Boolean(row.can_outsource && (row.repair
    ? canOperate(row, 'outsource:repair-send')
    : row.outsource_receipts?.some(receipt => receipt.required_process
        && canOperate(row, outsourcePermission(receipt.required_process))
        && BigInt(receipt.quantity) > BigInt(receipt.dispatched_quantity))))
}
function outsource(row: TableRow) {
  if (row.repair && !row.dispatch) vendorRework.value = row
  else outsourcing.value = row
}
const planNo = ref(''), appliedPlanNo = ref('')
function search() { appliedPlanNo.value = planNo.value.trim(); page.value = 1; refresh() }
function resetSearch() { planNo.value = ''; search() }
let request: AbortController | undefined
function canOperate(row: TableRow, permission: string | string[]) {
  const department = props.departmentCode === 'purchase' ? 'warehouse' : props.departmentCode
  return auth.user?.department_code === department && auth.hasPermission(permission)
    && ['confirmed', 'completed'].includes((row.order?.plan_status || row.repair?.plan_status) || '')
}
function canIssue(row: TableRow) {
  const permission = row.repair ? 'repair:return' : row.component ? 'transfer:component'
    : row.order?.is_frozen || row.order?.plan_status === 'completed' ? 'transfer:create'
      : row.assignment ? 'grinding:assignment-issue' : 'handoff:create'
  return canOperate(row, permission)
}
function issue(row: TableRow) {
  if (props.departmentCode === 'purchase') {
    if (row.order) purchaseDispatch.value = row.order
  } else if (row.repair) returning.value = row.repair
  else issuing.value = row
}
async function refresh() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const endpoint = props.departmentCode === 'purchase' ? '/production-plans/purchasing/materials' : '/production-plans/department-materials'
    const { data } = await service.get<{ data: MaterialRow[]; total: number }>(endpoint, {
      params: { page: page.value, search: appliedPlanNo.value }, signal: current.signal,
    })
    if (current.signal.aborted) return
    const last = Math.max(1, Math.ceil(data.total / 50))
    if (page.value > last) { page.value = last; await refresh(); return }
    rows.value = data.data
    total.value = data.total
  } catch (cause) { if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '在部物料加载失败' }
  finally { if (!current.signal.aborted) loading.value = false }
}
function changed() {
  assigning.value = undefined; returning.value = undefined; outsourcing.value = undefined; vendorRework.value = undefined
  purchaseDispatch.value = undefined
  emit('changed'); void refresh()
}
defineExpose({ refresh })
onMounted(refresh)
onBeforeUnmount(() => request?.abort())

const localRows = localComputed(() => localFilter(tableRows.value, planNo.value, ['plan_no', 'factory_code', 'product_name', 'part_name', 'part_no', 'material_name'], () => true))
function heldMaterialIdentity(row: TableRow) {
  if (row.assignment || row.dispatch) return undefined
  if (row.component && row.order) return { ...row.order, part_no: row.component.part_no, part_name: row.component.part_name }
  return row.order ?? row.repair
}
</script>
<template>
  <DataTableCard class="held-materials" v-model:search="planNo" search-placeholder="计划号 / 产品 / 配件" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>{{ departmentCode === 'purchase' ? '外购在部物料' : '在部物料' }}</template>
<template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>



    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ResizableTable :width-key="`planning.department-materials.${departmentCode}`" v-loading="loading" :data="localRows" row-key="key" default-expand-all empty-text="暂无在部物料">
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          <template v-if="field.key === 'name'">{{ materialIdentity(heldMaterialIdentity(materialRow)).name }}<span v-if="materialRow.dispatch">{{ materialRow.repair ? '返修退货' : '外发' }} #{{ materialRow.dispatch.id }}</span><span v-else-if="materialRow.assignment">派工单 PG-{{ String(materialRow.assignment.id).padStart(8, '0') }}</span><span v-else-if="!materialRow.component && materialRow.order && materialRow.order.department_occurrence > 1"> · 第{{ materialRow.order.department_occurrence }}次</span></template>
          <template v-else>{{ materialIdentity(heldMaterialIdentity(materialRow))[field.key] }}</template>
        </template>
      </ElTableColumn>

      <ElTableColumn label="计划号" width="160"><template #default="{ row }">{{ row.assignment || row.component || row.dispatch ? '' : row.order?.plan_no || row.repair?.plan_no }}</template></ElTableColumn>
      <ElTableColumn label="工序" min-width="90"><template #default="{ row }">{{ !row.assignment && !row.component && !row.dispatch ? row.order?.department_name : '' }}</template></ElTableColumn>
      <ElTableColumn label="上下游" min-width="200"><template #default="{ row }">
        <span v-if="row.dispatch">{{ outsourceProcessNames[row.dispatch.process as OutsourceDispatch['process']] }}/{{ row.dispatch.vendor }}</span>
        <span v-else-if="row.assignment">{{ row.assignment.workshop_name }} · 工人{{ row.assignment.worker_name }} · 工艺{{ row.assignment.process_name }}</span>
        <span v-else-if="row.component">{{ row.component.upstream_departments.join('、') || '—' }}</span>
        <span v-else-if="row.components?.length">{{ row.order.downstream_departments.join('、') || '—' }}</span>
        <span v-else-if="row.repair">QC / QC（返修）</span>
        <span v-else>{{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}</span>
      </template></ElTableColumn>
      <ElTableColumn label="在部数量" width="90"><template #default="{ row }">
        <span v-if="row.dispatch" class="batch-quantity"><b>{{ row.dispatch.quantity }}</b><span>/</span><b class="completed">{{ row.dispatch.returned_quantity }}</b></span>
        <span v-else>{{ row.held_quantity }}<template v-if="row.component"> 件<span v-if="row.can_transfer_components"> · 可转仓 {{ row.component.transfer_quantity }} 件</span></template><template v-else-if="row.components?.length"> 套</template></span><ElTag v-if="row.can_transfer_components" type="warning" size="small">{{ row.order?.plan_status === 'completed' ? '计划已完成' : '已冻结' }}</ElTag>
      </template></ElTableColumn>
      <ElTableColumn label="操作" width="190"><template #default="{ row }">
        <ElButton v-if="row.dispatch" link type="primary" :disabled="loading || !canOperate(row, row.repair ? 'outsource:repair-receive' : 'outsource:return') || BigInt(row.dispatch.returned_quantity) >= BigInt(row.dispatch.quantity)" @click="outsource(row)">登记外发到料</ElButton>
        <ElButton v-else-if="departmentCode === 'outsource' && canViewOutsourcing && (row.order?.plan_status || row.repair?.plan_status) === 'confirmed'" link type="primary" :disabled="loading || !canDispatch(row)" @click="outsource(row)">{{ row.repair ? '退货到原厂商' : '外发' }}</ElButton>
        <ElButton v-if="row.order && !row.component && !row.assignment && row.order.supports_workshop_assignment && row.order.plan_status === 'confirmed'" link type="primary" :disabled="loading || row.order.is_frozen || !canOperate(row, 'grinding:assign')" @click="assigning = row.order">派工</ElButton>
        <ElButton v-if="departmentCode === 'purchase'" link type="primary"
          :disabled="loading || !canOperate(row, 'purchase:issue') || row.order?.plan_status !== 'confirmed' || row.order.is_frozen || BigInt(row.available_quantity ?? '0') <= 0n"
          @click="issue(row)">出料</ElButton>
        <ElButton v-else-if="!row.dispatch" link type="primary" :title="row.component && !row.can_transfer_components ? '计划产品冻结或计划完成后才可转入半成品仓' : undefined" :disabled="loading || !canIssue(row) || (row.repair ? !row.can_return : row.component ? !row.can_transfer_components || BigInt(row.component.transfer_quantity) <= 0n : !row.order?.can_issue)" @click="issue(row)">{{ row.repair ? (row.repair.plan_status === 'completed' || row.repair.frozen_product) ? '转入仓库' : '回交QC' : '出料' }}</ElButton>
      </template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="total" :page-size="50"
      @current-change="refresh"
      layout="prev, pager, next, total"  />
    <WarehouseDispatchDialog v-if="purchaseDispatch" :purchase-order="purchaseDispatch" @close="purchaseDispatch = undefined" @saved="changed" />
    <OutsourceMaterialDialog v-if="outsourcing" :context="outsourceContext" :receipts="outsourcing.outsource_receipts || []" :dispatch="outsourcing.dispatch"
      @close="outsourcing = undefined" @saved="changed" />
    <OutsourceReworkDialog v-if="vendorRework?.repair" :ticket="vendorRework.repair" :can-return="!!vendorRework.can_return"
      @close="vendorRework = undefined" @changed="changed" @qc-return="returning = vendorRework?.repair; vendorRework = undefined" />
    <WorkshopAssignmentDialog v-if="assigning" :order="assigning" @close="assigning = undefined" @saved="changed" />
    <DepartmentMovementDialog v-if="issuing?.order" :order="issuing.order" :assignment="issuing.assignment" :component="issuing.component"
      direction="issue" @close="issuing = undefined" @changed="changed" />
    <QcReworkDialog v-if="returning" :ticket="returning" @close="returning = undefined" @saved="changed" />

</DataTableCard>
</template>
<style scoped>

h2 { margin: 0; font-size: 20px; }
.batch-quantity { display: inline-flex; gap: 8px; align-items: baseline; font-size: 16px; font-variant-numeric: tabular-nums; }
.batch-quantity > span { color: var(--erp-text-muted); }
.completed { color: var(--erp-success-strong); }
.el-pagination { margin-top: 16px; }

</style>
