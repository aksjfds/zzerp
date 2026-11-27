<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { labelName } from '@/shared/format/labelName'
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
const dates = ref<[string, string]>(), appliedDates = ref<[string, string]>()
const keyword = ref(''), location = ref<StockLocation>()
const appliedKeyword = ref(''), appliedLocation = ref<StockLocation>()
function search() { appliedDates.value = dates.value ? [...dates.value] : undefined; appliedKeyword.value = keyword.value.trim(); appliedLocation.value = location.value; page.value = 1; void load() }
function resetSearch() { dates.value = undefined; keyword.value = ''; location.value = undefined; search() }
let active = true, revision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = props.departmentCode
      ? await queryDepartmentWarehouseStocks(page.value, props.departmentCode)
      : await queryWarehouseStocks(page.value, appliedKeyword.value, appliedLocation.value, appliedDates.value)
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
</script>
<template>
  <DataTableCard class="warehouse-panel">
<template #title>库存</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton>
<ElButton v-if="props.canDispatch" type="primary" @click="manualEntry = true">无来源入库</ElButton></template>
<template #filters><SearchFilters v-if="!departmentCode" @submit.prevent="search">
      <ElFormItem><ElInput v-model="keyword" clearable maxlength="100" placeholder="产品 / 配件" aria-label="搜索库存" /></ElFormItem>
      <ElFormItem><ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" clearable /></ElFormItem>
      <ElFormItem><ElSelect v-model="location" clearable placeholder="仓位" aria-label="筛选仓位" ><ElOption v-for="(name, code) in stockLocationNames" :key="code" :value="code" :label="name" /></ElSelect></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="resetSearch">重置</ElButton></ElFormItem>
    </SearchFilters></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElTable v-if="!error" v-loading="loading" :data="stocks" row-key="id" empty-text="暂无库存">
      <ElTableColumn label="仓位" min-width="100"><template #default="{ row }">{{ stockLocationNames[row.stock_location as keyof typeof stockLocationNames] }}</template></ElTableColumn>
      <ElTableColumn class-name="data-primary" prop="product" label="产品" min-width="200" />
      <ElTableColumn class-name="data-primary" label="配件" min-width="190"><template #default="{ row }">{{ labelName(row.material) }}</template></ElTableColumn>
      <ElTableColumn label="版本" min-width="100"><template #default="{ row }">{{ row.version_value || '—' }}</template></ElTableColumn>
      <ElTableColumn label="来源部门/加工状态" min-width="200"><template #default="{ row }">{{ row.source_department || '—' }} / {{ row.processing_status || '—' }}</template></ElTableColumn>
      <ElTableColumn class-name="data-metric" label="库存/待出占用" min-width="170" align="right"><template #default="{ row }"><strong class="stock-count">{{ (BigInt(row.available_quantity) + BigInt(row.reserved_quantity)).toString() }}</strong><span class="divider"> / </span><span class="reserved-count">{{ row.reserved_quantity }}</span></template></ElTableColumn>
      <ElTableColumn class-name="data-secondary" label="入库时间" min-width="155"><template #default="{ row }">{{ formatBusinessDateTime(row.arrival_date) }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="100"><template #default="{ row }">
        <ElButton v-if="props.canDispatch && row.stock_location === 'transit'" link type="primary" :disabled="loading" @click="dispatching = row">出料</ElButton>
        <span v-else>—</span>
      </template></ElTableColumn>
    </ElTable>
    <WarehouseManualStockDialog v-if="manualEntry && props.canDispatch" @close="manualEntry = false" @saved="manualSaved" />
    <WarehouseDispatchDialog v-if="dispatching && props.canDispatch" :stocks="[dispatching]" @close="dispatching = undefined" @saved="dispatched" />
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />

</DataTableCard>
</template>
<style scoped>

.stock-count { color: var(--erp-success-strong); font-size: 18px; }
.reserved-count { color: var(--erp-warning-strong); font-weight: 600; }
.divider { color: var(--erp-text-muted); }
.el-pagination { margin-top: 16px; }

</style>
