<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { useAuthStore } from '@/stores/auth'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'
import GrindingAssignmentDialog from './GrindingAssignmentDialog.vue'
import QcReworkDialog from './QcReworkDialog.vue'
import type { DepartmentWorkOrder, GrindingAssignment, HandoffTicket } from '../api/plans'

const props = defineProps<{ departmentCode: string }>()
const emit = defineEmits<{ changed: [] }>()
type MaterialRow = { order: DepartmentWorkOrder | null; held_quantity: string; repair?: HandoffTicket; can_return?: boolean }
type TableRow = MaterialRow & { key: string; assignment?: GrindingAssignment; children?: TableRow[] }
const auth = useAuthStore()
const rows = ref<MaterialRow[]>([])
const tableRows = computed<TableRow[]>(() => rows.value.map(row => ({
  ...row, key: row.order ? `order:${row.order.id}` : `repair:${row.repair!.id}`,
  children: (row.order?.assignments || []).filter(assignment => BigInt(assignment.remaining_quantity) > 0n).map(assignment => ({
    ...row, assignment, held_quantity: assignment.remaining_quantity, key: `assignment:${assignment.id}`,
  })),
})))
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const issuing = ref<TableRow>()
const assigning = ref<DepartmentWorkOrder>()
const returning = ref<HandoffTicket>()
let request: AbortController | undefined
function canOperate(row: TableRow) {
  return auth.user?.department_code === props.departmentCode && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)
    && (row.order?.plan_status || row.repair?.plan_status) === 'confirmed'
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
      params: { page: page.value }, signal: current.signal,
    })
    if (current.signal.aborted) return
    const last = Math.max(1, Math.ceil(data.total / 50))
    if (page.value > last) { page.value = last; await refresh(); return }
    rows.value = data.data
    total.value = data.total
  } catch (cause) { if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '在部物料加载失败' }
  finally { if (!current.signal.aborted) loading.value = false }
}
function changed() { assigning.value = undefined; returning.value = undefined; emit('changed'); void refresh() }
defineExpose({ refresh })
onMounted(refresh)
onBeforeUnmount(() => request?.abort())
</script>
<template>
  <section class="held-materials">
    <header><h2>在部物料</h2><ElButton :loading="loading" @click="refresh">刷新</ElButton></header>
    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ElTable v-loading="loading" :data="tableRows" row-key="key" default-expand-all empty-text="暂无在部物料">
      <ElTableColumn label="产品" min-width="180"><template #default="{ row }">{{ row.assignment ? '' : `${row.order?.factory_code || row.repair?.factory_code} · ${row.order?.product_name || row.repair?.product_name}` }}</template></ElTableColumn>
      <ElTableColumn label="配件/装配体" min-width="165"><template #default="{ row }">
        {{ row.assignment ? `派工单 PG-${String(row.assignment.id).padStart(8, '0')}` : row.order?.part_name || row.repair?.material_name }}
        <span v-if="!row.assignment && row.order && row.order.department_occurrence > 1"> · 第{{ row.order.department_occurrence }}次</span>
      </template></ElTableColumn>
      <ElTableColumn label="订单号" min-width="125"><template #default="{ row }">{{ row.assignment ? '' : row.order?.order_no || row.repair?.order_no }}</template></ElTableColumn>
      <ElTableColumn label="上下游" min-width="200"><template #default="{ row }">
        <span v-if="row.assignment">工人{{ row.assignment.worker_name }} · 工艺{{ row.assignment.process_name }}</span>
        <span v-else-if="row.repair">QC / QC（返修）</span>
        <span v-else>{{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}</span>
      </template></ElTableColumn>
      <ElTableColumn label="在部数量" prop="held_quantity" min-width="170" />
      <ElTableColumn label="操作" min-width="140"><template #default="{ row }">
        <ElButton v-if="row.order && !row.assignment && departmentCode === 'grinding'" link type="primary" :disabled="loading || !canOperate(row)" @click="assigning = row.order">派工</ElButton>
        <ElButton link type="primary" :disabled="loading || !canOperate(row) || (row.repair ? !row.can_return : !row.order?.can_issue)" @click="issue(row)">{{ row.repair ? '回交QC' : '出料' }}</ElButton>
      </template></ElTableColumn>
    </ElTable>
    <ElPagination v-if="total > 50" v-model:current-page="page" :total="total" :page-size="50"
      layout="prev, pager, next, total" @current-change="refresh" />
    <GrindingAssignmentDialog v-if="assigning" :order="assigning" @close="assigning = undefined" @saved="changed" />
    <DepartmentMovementDialog v-if="issuing?.order" :order="issuing.order" :assignment="issuing.assignment"
      direction="issue" @close="issuing = undefined" @changed="changed" />
    <QcReworkDialog v-if="returning" :ticket="returning" @close="returning = undefined" @saved="changed" />
  </section>
</template>
<style scoped>
.held-materials { min-width: 0; padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
header { display: flex; justify-content: space-between; gap: 12px; align-items: center; margin-bottom: 18px; }
h2 { margin: 0; font-size: 20px; }
.el-pagination { margin-top: 16px; }
@media (max-width: 760px) { .held-materials { padding: 16px; } }
</style>
