<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => {})
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { HandoffTraceDialog } from '@/features/handoff-documents'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { getApiErrorDetail } from '@/api/request'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { queryMaterialRequests, actMaterialRequest, type MaterialRequest } from '../api/workbench'
import { stockLocationNames, type StockLocation } from '../api/warehouse'
const props = defineProps<{ warehouse?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore(), rows = ref<MaterialRequest[]>([]), page = ref(1)
const loading = ref(false), busy = ref(false), trace = ref<string>()
let active = true, revision = 0
const statuses = { pending: '待处理', ticketed: '已生成交接票', rejected: '已驳回', cancelled: '已取消' }
const statusTypes: Record<MaterialRequest['status'], 'warning' | 'success' | 'danger' | 'info'> = {
  pending: 'warning', ticketed: 'success', rejected: 'danger', cancelled: 'info',
}
async function load() {
  const current = ++revision; loading.value = true
  try {
    const loaded: MaterialRequest[] = []
    for (let nextPage = 1; ; nextPage++) {
      const result = await queryMaterialRequests(nextPage)
      if (!active || current !== revision) return
      loaded.push(...result.data)
      if (!result.data.length || loaded.length >= result.total) break
    }
    rows.value = [...new Map(loaded.map(row => [row.id, row])).values()]
    page.value = Math.min(page.value, Math.max(1, Math.ceil(rows.value.length / 50)))
  } catch (cause) { if (active && current === revision) ElMessage.error(getApiErrorDetail(cause)?.message || '领料申请加载失败') }
  finally { if (active && current === revision) loading.value = false }
}
async function act(row: MaterialRequest, action: 'ticket' | 'reject' | 'cancel') {
  if (busy.value || !auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)) return
  let note = ''
  try {
    if (action === 'reject') note = (await ElMessageBox.prompt('可填写驳回备注', '驳回领料申请', { inputType: 'textarea', confirmButtonText: '驳回', cancelButtonText: '取消' })).value || ''
    else await ElMessageBox.confirm(action === 'ticket' ? `按待办数量 ${row.quantity} 生成一张出料交接票？` : '取消这条领料申请？', '领料申请', { confirmButtonText: '确认', cancelButtonText: '取消' })
  } catch { return }
  if (!active) return
  busy.value = true
  try { await actMaterialRequest(row, action, note); if (active) { emit('changed'); await load() } }
  catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '申请处理失败') }
  finally { if (active) busy.value = false }
}
defineExpose({ refresh: load })
onMounted(load); onBeforeUnmount(() => { active = false; revision++ })

const sortedRows = computed(() => [...rows.value].sort((left, right) => {
  const statusOrder = Number(right.status === 'pending') - Number(left.status === 'pending')
  if (statusOrder) return statusOrder
  if (timeQuery.value.time_field) {
    const difference = Date.parse(left.created_at) - Date.parse(right.created_at)
    if (difference) return timeQuery.value.time_order === 'asc' ? difference : -difference
  }
  return right.id - left.id
}))
const visibleRows = computed(() => sortedRows.value.slice((page.value - 1) * 50, page.value * 50))
</script>
<template>
  <DataTableCard>
    <template #title>{{ props.warehouse ? '领料申请待办' : '领料申请记录' }}</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>
    <ResizableTable :width-key="`planning.material-requests.${warehouse ? 'todos' : 'records'}`" @sort-change="onTimeSort" :data="visibleRows" v-loading="loading" row-key="id">
      <ElTableColumn prop="department" label="申请部门" min-width="110" />
      <ElTableColumn prop="plan_no" label="计划号" width="160" />
      <ElTableColumn label="仓位" width="110"><template #default="{ row }">{{ stockLocationNames[row.stock_location as StockLocation] }}</template></ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源部门/加工状态" min-width="190"><template #default="{ row }">{{ row.source_department || '—' }} / {{ row.processing_status || '—' }}</template></ElTableColumn>
      <ElTableColumn prop="quantity" label="申请数" width="110" />
      <ElTableColumn label="状态" min-width="150"><template #default="{ row }"><div class="request-status"><ElTag :type="statusTypes[row.status as MaterialRequest['status']]" effect="light">{{ statuses[row.status as MaterialRequest['status']] }}</ElTag><ElButton v-if="row.ticket_no" link type="primary" @click="trace = row.ticket_no">{{ row.ticket_no }}</ElButton></div></template></ElTableColumn>
      <ElTableColumn sortable="custom" prop="created_at" label="申请时间" width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
      <ElTableColumn prop="note" label="申请备注" min-width="130" /><ElTableColumn v-if="!warehouse" prop="handling_note" label="处理备注" min-width="130" />
      <ElTableColumn label="操作" width="180"><template #default="{ row }"><template v-if="row.status === 'pending' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)"><template v-if="warehouse"><ElButton link type="primary" :disabled="busy" @click="act(row, 'ticket')">生成交接票</ElButton><ElButton link type="danger" :disabled="busy" @click="act(row, 'reject')">驳回</ElButton></template><ElButton v-else link type="danger" :disabled="busy" @click="act(row, 'cancel')">取消申请</ElButton></template></template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :page-size="50" :total="rows.length" layout="prev, pager, next, total"  />
  </DataTableCard>
  <HandoffTraceDialog v-if="trace" :number="trace" @close="trace = undefined" />
</template>

<style scoped>
.request-status { display: flex; flex-direction: column; align-items: center; gap: 4px; }
</style>
