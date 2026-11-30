<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void loadProducts() })
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatTimeCell } from '@/shared/format/dateTime'
import { useCompactViewport } from '@/shared/layout/useCompactViewport'

import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useRouter } from 'vue-router'
import PageHeader from '@/shared/layout/PageHeader.vue'
import { useEngineeringProductsStore } from '../stores/engineeringProducts'
import { PRODUCT_PERMISSIONS } from '@/permission/constants'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'

const compact = useCompactViewport()
const router = useRouter()
const store = useEngineeringProductsStore()
const { loading, products, productTotal, productsError } = storeToRefs(store)
const keyword = ref('')
const appliedKeyword = ref('')
function search() { appliedKeyword.value = keyword.value.trim() }
function resetSearch() { keyword.value = ''; search() }
const page = ref(1)
const pageSize = 50
const filteredProducts = computed(() => {
  const value = keyword.value.trim().toLowerCase()
  return products.value.filter((product) => [
    product.product_name,
    product.factory_code,
  ].some((item) => item.toLowerCase().includes(value)))
})

function loadProducts() {
  return store.loadProducts(page.value, pageSize, timeQuery.value)
}

onMounted(loadProducts)
</script>

<template>
  <main class="page-shell">
    <PageHeader section-name="工程管理" page-title="产品工程">
      <template #actions><ElButton v-permission="PRODUCT_PERMISSIONS.add" type="primary" @click="router.push('/products/new')">＋ 新建产品</ElButton></template>
    </PageHeader>
    <div class="overview-grid" aria-label="产品概览" :aria-busy="loading">
      <section class="overview-item card-motion"><span>产品总数</span><strong>{{ !products.length && (loading || productsError) ? '—' : productTotal }}</strong></section>
      <section class="overview-item card-motion"><span>本页可用</span><strong>{{ !products.length && (loading || productsError) ? '—' : products.filter(item => item.design_ready).length }}</strong></section>
      <section class="overview-item card-motion"><span>本页待完善</span><strong>{{ !products.length && (loading || productsError) ? '—' : products.filter(item => !item.design_ready).length }}</strong></section>
    </div>
    <DataTableCard class="content-card" v-model:search="keyword" search-placeholder="产品 / 厂编（当前页）" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>产品目录</template>
<template #actions><ElButton :loading="loading" @click="loadProducts">刷新</ElButton></template>
<template #summary><span class="result-count" v-if="products.length">当前页 {{ filteredProducts.length }} 个，共 {{ productTotal }} 个产品</span></template>



      <LoadErrorAlert :message="productsError" :loading="loading" @retry="loadProducts" />
      <ResizableTable width-key="engineering.products" @sort-change="onTimeSort" v-loading="loading" :data="filteredProducts" :empty-text="loading ? '正在加载产品…' : appliedKeyword.trim() ? '当前页没有匹配的产品' : '暂无产品'">
        <ElTableColumn prop="customer_name" label="客户" min-width="150" />
        <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          <template v-if="field.key === 'name'"><RouterLink class="record-title" :to="{ path: `/products/${materialRow.id}`, query: { mode: 'view' } }">{{ materialIdentity(materialRow).name }}</RouterLink></template>
          <template v-else>{{ materialIdentity(materialRow)[field.key] }}</template>
        </template>
      </ElTableColumn>
        <ElTableColumn prop="customer_code" label="客编" min-width="140" />

        <ElTableColumn label="可用状态" width="200">
          <template #default="{ row }">
            <div class="readiness-cell">
              <ElTag :type="row.design_ready ? 'success' : 'danger'" effect="light">
                {{ row.design_ready ? '可用' : '不可用' }}
              </ElTag>
              <span v-if="!row.design_ready">{{ row.design_ready_reason }}</span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn sortable prop="updated_at" label="更新时间" width="160"  :formatter="formatTimeCell" />
        <ElTableColumn label="操作" width="120" :fixed="compact ? false : 'right'">
          <template #default="{ row }">
            <div class="row-actions">
              <ElButton
                v-permission="PRODUCT_PERMISSIONS.view"
                link
                @click="router.push({ path: `/products/${row.id}`, query: { mode: 'view'} })"
              >查看</ElButton>
              <ElButton
                v-permission="PRODUCT_PERMISSIONS.edit"
                link
                type="primary"
                @click="router.push({ path: `/products/${row.id}`, query: { mode: 'edit' } })"
              >编辑</ElButton>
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

.row-actions { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 12px; }
.row-actions :deep(.el-button) { margin: 0; }
.readiness-cell { display: grid; justify-items: start; gap: 6px; }
.readiness-cell > span:not(.el-tag) { color: var(--erp-text-muted); font-size: 12px; }
.pagination { margin-top: 24px; }
@media (max-width: 760px) { .page-shell { padding: 24px 16px; }   }
</style>
