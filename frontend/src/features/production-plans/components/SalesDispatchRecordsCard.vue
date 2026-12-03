<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { HandoffTraceDialog } from '@/features/handoff-documents'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { localFilter } from '@/shared/table/localFilter'
import type { TableQuery } from '@/shared/table/useTableTimeSort'
import { querySalesDispatchRecords, type SalesDispatchRecord } from '../api/salesDispatch'

const props = defineProps<{ refreshVersion?: number }>()
const rows = ref<SalesDispatchRecord[]>([]), loading = ref(false), keyword = ref(''), page = ref(1), total = ref(0)
const trace = ref<string>()
const sort = ref<{ prop?: string; order: 'ascending' | 'descending' | null }>({ order: null })
const statuses: Record<SalesDispatchRecord['status'], { label: string; type: 'warning' | 'success' | 'info' }> = {
  pending: { label: '待出库', type: 'warning' },
  received: { label: '已出库', type: 'success' }, cancelled: { label: '已取消', type: 'info' },
}
let active = true, revision = 0
let applied: TableQuery = {}
function refresh() {
  applied = { search: keyword.value.trim(), time_field: sort.value.order ? sort.value.prop : undefined,
    time_order: sort.value.order === 'descending' ? 'desc' : 'asc' }
  page.value = 1
  void load()
}
async function load() {
  const current = ++revision; loading.value = true
  try {
    const result = await querySalesDispatchRecords(page.value, applied)
    if (!active || current !== revision) return
    const last = Math.max(1, Math.ceil(result.total / 50))
    if (page.value > last) { page.value = last; await load(); return }
    rows.value = result.data
    total.value = result.total
  } catch (cause) {
    if (active && current === revision) ElMessage.error(getApiErrorDetail(cause)?.message || '销售出库记录加载失败')
  } finally { if (active && current === revision) loading.value = false }
}
const filteredRows = computed(() => {
  const result = localFilter(rows.value, keyword.value, ['order_no', 'factory_code', 'product_name'])
  if (!sort.value.order || !['created_at', 'issued_at'].includes(sort.value.prop || '')) return result
  const field = sort.value.prop as 'created_at' | 'issued_at'
  return result.sort((left, right) => {
    if (!left[field] || !right[field]) return Number(!left[field]) - Number(!right[field]) || right.id - left.id
    const difference = Date.parse(left[field]) - Date.parse(right[field])
    return (sort.value.order === 'ascending' ? difference : -difference) || right.id - left.id
  })
})
watch(() => props.refreshVersion, load)
onMounted(load)
onBeforeUnmount(() => { active = false; revision++ })
</script>

<template>
  <DataTableCard class="sales-dispatch-records" v-model:search="keyword" search-placeholder="订单号 / 产品名称 / 厂编">
    <template #title>销售出库记录</template>
    <template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>
    <ResizableTable width-key="sales.dispatch-records" :data="filteredRows" row-key="id" v-loading="loading" empty-text="暂无销售出库记录" @sort-change="sort = $event">
      <ElTableColumn prop="ticket_no" label="单号" width="170" show-overflow-tooltip />
      <ElTableColumn prop="order_no" label="订单号" min-width="150" show-overflow-tooltip />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row }">{{ materialIdentity(row)[field.key] }}</template>
      </ElTableColumn>
      <ElTableColumn label="已出库 / 申请" min-width="120"><template #default="{ row }">{{ row.shipped_quantity }} / {{ row.quantity }}</template></ElTableColumn>
      <ElTableColumn label="状态" width="100"><template #default="{ row }"><ElTag :type="statuses[row.status as SalesDispatchRecord['status']].type">{{ statuses[row.status as SalesDispatchRecord['status']].label }}</ElTag></template></ElTableColumn>
      <ElTableColumn prop="created_at" label="申请时间" width="160" sortable="custom"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
      <ElTableColumn prop="issued_at" label="出库时间" width="160" sortable="custom"><template #default="{ row }">{{ row.issued_at ? formatBusinessDateTime(row.issued_at) : '—' }}</template></ElTableColumn>
      <ElTableColumn prop="note" label="备注" min-width="150" show-overflow-tooltip />
      <ElTableColumn label="操作" width="100"><template #default="{ row }"><ElButton link type="primary" @click="trace = row.ticket_no">查看单据</ElButton></template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :page-size="50" :total="total" @current-change="load" layout="prev, pager, next, total" />
  </DataTableCard>
  <HandoffTraceDialog v-if="trace" :number="trace" @close="trace = undefined" />
</template>

<style scoped>
.sales-dispatch-records { margin-top: 24px; }
</style>
