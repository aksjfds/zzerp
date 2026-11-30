<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import type { WarehouseStock } from '../api/warehouse'
import { querySalesFinishedStocks } from '../api/salesDispatch'

const props = defineProps<{ refreshVersion?: number }>()
const rows = ref<WarehouseStock[]>([]), total = ref(0), page = ref(1)
const loading = ref(false), error = ref(''), product = ref('')
let active = true, revision = 0
let applied: { product: string } = { product: '' }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await querySalesFinishedStocks(page.value, '', undefined, { ...timeQuery.value, search: applied.product })
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '成品库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function search() { applied = { product: product.value.trim() }; page.value = 1; void load() }
function reset() { product.value = ''; search() }
onMounted(load)
watch(() => props.refreshVersion, load)
onBeforeUnmount(() => { active = false; revision++ })

const localRows = localComputed(() => localFilter(rows.value, product.value, ['product', 'factory_code', 'product_name'], () => true))
</script>
<template>
  <DataTableCard v-model:search="product" search-placeholder="产品 / 厂编" @search="search" @reset-search="reset" :search-loading="loading">
    <template #title>成品库存</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>
    <template #before-filters><LoadErrorAlert :message="error" :loading="loading" @retry="load" /></template>

    <ResizableTable width-key="sales.finished-stocks" @sort-change="onTimeSort" :data="localRows" row-key="id" v-loading="loading">
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>

      <ElTableColumn label="库存 / 占用" width="154"><template #default="{ row }"><strong class="stock-count">{{ Number(row.available_quantity) + Number(row.reserved_quantity) }}</strong><span class="divider"> / </span><span class="reserved-count">{{ row.reserved_quantity }}</span></template></ElTableColumn>
      <ElTableColumn class-name="data-metric" prop="available_quantity" label="可用库存" width="90" />
      <ElTableColumn sortable prop="arrival_date" class-name="data-secondary" label="入库时间" width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.arrival_date) }}</template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="localRows.length" :page-size="50" layout="prev, pager, next, total"  />
  </DataTableCard>
</template>
<style scoped>
.stock-count { color: var(--erp-success-strong); font-size: 18px; }
.reserved-count { color: var(--erp-warning-strong); font-weight: 600; }
.divider { color: var(--erp-text-muted); }
</style>
