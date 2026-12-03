<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useRouter } from 'vue-router'
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatTimeCell } from '@/shared/format/dateTime'
import { useCompactViewport } from '@/shared/layout/useCompactViewport'
import PageHeader from '@/shared/layout/PageHeader.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { productVersionKey, productVersionStatusLabels, type ProductSummary } from '../domain/types'
import { useEngineeringProductsStore } from '../stores/engineeringProducts'
import { PRODUCT_PERMISSIONS } from '@/permission/constants'

const compact = useCompactViewport()
const router = useRouter()
const store = useEngineeringProductsStore()
const { loading, products, productsError } = storeToRefs(store)
const keyword = ref('')
const customers = ref<string[]>([])
const sortOrder = ref<'ascending' | 'descending' | null>('descending')
const page = ref(1)
const focusedProductId = ref<number | null>(null)
let pageBeforeFocus = 1
const pageSize = 50
const customerOptions = computed(() => {
  const options = new Map(products.value.map(product => [String(product.customer_id), product.customer_name]))
  return [...options].sort((a, b) => a[1].localeCompare(b[1], 'zh-CN'))
    .map(([value, name]) => ({ text: name || '未关联客户', value }))
})
const filteredProducts = computed(() => {
  const customer = customers.value[0]
  const matches = focusedProductId.value === null
    ? localFilter(products.value, keyword.value, [
      'customer_name', 'customer_code', 'factory_code', 'product_name', 'version_value',
    ], product => customer === undefined || customer === String(product.customer_id))
    : products.value.filter(product => product.id === focusedProductId.value)
  const order = sortOrder.value === 'ascending' ? 1 : -1
  return matches.sort((a, b) => order * (a.updated_at.localeCompare(b.updated_at) || a.id - b.id) || b.version - a.version)
})
const visibleProducts = computed(() => filteredProducts.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const emptyText = computed(() => loading.value ? '正在加载产品…'
  : keyword.value.trim() || customers.value.length ? '没有匹配的产品' : '暂无产品')

function filterCustomers(filters: Record<string, string[]>) {
  customers.value = filters.customer_id ?? []
}

function sortProducts({ order }: { order: typeof sortOrder.value }) {
  sortOrder.value = order
}

function toggleProduct(productId: number) {
  if (focusedProductId.value === productId) {
    focusedProductId.value = null
    page.value = pageBeforeFocus
    return
  }
  pageBeforeFocus = page.value
  focusedProductId.value = productId
  page.value = 1
}

watch([keyword, customers], () => {
  focusedProductId.value = null
  page.value = 1
})
watch(sortOrder, () => { page.value = 1 })
watch(products, rows => {
  if (focusedProductId.value !== null && !rows.some(row => row.id === focusedProductId.value)) {
    toggleProduct(focusedProductId.value)
  }
})
watch(customerOptions, options => {
  const available = new Set(options.map(option => option.value))
  const selected = customers.value.filter(id => available.has(id))
  if (selected.length !== customers.value.length) customers.value = selected
})
watch(() => filteredProducts.value.length, count => {
  page.value = Math.min(page.value, Math.max(1, Math.ceil(count / pageSize)))
})

onMounted(store.loadProducts)
</script>

<template>
  <main class="page-shell">
    <PageHeader section-name="工程管理" page-title="工程资料" />
    <DataTableCard class="content-card" v-model:search="keyword" search-placeholder="搜索客户、客编、厂编、产品或版本">
      <template #title>产品目录</template>
      <template #actions>
        <ElButton :loading="loading" @click="store.loadProducts">刷新</ElButton>
        <ElButton v-permission="PRODUCT_PERMISSIONS.add" type="primary" @click="router.push('/products/new')">＋ 新建产品</ElButton>
      </template>
      <LoadErrorAlert :message="productsError" :loading="loading" @retry="store.loadProducts" />
      <ResizableTable width-key="engineering.products" v-loading="loading" :data="visibleProducts" :row-key="productVersionKey"
        :default-sort="{ prop: 'updated_at', order: 'descending' }" :empty-text="emptyText"
        @sort-change="sortProducts" @filter-change="filterCustomers">
        <ElTableColumn prop="customer_name" label="客户" min-width="120" column-key="customer_id"
          :filters="customerOptions" :filtered-value="customers" :filter-multiple="false" />
        <ElTableColumn prop="customer_code" label="客编" width="120" class-name="data-reference" />
        <ElTableColumn prop="factory_code" label="厂编" width="112" class-name="data-reference" />
        <ElTableColumn prop="product_name" label="产品" min-width="200" class-name="data-primary">
          <template #default="{ row }">
            <ElButton link type="primary" class="record-title product-scope"
              :aria-pressed="focusedProductId === row.id"
              :title="focusedProductId === row.id ? '恢复产品目录' : '筛选此产品的所有版本'"
              @click="toggleProduct(row.id)">{{ row.product_name }}</ElButton>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="version_value" label="版本" width="82" />
        <ElTableColumn label="状态" width="92">
          <template #default="{ row }">
            <ElTooltip :disabled="row.design_ready || !row.design_ready_reason" :content="row.design_ready_reason" effect="light">
              <ElTag :type="row.version_status === 'published' ? 'success' : row.version_status === 'draft' ? 'warning' : 'info'" effect="light">
                {{ productVersionStatusLabels[(row as ProductSummary).version_status] }}
              </ElTag>
            </ElTooltip>
          </template>
        </ElTableColumn>
        <ElTableColumn sortable="custom" prop="updated_at" label="更新时间" width="156" :formatter="formatTimeCell" />
        <ElTableColumn label="操作" width="90" :fixed="compact ? false : 'right'">
          <template #default="{ row }">
            <div class="row-actions">
              <ElButton
                v-permission="PRODUCT_PERMISSIONS.view"
                link
                @click="router.push({ path: `/products/${row.id}`, query: { mode: 'view', version: String(row.version) } })"
              >查看</ElButton>
            </div>
          </template>
        </ElTableColumn>
      </ResizableTable>
      <ElPagination
        v-model:current-page="page"
        class="pagination"
        layout="prev, pager, next, total"
        :page-size="pageSize"
        :total="filteredProducts.length"
      />
    </DataTableCard>
  </main>
</template>

<style scoped>
.page-shell { padding: 32px; }

.product-scope { max-width: 100%; }
.product-scope :deep(span) { display: block; overflow: hidden; text-overflow: ellipsis; }
.product-scope[aria-pressed="true"] { text-decoration: underline; text-underline-offset: 4px; }
.row-actions { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 12px; }
.row-actions :deep(.el-button) { margin: 0; }
.pagination { margin-top: 24px; }
@media (max-width: 760px) { .page-shell { padding: 24px 16px; }   }
</style>
