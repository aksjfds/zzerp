<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryWarehouseStockBatches, queryWarehouseStockGroups, stockLocationNames, type WarehouseStock, type WarehouseStockGroup, type StockLocation } from '../api/warehouse'
import WarehouseManualStockDialog from './WarehouseManualStockDialog.vue'
import WarehouseDispatchDialog from './WarehouseDispatchDialog.vue'

const props = defineProps<{ canDispatch?: boolean; canManualStock?: boolean }>()
const emit = defineEmits<{ dispatched: [] }>()
const manualEntry = ref(false)
function manualSaved() { manualEntry.value = false; void load(); emit('dispatched') }
const dispatching = ref<WarehouseStock>()
function dispatched() { dispatching.value = undefined; void load(); emit('dispatched') }

const stocks = ref<WarehouseStockGroup[]>([])
const page = ref(1), loading = ref(false), error = ref('')
const keyword = ref(''), location = ref<StockLocation>()
const pageSize = 50
const expanded = ref<string[]>([])
const oldestFirst = ref(false)

type StockGroup = WarehouseStockGroup & { key: string }
type BatchDetail = { rows: WarehouseStock[]; loading: boolean; loaded: boolean; error: string }
const details = reactive(new Map<string, BatchDetail>())
const pending = new Map<string, AbortController>()
const groups = computed(() => {
  const term = keyword.value.trim().toLocaleLowerCase()
  const rows = stocks.value.filter(group => (!location.value || group.stock_location === location.value)
    && (!term || group.search_labels.some(labels => labels.some(label => label.toLocaleLowerCase().includes(term)))))
  if (oldestFirst.value) rows.sort((a, b) => b.oldest_rank - a.oldest_rank)
  return rows.map(group => ({ ...group, key: `group:${JSON.stringify([group.stock_location, group.factory_code, group.name])}` }))
})
const visibleGroups = computed(() => groups.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const visibleRows = computed(() => {
  const open = new Set(expanded.value)
  return visibleGroups.value.map(group => {
    const identity = { key: group.key, stockLocation: group.stock_location, factoryCode: group.factory_code, name: group.name }
    if (group.stock) {
      return { ...identity, stock: group.stock, arrivalTime: formatBusinessDateTime(group.stock.arrival_date) }
    }
    const detail = details.get(group.key)
    const placeholder = { key: `batches:${group.key}`, group, detail }
    if (!open.has(group.key)) return { ...identity, children: [placeholder] }
    const byId = new Map(detail?.rows.map(stock => [stock.id, stock]))
    const order = oldestFirst.value ? [...group.batch_ids].reverse() : group.batch_ids
    const minuteCounts = new Map<string, number>()
    const batches = order.flatMap(id => {
      const stock = byId.get(id)
      if (!stock) return []
      const arrivalTime = formatBusinessDateTime(stock.arrival_date)
      minuteCounts.set(arrivalTime, (minuteCounts.get(arrivalTime) ?? 0) + 1)
      return [{ key: `batch:${id}`, stock, arrivalTime, detailLoading: detail?.loading }]
    })
    for (const batch of batches) {
      if ((minuteCounts.get(batch.arrivalTime) ?? 0) > 1) batch.arrivalTime = batch.stock.arrival_date
    }
    return { ...identity, children: batches.length ? [...batches, ...(detail?.error ? [placeholder] : [])] : [placeholder] }
  })
})

watch([keyword, location], () => { page.value = 1 })
function onTimeSort({ order }: { order: 'ascending' | 'descending' | null }) {
  oldestFirst.value = order === 'ascending'
  page.value = 1
}
function expandChanged(row: StockGroup, isExpanded: boolean) {
  expanded.value = isExpanded ? [...new Set([...expanded.value, row.key])] : expanded.value.filter(key => key !== row.key)
  if (isExpanded) {
    const group = visibleGroups.value.find(group => group.key === row.key)
    if (group) void loadBatches(group)
  }
}

let active = true, revision = 0
async function loadBatches(group: StockGroup) {
  const previous = details.get(group.key)
  if (group.stock || previous?.loaded || previous?.loading) return
  const controller = new AbortController()
  pending.set(group.key, controller)
  const detail = reactive<BatchDetail>({ rows: previous?.rows ?? [], loading: true, loaded: false, error: '' })
  details.set(group.key, detail)
  try {
    const rows = await queryWarehouseStockBatches(group.batch_ids, controller.signal)
    if (controller.signal.aborted) return
    detail.rows = rows
    detail.loaded = true
  } catch (cause) {
    if (!controller.signal.aborted) detail.error = getApiErrorDetail(cause)?.message || '库存批次加载失败'
  } finally {
    if (pending.get(group.key) === controller) pending.delete(group.key)
    detail.loading = false
  }
}
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const loaded = await queryWarehouseStockGroups()
    if (!active || current !== revision) return
    for (const controller of pending.values()) controller.abort()
    pending.clear()
    stocks.value = loaded
    page.value = Math.min(page.value, Math.max(1, Math.ceil(groups.value.length / pageSize)))
    const visible = new Set(visibleGroups.value.map(group => group.key))
    for (const [key, detail] of details) {
      if (!visible.has(key)) details.delete(key)
      else { detail.loaded = false; detail.loading = false }
    }
    expanded.value = expanded.value.filter(key => visible.has(key))
    const open = new Set(expanded.value)
    for (const group of visibleGroups.value) if (open.has(group.key)) void loadBatches(group)
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
defineExpose({ refresh: load })
onMounted(load)
onBeforeUnmount(() => {
  active = false; revision += 1
  for (const controller of pending.values()) controller.abort()
})
</script>
<template>
  <DataTableCard class="warehouse-panel" v-model:search="keyword" search-placeholder="产品 / 配件">
<template #title>库存</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton>
<ElButton v-if="props.canManualStock" type="primary" @click="manualEntry = true">无来源入库</ElButton></template>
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
        <span v-else-if="row.group && !row.detail?.error">{{ row.detail?.loaded ? '无可用批次' : '加载中…' }}</span>
      </template></ElTableColumn>
      <ElTableColumn sortable="custom" prop="arrival_date" class-name="data-secondary" label="入库时间" width="180"><template #default="{ row }">{{ row.arrivalTime }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="100"><template #default="{ row }">
        <ElButton v-if="props.canDispatch && row.stock?.stock_location === 'transit'" link type="primary" :disabled="loading || row.detailLoading || BigInt(row.stock.available_quantity) <= 0n" @click="dispatching = row.stock">出料</ElButton>
        <ElTooltip v-else-if="row.group && row.detail?.error" :content="row.detail.error">
          <ElButton link type="primary" @click="loadBatches(row.group)">重新加载</ElButton>
        </ElTooltip>
        <span v-else-if="row.stock">—</span>
      </template></ElTableColumn>
    </ResizableTable>
    <WarehouseManualStockDialog v-if="manualEntry && props.canManualStock" @close="manualEntry = false" @saved="manualSaved" />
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
