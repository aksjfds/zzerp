<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import { HandoffTraceDialog } from '@/features/handoff-documents'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import MaterialRequestsPanel from './MaterialRequestsPanel.vue'
import { queryDepartmentTodos, type DepartmentTodo } from '../api/workbench'
const props = defineProps<{ warehouse?: boolean }>()
const emit = defineEmits<{ navigate: [tab: string]; changed: [] }>()
const rows = ref<DepartmentTodo[]>([]), total = ref(0), page = ref(1), loading = ref(false), error = ref(''), trace = ref<string>()
const requests = ref<InstanceType<typeof MaterialRequestsPanel>>()
let active = true, revision = 0
let timer: ReturnType<typeof setInterval> | undefined
function onVisibility() { if (document.visibilityState === 'visible' && !loading.value) refresh() }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try { const result = await queryDepartmentTodos(page.value); if (active && current === revision) {
    if (!result.data.length && page.value > 1) { page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return }
    rows.value = result.data; total.value = result.total
  } } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '待办加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function refresh() { void load(); void requests.value?.refresh() }
defineExpose({ refresh })
onMounted(() => { void load(); timer = setInterval(onVisibility, 30000); document.addEventListener('visibilitychange', onVisibility) }); onBeforeUnmount(() => { active = false; revision++; clearInterval(timer); document.removeEventListener('visibilitychange', onVisibility) })
</script>
<template>
  <section class="department-todos" aria-label="待办区域">
    <MaterialRequestsPanel v-if="props.warehouse" ref="requests" warehouse @changed="load(); emit('changed')" />
    <DataTableCard>
      <template #title>{{ props.warehouse ? '销售出库待办' : '转仓待办' }}<span class="todo-count">{{ total }}</span></template>
      <template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>
      <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
      <ElTable :data="rows" row-key="id" v-loading="loading" empty-text="暂无待办">
        <ElTableColumn prop="plan_no" :label="warehouse ? '订单号' : '计划号'" min-width="150" /><ElTableColumn prop="product" label="产品" min-width="220" /><ElTableColumn prop="material" label="配件" min-width="130" /><ElTableColumn prop="quantity" label="待处理物料" min-width="190" />
        <ElTableColumn prop="note" label="事项" min-width="220" /><ElTableColumn label="时间" min-width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
        <ElTableColumn label="操作" width="150"><template #default="{ row }"><ElButton link type="primary" @click="emit('navigate', row.tab)">去处理</ElButton><ElButton v-if="row.ticket_no" link @click="trace = row.ticket_no">单据</ElButton></template></ElTableColumn>
      </ElTable>
      <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
    </DataTableCard>
  </section>
  <HandoffTraceDialog v-if="trace" :number="trace" @close="trace = undefined" />
</template>
<style scoped>.department-todos { display: grid; grid-template-columns: minmax(0,1fr); gap: 24px; min-width: 0; margin-bottom: 24px; }.todo-count { margin-left: 10px; color: var(--erp-primary); font-size: 16px; }</style>
