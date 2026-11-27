<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import type { WarehouseStock } from '../api/warehouse'
import { querySalesFinishedStocks } from '../api/salesDispatch'

const props = defineProps<{ refreshVersion?: number }>()
const rows = ref<WarehouseStock[]>([]), total = ref(0), page = ref(1)
const loading = ref(false), error = ref(''), product = ref(''), dates = ref<[string, string]>()
let active = true, revision = 0
let applied: { product: string; dates?: [string, string] } = { product: '' }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await querySalesFinishedStocks(page.value, applied.product, applied.dates)
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '成品库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function search() { applied = { product: product.value.trim(), dates: dates.value ? [...dates.value] : undefined }; page.value = 1; void load() }
function reset() { product.value = ''; dates.value = undefined; search() }
onMounted(load)
watch(() => props.refreshVersion, load)
onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <DataTableCard>
    <template #title>成品库存</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>
    <template #before-filters><LoadErrorAlert :message="error" :loading="loading" @retry="load" /></template>
    <template #filters><SearchFilters @submit.prevent="search">
      <ElFormItem><ElInput v-model="product" placeholder="产品 / 厂编" clearable maxlength="100" /></ElFormItem>
      <ElFormItem><ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" /></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="reset">重置</ElButton></ElFormItem>
    </SearchFilters></template>
    <ElTable :data="rows" row-key="id" v-loading="loading">
      <ElTableColumn class-name="data-primary" prop="product" label="产品" min-width="220" />
      <ElTableColumn class-name="data-reference" prop="version_value" label="版本" min-width="100" />
      <ElTableColumn label="库存 / 占用" min-width="160" align="right"><template #default="{ row }"><strong class="stock-count">{{ Number(row.available_quantity) + Number(row.reserved_quantity) }}</strong><span class="divider"> / </span><span class="reserved-count">{{ row.reserved_quantity }}</span></template></ElTableColumn>
      <ElTableColumn class-name="data-metric" prop="available_quantity" label="可用库存" min-width="120" align="right" />
      <ElTableColumn class-name="data-secondary" label="入库时间" min-width="180"><template #default="{ row }">{{ formatBusinessDateTime(row.arrival_date) }}</template></ElTableColumn>
    </ElTable>
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
  </DataTableCard>
</template>
<style scoped>
.stock-count { color: var(--erp-success-strong); font-size: 18px; }
.reserved-count { color: var(--erp-warning-strong); font-weight: 600; }
.divider { color: var(--erp-text-muted); }
</style>
