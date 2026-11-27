<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { useAuthStore } from '@/stores/auth'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'
import GrindingAssignmentDialog from './GrindingAssignmentDialog.vue'
import QcReworkDialog from './QcReworkDialog.vue'
import OutsourceMaterialDialog from './OutsourceMaterialDialog.vue'
import OutsourceReworkDialog from './OutsourceReworkDialog.vue'
import type { OutsourceReceipt, OutsourceDispatch } from '../api/outsourcing'
import type { DepartmentWorkOrder, GrindingAssignment, HandoffTicket, WorkOrderComponent } from '../api/plans'

const props = defineProps<{ departmentCode: string }>()
const emit = defineEmits<{ changed: [] }>()
type HeldComponent = WorkOrderComponent & { held_quantity: string; transfer_quantity: string }
type MaterialRow = {
  order: DepartmentWorkOrder | null; held_quantity: string; repair?: HandoffTicket; can_return?: boolean
  can_transfer_components?: boolean; components?: HeldComponent[]
  can_outsource?: boolean; outsource_receipts?: OutsourceReceipt[]; outsource_dispatches?: OutsourceDispatch[]
}
type TableRow = MaterialRow & {
  key: string; dispatch?: OutsourceDispatch; assignment?: GrindingAssignment; component?: HeldComponent; children?: TableRow[]
}
const auth = useAuthStore()
const rows = ref<MaterialRow[]>([])
function materialChildren(row: MaterialRow): TableRow[] {
  if (props.departmentCode === 'outsource') {
    return (row.outsource_dispatches || []).map(dispatch => ({ ...row, dispatch, key: `outsource:${dispatch.id}` }))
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
const assigning = ref<DepartmentWorkOrder>()
const returning = ref<HandoffTicket>()
const outsourcing = ref<TableRow>()
const vendorRework = ref<HandoffTicket>()
const outsourceContext = computed(() => ({
  product: outsourcing.value?.order ? `${outsourcing.value.order.factory_code} · ${outsourcing.value.order.product_name}`
    : `${outsourcing.value?.repair?.factory_code} · ${outsourcing.value?.repair?.product_name}`,
  material: outsourcing.value?.order?.part_name || outsourcing.value?.repair?.material_name || '',
  plan_no: outsourcing.value?.order?.plan_no || outsourcing.value?.repair?.plan_no || '',
  plan_status: outsourcing.value?.order?.plan_status || outsourcing.value?.repair?.plan_status || '',
}))
function canDispatch(row: TableRow) {
  return Boolean(row.can_outsource && (row.repair || row.outsource_receipts?.some(receipt => BigInt(receipt.quantity) > BigInt(receipt.dispatched_quantity))))
}
function outsource(row: TableRow) {
  if (row.repair && !row.dispatch) vendorRework.value = row.repair
  else outsourcing.value = row
}
const keyword = ref(''), appliedKeyword = ref(''), planNo = ref(''), appliedPlanNo = ref('')
function search() { appliedPlanNo.value = planNo.value.trim(); appliedKeyword.value = keyword.value.trim(); page.value = 1; refresh() }
function resetSearch() { keyword.value = ''; planNo.value = ''; search() }
let request: AbortController | undefined
function canOperate(row: TableRow) {
  return auth.user?.department_code === props.departmentCode && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)
    && ['confirmed', 'completed'].includes((row.order?.plan_status || row.repair?.plan_status) || '')
}
function issue(row: TableRow) { if (row.repair) returning.value = row.repair; else issuing.value = row }
async function refresh() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const { data } = await service.get<{ data: MaterialRow[]; total: number }>('/production-plans/department-materials', {
      params: { page: page.value, keyword: appliedKeyword.value, plan_no: appliedPlanNo.value }, signal: current.signal,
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
  emit('changed'); void refresh()
}
defineExpose({ refresh })
onMounted(refresh)
onBeforeUnmount(() => request?.abort())
</script>
<template>
  <DataTableCard class="held-materials">
<template #title>在部物料</template>
<template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>

<template #filters><SearchFilters @submit.prevent="search"><ElFormItem><ElInput v-model="planNo" placeholder="计划号" aria-label="计划号" clearable maxlength="200" /></ElFormItem>
      <ElFormItem><ElInput v-model="keyword" clearable maxlength="100" placeholder="产品 / 配件" aria-label="搜索在部物料" /></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="resetSearch">重置</ElButton></ElFormItem>
    </SearchFilters></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ElTable v-loading="loading" :data="tableRows" row-key="key" default-expand-all empty-text="暂无在部物料">
      <ElTableColumn label="产品" min-width="180"><template #default="{ row }">{{ row.assignment || row.component || row.dispatch ? '' : `${row.order?.factory_code || row.repair?.factory_code} · ${row.order?.product_name || row.repair?.product_name}` }}</template></ElTableColumn>
      <ElTableColumn label="配件" min-width="165"><template #default="{ row }">
        {{ row.dispatch ? `${row.repair ? '返修退货' : '外发'} #${row.dispatch.id}` : row.assignment ? `派工单 PG-${String(row.assignment.id).padStart(8, '0')}` : row.component?.part_name || row.order?.part_name || row.repair?.material_name }}
        <span v-if="!row.dispatch && !row.assignment && !row.component && row.order && row.order.department_occurrence > 1"> · 第{{ row.order.department_occurrence }}次</span>
      </template></ElTableColumn>
      <ElTableColumn label="计划号" min-width="125"><template #default="{ row }">{{ row.assignment || row.component || row.dispatch ? '' : row.order?.plan_no || row.repair?.plan_no }}</template></ElTableColumn>
      <ElTableColumn label="上下游" min-width="200"><template #default="{ row }">
        <span v-if="row.dispatch">{{ row.dispatch.process === 'etching' ? '蚀字' : '电镀' }}/{{ row.dispatch.vendor }}</span>
        <span v-else-if="row.assignment">工人{{ row.assignment.worker_name }} · 工艺{{ row.assignment.process_name }}</span>
        <span v-else-if="row.component">{{ row.component.upstream_departments.join('、') || '—' }}</span>
        <span v-else-if="row.components?.length">{{ row.order.downstream_departments.join('、') || '—' }}</span>
        <span v-else-if="row.repair">QC / QC（返修）</span>
        <span v-else>{{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}</span>
      </template></ElTableColumn>
      <ElTableColumn label="在部数量" min-width="170"><template #default="{ row }">
        <span v-if="row.dispatch" class="batch-quantity"><b>{{ row.dispatch.quantity }}</b><span>/</span><b class="completed">{{ row.dispatch.returned_quantity }}</b></span>
        <span v-else>{{ row.held_quantity }}<template v-if="row.component"> 件<span v-if="row.can_transfer_components"> · 可转仓 {{ row.component.transfer_quantity }} 件</span></template><template v-else-if="row.components?.length"> 套</template></span><ElTag v-if="row.can_transfer_components" type="warning" size="small">{{ row.order?.plan_status === 'completed' ? '计划已完成' : '已冻结' }}</ElTag>
      </template></ElTableColumn>
      <ElTableColumn label="操作" min-width="190"><template #default="{ row }">
        <ElButton v-if="row.dispatch" link type="primary" :disabled="loading || !canOperate(row) || BigInt(row.dispatch.returned_quantity) >= BigInt(row.dispatch.quantity)" @click="outsource(row)">登记外发到料</ElButton>
        <ElButton v-else-if="departmentCode === 'outsource' && (row.order?.plan_status || row.repair?.plan_status) === 'confirmed'" link type="primary" :disabled="loading || !canOperate(row) || !canDispatch(row)" @click="outsource(row)">{{ row.repair ? '退货到原厂商' : '外发' }}</ElButton>
        <ElButton v-if="row.order && !row.component && !row.assignment && departmentCode === 'grinding' && row.order.plan_status === 'confirmed'" link type="primary" :disabled="loading || !canOperate(row)" @click="assigning = row.order">派工</ElButton>
        <ElButton v-if="!row.dispatch" link type="primary" :title="row.component && !row.can_transfer_components ? '计划产品冻结或计划完成后才可转入半成品仓' : undefined" :disabled="loading || !canOperate(row) || (row.repair ? !row.can_return : row.component ? !row.can_transfer_components || BigInt(row.held_quantity) <= 0n : !row.order?.can_issue)" @click="issue(row)">{{ row.repair ? (row.repair.plan_status === 'completed' || row.repair.frozen_product) ? '转入仓库' : '回交QC' : '出料' }}</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <ElPagination v-if="!error" v-model:current-page="page" :total="total" :page-size="50"
      layout="prev, pager, next, total" @current-change="refresh" />
    <OutsourceMaterialDialog v-if="outsourcing" :context="outsourceContext" :receipts="outsourcing.outsource_receipts || []" :dispatch="outsourcing.dispatch"
      @close="outsourcing = undefined" @saved="changed" />
    <OutsourceReworkDialog v-if="vendorRework" :ticket="vendorRework" @close="vendorRework = undefined" @changed="changed"
      @qc-return="returning = vendorRework; vendorRework = undefined" />
    <GrindingAssignmentDialog v-if="assigning" :order="assigning" @close="assigning = undefined" @saved="changed" />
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
