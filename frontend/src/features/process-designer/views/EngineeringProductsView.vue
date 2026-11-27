<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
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
const keyword = ref(''), dates = ref<[string, string]>()
const appliedKeyword = ref(''), appliedDates = ref<[string, string]>()
function search() { appliedKeyword.value = keyword.value.trim(); appliedDates.value = dates.value ? [...dates.value] : undefined }
function resetSearch() { keyword.value = ''; dates.value = undefined; search() }
const page = ref(1)
const pageSize = 50
const filteredProducts = computed(() => {
  const value = appliedKeyword.value.trim().toLowerCase()
  return products.value.filter((product) => [
    product.customer_name,
    product.product_name,
    product.factory_code,
    product.customer_code,
  ].some((item) => item.toLowerCase().includes(value))
    && (!appliedDates.value || (product.updated_at.slice(0, 10) >= appliedDates.value[0] && product.updated_at.slice(0, 10) <= appliedDates.value[1])))
})

function loadProducts() {
  return store.loadProducts(page.value, pageSize)
}

onMounted(loadProducts)
</script>

<template>
  <main class="page-shell">
    <PageHeader section-name="工程管理" page-title="产品工程">
      <template #actions><ElButton v-permission="PRODUCT_PERMISSIONS.add" type="primary" @click="router.push('/products/new')">＋ 新建产品</ElButton></template>
    </PageHeader>
    <div class="overview-grid" aria-label="产品概览" :aria-busy="loading">
      <section class="overview-item"><span>产品总数</span><strong>{{ loading || productsError ? '—' : productTotal }}</strong></section>
      <section class="overview-item"><span>本页可用</span><strong>{{ loading || productsError ? '—' : products.filter(item => item.design_ready).length }}</strong></section>
      <section class="overview-item"><span>本页待完善</span><strong>{{ loading || productsError ? '—' : products.filter(item => !item.design_ready).length }}</strong></section>
    </div>
    <DataTableCard class="content-card">
<template #title>产品目录</template>
<template #actions><ElButton :loading="loading" @click="loadProducts">刷新</ElButton></template>
<template #summary><span class="result-count" v-if="!loading && !productsError">当前页 {{ filteredProducts.length }} 个，共 {{ productTotal }} 个产品</span></template>

<template #filters><SearchFilters @submit.prevent="search"><ElFormItem><ElInput v-model="keyword" clearable placeholder="产品 / 厂编（当前页）" aria-label="搜索当前页产品" /></ElFormItem>
        <ElFormItem><ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" clearable /></ElFormItem><ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="resetSearch">重置</ElButton></ElFormItem>
        </SearchFilters></template>

      <LoadErrorAlert :message="productsError" :loading="loading" @retry="loadProducts" />
      <ElTable v-if="!productsError" v-table-column-widths="'engineering.products'" v-loading="loading" :data="filteredProducts" table-layout="auto" :empty-text="loading ? '正在加载产品…' : appliedKeyword.trim() ? '当前页没有匹配的产品' : '暂无产品'">
        <ElTableColumn prop="customer_name" label="客户" min-width="150" />
        <ElTableColumn label="产品" min-width="220"><template #default="{ row }"><RouterLink class="record-title" :to="{ path: `/products/${row.id}`, query: { mode: 'view' } }">{{ row.product_name }}</RouterLink><small class="record-subtitle">{{ row.factory_code }}</small></template></ElTableColumn>
        <ElTableColumn prop="customer_code" label="客编" min-width="140" />
        <ElTableColumn label="版本" min-width="140" show-overflow-tooltip><template #default="{ row }">{{ row.version_value }}</template></ElTableColumn>
        <ElTableColumn label="可用状态" min-width="210">
          <template #default="{ row }">
            <div class="readiness-cell">
              <ElTag :type="row.design_ready ? 'success' : 'danger'" effect="light">
                {{ row.design_ready ? '可用' : '不可用' }}
              </ElTag>
              <span v-if="!row.design_ready">{{ row.design_ready_reason }}</span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="updated_at" label="更新时间" min-width="160"  :formatter="formatTimeCell" />
        <ElTableColumn label="操作" min-width="120" :fixed="compact ? false : 'right'">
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
      </ElTable>
      <ElPagination
        v-if="!productsError"
        v-model:current-page="page"
        class="pagination"
        layout="prev, pager, next, total"
        :page-size="pageSize"
        :total="productTotal"
        @current-change="loadProducts"
      />

</DataTableCard>
  </main>
</template>

<style scoped>
.page-shell { padding: 32px; }

.row-actions { display: flex; gap: 12px; } .row-actions :deep(.el-button) { margin: 0; }
.readiness-cell { display: grid; justify-items: start; gap: 6px; }
.readiness-cell > span:not(.el-tag) { color: var(--erp-text-muted); font-size: 12px; }
.pagination { margin-top: 24px; }
@media (max-width: 760px) { .page-shell { padding: 24px 16px; }   }
</style>
