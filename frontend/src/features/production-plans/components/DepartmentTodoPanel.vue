<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { HandoffTraceDialog } from '@/features/handoff-documents'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import MaterialRequestsPanel from './MaterialRequestsPanel.vue'
import { actOnHandoff } from '../api/handoffs'
import { queryDepartmentTodos, type DepartmentTodo } from '../api/workbench'
const props = defineProps<{ warehouse?: boolean; visible: boolean }>()
const emit = defineEmits<{ navigate: [tab: string]; changed: [] }>()
const auth = useAuthStore(), confirming = ref(false)
const rows = ref<DepartmentTodo[]>([]), total = ref(0), page = ref(1), loading = ref(false), trace = ref<string>()
const requests = ref<InstanceType<typeof MaterialRequestsPanel>>()
let active = true, revision = 0
let timer: ReturnType<typeof setInterval> | undefined
function onVisibility() {
  if (props.visible && document.visibilityState === 'visible' && !loading.value) refresh()
}
async function load() {
  if (!auth.hasPermission('todo:view')) return
  const current = ++revision; loading.value = true
  try { const result = await queryDepartmentTodos(page.value, timeQuery.value); if (active && current === revision) {
    const last = Math.max(1, Math.ceil(result.total / 50))
    if (page.value > last) { page.value = last; await load(); return }
    rows.value = result.data; total.value = result.total
  } } catch (cause) { if (active && current === revision) ElMessage.error(getApiErrorDetail(cause)?.message || '待办加载失败') }
  finally { if (active && current === revision) loading.value = false }
}
function refresh() {
  if (!props.visible) return
  void load()
  void requests.value?.refresh()
}
async function confirmSale(row: DepartmentTodo) {
  if (row.kind !== 'sales' || confirming.value || !auth.hasPermission('warehouse:sales-confirm')) return
  confirming.value = true
  try {
    await ElMessageBox.confirm(`确认按待办数量 ${row.quantity} 件出库？`, '销售出库', { confirmButtonText: '确认出库', cancelButtonText: '取消' })
    if (!active) return
    await actOnHandoff({ id: row.handoff_id, revision: row.revision }, 'confirm')
    if (active) { ElMessage.success('销售出库已确认'); emit('changed'); await load() }
  } catch (cause) {
    if (active && cause !== 'cancel' && cause !== 'close') ElMessage.error(getApiErrorDetail(cause)?.message || '确认出库失败')
  } finally { confirming.value = false }
}
defineExpose({ refresh })
watch(() => props.visible, visible => { if (visible) refresh() })
onMounted(() => {
  if (props.visible) void load()
  timer = setInterval(onVisibility, 30000)
  document.addEventListener('visibilitychange', onVisibility)
})
onBeforeUnmount(() => {
  active = false; revision++; clearInterval(timer)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>
<template>
  <section class="department-todos" aria-label="待办区域">
    <MaterialRequestsPanel v-if="auth.hasPermission('material-request:view') && (props.warehouse || !auth.hasPermission('stock:view'))" ref="requests" :warehouse="props.warehouse" @changed="load(); emit('changed')" />
    <DataTableCard v-if="auth.hasPermission('todo:view')">
      <template #title>{{ props.warehouse ? '销售出库待办' : '转仓待办' }}<span class="todo-count">{{ total }}</span></template>
      <template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>
      <ResizableTable :width-key="`planning.todos.${warehouse ? 'sales' : 'transfer'}`" @sort-change="onTimeSort" :data="rows" row-key="id" v-loading="loading" empty-text="暂无待办">
        <ElTableColumn prop="plan_no" :label="warehouse ? '订单号' : '计划号'" min-width="150" /><ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn><ElTableColumn prop="quantity" label="待处理物料" min-width="190" />
        <ElTableColumn prop="note" label="事项" min-width="220"><template #default="{ row }"><span class="todo-note">{{ row.note }}</span></template></ElTableColumn><ElTableColumn sortable prop="created_at" label="时间" width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
        <ElTableColumn label="操作" width="150"><template #default="{ row }">
          <ElButton v-if="row.kind === 'sales' && auth.hasPermission('warehouse:sales-confirm')" link type="primary" :disabled="confirming" @click="confirmSale(row)">确认出库</ElButton>
          <ElButton v-if="row.kind !== 'sales' && auth.hasPermission('material:view')" link type="primary" @click="emit('navigate', row.tab)">去处理</ElButton>
          <ElButton v-if="row.ticket_no" link @click="trace = row.ticket_no">单据</ElButton>
        </template></ElTableColumn>
      </ResizableTable>
      <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
    </DataTableCard>
  </section>
  <HandoffTraceDialog v-if="trace" :number="trace" @close="trace = undefined" />
</template>
<style scoped>.department-todos { display: grid; grid-template-columns: minmax(0,1fr); gap: 24px; min-width: 0; margin-bottom: 24px; }.todo-count { margin-left: 10px; color: var(--erp-primary); font-size: 16px; }.todo-note { display: block; white-space: pre; overflow: hidden; text-overflow: ellipsis; }</style>
