<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryWarehouseStocks, queryDepartmentWarehouseStocks, stockLocationNames, type WarehouseStock, type StockLocation } from '../api/warehouse'
import WarehouseManualStockDialog from './WarehouseManualStockDialog.vue'
import WarehouseDispatchDialog from './WarehouseDispatchDialog.vue'

const props = defineProps<{ canDispatch?: boolean; departmentCode?: string }>()
const emit = defineEmits<{ dispatched: [] }>()
const manualEntry = ref(false)
function manualSaved() { manualEntry.value = false; void load(); emit('dispatched') }
const dispatching = ref<WarehouseStock>()
function dispatched() { dispatching.value = undefined; void load(); emit('dispatched') }

const stocks = ref<WarehouseStock[]>([])
const page = ref(1), loading = ref(false), error = ref('')
const keyword = ref(''), location = ref<StockLocation>()
const pageSize = 50
const expanded = ref<string[]>([])
const oldestFirst = ref(false)

type StockBatchRow = { key: string; stock: WarehouseStock }
type StockGroup = {
  key: string; stockLocation: StockLocation; factoryCode: string; name: string; children: StockBatchRow[]
}
const groups = computed(() => {
  const rows = localFilter(stocks.value, keyword.value, ['product', 'material'], row => !location.value || row.stock_location === location.value)
  // The inventory API loads batches newest first, before grouping and paging the table.
  if (oldestFirst.value) rows.reverse()
  const grouped = new Map<string, StockGroup>()
  for (const stock of rows) {
    const stockLocation = stock.stock_location
    const { factoryCode, name } = materialIdentity(stock)
    const key = `group:${JSON.stringify([stockLocation, factoryCode, name])}`
    const group = grouped.get(key) ?? { key, stockLocation, factoryCode, name, children: [] }
    group.children.push({ key: `batch:${stock.id}`, stock })
    grouped.set(key, group)
  }
  return [...grouped.values()]
})
const visibleRows = computed(() => groups.value.slice((page.value - 1) * pageSize, page.value * pageSize)
  .map(({ children, ...identity }) => {
    if (children.length === 1) {
      const stock = children[0]?.stock
      return { ...identity, stock, arrivalTime: formatBusinessDateTime(stock?.arrival_date) }
    }
    const minuteCounts = new Map<string, number>()
    const batches = children.map(batch => {
      const arrivalTime = formatBusinessDateTime(batch.stock.arrival_date)
      minuteCounts.set(arrivalTime, (minuteCounts.get(arrivalTime) ?? 0) + 1)
      return { ...batch, arrivalTime }
    })
    for (const batch of batches) {
      if ((minuteCounts.get(batch.arrivalTime) ?? 0) > 1) batch.arrivalTime = batch.stock.arrival_date
    }
    return { ...identity, children: batches }
  }))

watch([keyword, location], () => { page.value = 1 })
function onTimeSort({ order }: { order: 'ascending' | 'descending' | null }) {
  oldestFirst.value = order === 'ascending'
  page.value = 1
}
function expandChanged(row: StockGroup, isExpanded: boolean) {
  expanded.value = isExpanded ? [...new Set([...expanded.value, row.key])] : expanded.value.filter(key => key !== row.key)
}

let active = true, revision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const loaded: WarehouseStock[] = []
    for (let nextPage = 1; ; nextPage++) {
      const result = props.departmentCode
        ? await queryDepartmentWarehouseStocks(nextPage, props.departmentCode)
        : await queryWarehouseStocks(nextPage)
      if (!active || current !== revision) return
      loaded.push(...result.data)
      if (!result.data.length || loaded.length >= result.total) break
    }
    stocks.value = [...new Map(loaded.map(stock => [stock.id, stock])).values()]
    page.value = Math.min(page.value, Math.max(1, Math.ceil(groups.value.length / pageSize)))
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
defineExpose({ refresh: load })
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>
<template>
  <DataTableCard class="warehouse-panel" :search="departmentCode ? undefined : keyword" @update:search="keyword = $event" search-placeholder="产品 / 配件">
<template #title>库存</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton>
<ElButton v-if="props.canDispatch" type="primary" @click="manualEntry = true">无来源入库</ElButton></template>
<template #filters><ElFormItem><ElSelect v-model="location" clearable placeholder="仓位" aria-label="筛选仓位" ><ElOption v-for="(name, code) in stockLocationNames" :key="code" :value="code" :label="name" /></ElSelect></ElFormItem></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ResizableTable width-key="warehouse.stocks" v-loading="loading" :data="visibleRows" row-key="key"
      :expand-row-keys="expanded" empty-text="暂无库存" @expand-change="expandChanged" @sort-change="onTimeSort">
      <ElTableColumn label="仓位" width="120"><template #default="{ row }">{{ row.stockLocation ? stockLocationNames[row.stockLocation as StockLocation] : '' }}</template></ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row }">
          <template v-if="field.key === 'version'">{{ row.stock ? row.stock.version_value || '—' : '' }}</template>
          <template v-else>{{ row[field.key] }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源部门/加工状态" min-width="200"><template #default="{ row }">
        <template v-if="row.stock">{{ row.stock.stock_location === 'finished' ? '—' : `${row.stock.source_department || '—'} / ${row.stock.processing_status || '—'}` }}</template>
      </template></ElTableColumn>
      <ElTableColumn class-name="data-metric" label="库存/待出占用" width="154"><template #default="{ row }">
        <template v-if="row.stock"><strong class="stock-count">{{ (BigInt(row.stock.available_quantity) + BigInt(row.stock.reserved_quantity)).toString() }}</strong><span class="divider"> / </span><span class="reserved-count">{{ row.stock.reserved_quantity }}</span></template>
      </template></ElTableColumn>
      <ElTableColumn sortable="custom" prop="arrival_date" class-name="data-secondary" label="入库时间" width="180"><template #default="{ row }">{{ row.arrivalTime }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="100"><template #default="{ row }">
        <ElButton v-if="props.canDispatch && row.stock?.stock_location === 'transit'" link type="primary" :disabled="loading" @click="dispatching = row.stock">出料</ElButton>
        <span v-else-if="row.stock">—</span>
      </template></ElTableColumn>
    </ResizableTable>
    <WarehouseManualStockDialog v-if="manualEntry && props.canDispatch" @close="manualEntry = false" @saved="manualSaved" />
    <WarehouseDispatchDialog v-if="dispatching && props.canDispatch" :stock="dispatching" @close="dispatching = undefined" @saved="dispatched" />
    <ElPagination v-model:current-page="page" :total="groups.length" :page-size="pageSize" layout="prev, pager, next, total" />

</DataTableCard>
</template>
<style scoped>

.stock-count { color: var(--erp-success-strong); font-size: 18px; }
.reserved-count { color: var(--erp-warning-strong); font-weight: 600; }
.divider { color: var(--erp-text-muted); }
.el-pagination { margin-top: 16px; }

</style>
