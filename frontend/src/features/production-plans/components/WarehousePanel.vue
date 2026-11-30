<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { onBeforeUnmount, onMounted, ref } from 'vue'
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
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const keyword = ref(''), location = ref<StockLocation>()
const appliedKeyword = ref(''), appliedLocation = ref<StockLocation>()
function search() { appliedKeyword.value = keyword.value.trim(); appliedLocation.value = location.value; page.value = 1; void load() }
function resetSearch() { keyword.value = ''; location.value = undefined; search() }
let active = true, revision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = props.departmentCode
      ? await queryDepartmentWarehouseStocks(page.value, props.departmentCode, timeQuery.value)
      : await queryWarehouseStocks(page.value, '', appliedLocation.value, undefined, { ...timeQuery.value, search: appliedKeyword.value })
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    stocks.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
defineExpose({ refresh: load })
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })

const localRows = localComputed(() => localFilter(stocks.value, keyword.value, ['product', 'material'], row => !location.value || row.stock_location === location.value))
</script>
<template>
  <DataTableCard class="warehouse-panel" :search="departmentCode ? undefined : keyword" @update:search="keyword = $event" search-placeholder="产品 / 配件" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>库存</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton>
<ElButton v-if="props.canDispatch" type="primary" @click="manualEntry = true">无来源入库</ElButton></template>
<template #filters><ElFormItem><ElSelect v-model="location" clearable placeholder="仓位" aria-label="筛选仓位" ><ElOption v-for="(name, code) in stockLocationNames" :key="code" :value="code" :label="name" /></ElSelect></ElFormItem></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ResizableTable width-key="warehouse.stocks" @sort-change="onTimeSort" v-loading="loading" :data="localRows" row-key="id" empty-text="暂无库存">
      <ElTableColumn label="仓位" width="120"><template #default="{ row }">{{ stockLocationNames[row.stock_location as keyof typeof stockLocationNames] }}</template></ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>


      <ElTableColumn label="来源部门/加工状态" min-width="200"><template #default="{ row }"><template v-if="row.stock_location === 'finished'">—</template><template v-else>{{ row.source_department || '—' }} / {{ row.processing_status || '—' }}</template></template></ElTableColumn>
      <ElTableColumn class-name="data-metric" label="库存/待出占用" width="154"><template #default="{ row }"><strong class="stock-count">{{ (BigInt(row.available_quantity) + BigInt(row.reserved_quantity)).toString() }}</strong><span class="divider"> / </span><span class="reserved-count">{{ row.reserved_quantity }}</span></template></ElTableColumn>
      <ElTableColumn sortable prop="arrival_date" class-name="data-secondary" label="入库时间" width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.arrival_date) }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="100"><template #default="{ row }">
        <ElButton v-if="props.canDispatch && row.stock_location === 'transit'" link type="primary" :disabled="loading" @click="dispatching = row">出料</ElButton>
        <span v-else>—</span>
      </template></ElTableColumn>
    </ResizableTable>
    <WarehouseManualStockDialog v-if="manualEntry && props.canDispatch" @close="manualEntry = false" @saved="manualSaved" />
    <WarehouseDispatchDialog v-if="dispatching && props.canDispatch" :stock="dispatching" @close="dispatching = undefined" @saved="dispatched" />
    <ElPagination v-model:current-page="page" :total="localRows.length" :page-size="50" layout="prev, pager, next, total"  />

</DataTableCard>
</template>
<style scoped>

.stock-count { color: var(--erp-success-strong); font-size: 18px; }
.reserved-count { color: var(--erp-warning-strong); font-weight: 600; }
.divider { color: var(--erp-text-muted); }
.el-pagination { margin-top: 16px; }

</style>
