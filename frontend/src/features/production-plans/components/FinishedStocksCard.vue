<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { localFilter } from '@/shared/table/localFilter'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { stockLocationNames, type WarehouseStock } from '../api/warehouse'
import { querySalesFinishedStocks } from '../api/salesDispatch'

const props = defineProps<{ refreshVersion?: number }>()
const rows = ref<WarehouseStock[]>([]), page = ref(1)
const loading = ref(false), error = ref(''), product = ref('')
let active = true, revision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const batches: WarehouseStock[] = []
    for (let nextPage = 1; ; nextPage++) {
      const result = await querySalesFinishedStocks(nextPage, '')
      if (!active || current !== revision) return
      batches.push(...result.data)
      if (!result.data.length || batches.length >= result.total) break
    }
    rows.value = [...new Map(batches.map(row => [row.id, row])).values()]
    page.value = Math.min(page.value, Math.max(1, Math.ceil(filteredRows.value.length / 50)))
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '成品库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
const groups = computed(() => {
  const grouped = new Map<string, {
    key: string; product: string; factoryCode: string; name: string; version: string
    stock: bigint; available: bigint; reserved: bigint
  }>()
  for (const batch of rows.value) {
    const identity = materialIdentity(batch)
    const key = JSON.stringify([batch.stock_location, identity.factoryCode, identity.name, identity.version])
    const row = grouped.get(key) ?? { key, product: batch.product, ...identity, stock: 0n, available: 0n, reserved: 0n }
    row.available += BigInt(batch.available_quantity)
    row.reserved += BigInt(batch.reserved_quantity)
    row.stock = row.available + row.reserved
    grouped.set(key, row)
  }
  return [...grouped.values()]
})
const filteredRows = computed(() => localFilter(groups.value, product.value, ['product', 'factoryCode', 'name']))
const visibleRows = computed(() => filteredRows.value.slice((page.value - 1) * 50, page.value * 50))
watch(product, () => { page.value = 1 })
watch(() => props.refreshVersion, load)
onMounted(load)
onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <DataTableCard v-model:search="product" search-placeholder="产品 / 厂编">
    <template #title>成品库存</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>
    <template #before-filters><LoadErrorAlert :message="error" :loading="loading" @retry="load" /></template>

    <ResizableTable width-key="sales.finished-stocks" :data="visibleRows" row-key="key" v-loading="loading">
      <ElTableColumn label="仓位" width="110"><template #default>{{ stockLocationNames.finished }}</template></ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialRow[field.key] }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源部门/加工状态" min-width="160"><template #default>—</template></ElTableColumn>

      <ElTableColumn label="库存 / 占用" width="154"><template #default="{ row }"><strong class="stock-count">{{ row.stock }}</strong><span class="divider"> / </span><span class="reserved-count">{{ row.reserved }}</span></template></ElTableColumn>
      <ElTableColumn class-name="data-metric" label="可用库存" width="90"><template #default="{ row }">{{ row.available }}</template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="filteredRows.length" :page-size="50" layout="prev, pager, next, total"  />
  </DataTableCard>
</template>
<style scoped>
.stock-count { color: var(--erp-success-strong); font-size: 18px; }
.reserved-count { color: var(--erp-warning-strong); font-weight: 600; }
.divider { color: var(--erp-text-muted); }
</style>
