<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { queryProductionDepartments, type ProductionDepartment } from '@/features/production-departments'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryProductionProgress, queryDepartmentWorkOrders, type ProgressPlan, type DepartmentWorkOrder, type WorkOrderSchedule } from '../api/plans'
import WorkOrderProgressCard from './WorkOrderProgressCard.vue'
import ProductProgressTree from './ProductProgressTree.vue'
import ProductionReportDialog from './ProductionReportDialog.vue'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'

const departments = ref<ProductionDepartment[]>([]), department = ref('')
const route = useRoute()
const router = useRouter()
function queryId(value: unknown) {
  if (typeof value !== 'string' || !/^\d+$/.test(value)) return undefined
  const id = Number(value)
  return Number.isSafeInteger(id) && id > 0 ? id : undefined
}
const focusPlanId = computed(() => queryId(route.query.planId))
const focusProductId = computed(() => queryId(route.query.productId))
let revealTarget = focusPlanId.value !== undefined
const reportDialog = ref(false)
const productionDepartments = computed(() => departments.value.filter(item => !item.is_warehouse))
const plans = ref<ProgressPlan[]>([]), orders = ref<DepartmentWorkOrder[]>([])
const planNo = ref(''), product = ref(''), page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const expandedProducts = ref(new Set<string>())
function productKey(planId: number, productId: number) { return `${planId}:${productId}` }
function productAnchor(planId: number, productId: number) { return `progress-product-${planId}-${productId}` }
function toggleProduct(planId: number, productId: number) {
  const key = productKey(planId, productId), next = new Set(expandedProducts.value)
  if (next.has(key)) next.delete(key); else next.add(key)
  expandedProducts.value = next
}
const ledger = ref<DepartmentWorkOrder>()
const pageSize = computed(() => department.value ? 50 : 20)
function applySchedule(updates: WorkOrderSchedule[]) {
  const byId = new Map(updates.map(item => [item.id, item]))
  const visibleOrders = [...orders.value, ...plans.value.flatMap(plan => plan.products.flatMap(item => item.materials.flatMap(material => material.work_orders)))]
  for (const order of visibleOrders) {
    const update = byId.get(order.id)
    if (update) Object.assign(order, update)
  }
}
let active = true, revision = 0, departmentRevision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''; plans.value = []; orders.value = []
  const filters = { page: page.value, plan_no: planNo.value.trim() || undefined, product_keyword: product.value.trim() || undefined }
  try {
    if (department.value) {
      const result = await queryDepartmentWorkOrders({ ...filters, department_code: department.value })
      if (!active || current !== revision) return
      orders.value = result.data; total.value = result.total
    } else {
      const result = await queryProductionProgress(focusPlanId.value
        ? { page: page.value, plan_id: focusPlanId.value } : filters)
      if (!active || current !== revision) return
      plans.value = result.data; total.value = result.total
      const visible = new Set(result.data.flatMap(plan => plan.products.map(item => productKey(plan.production_plan_id, item.product_id))))
      expandedProducts.value = new Set([...expandedProducts.value].filter(key => visible.has(key)))
      const planId = focusPlanId.value, productId = focusProductId.value
      if (revealTarget && planId && productId && visible.has(productKey(planId, productId))) {
        revealTarget = false
        expandedProducts.value = new Set([...expandedProducts.value, productKey(planId, productId)])
        await nextTick()
        if (active && current === revision) document.getElementById(productAnchor(planId, productId))?.scrollIntoView({ block: 'nearest' })
      }
    }
    if (page.value > 1 && total.value <= (page.value - 1) * pageSize.value) { page.value = Math.max(1, Math.ceil(total.value / pageSize.value)); await load() }
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '生产看板加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function search() {
  if (focusPlanId.value) {
    void router.replace({ query: { ...route.query, planId: undefined, productId: undefined } })
    return
  }
  page.value = 1
  expandedProducts.value = new Set()
  void load()
}
function showAllOrders() {
  department.value = ''
  planNo.value = ''
  product.value = ''
  search()
}
watch([focusPlanId, focusProductId], ([planId]) => {
  if (planId) department.value = ''
  revealTarget = planId !== undefined
  page.value = 1
  expandedProducts.value = new Set()
  void load()
})
async function initialize() {
  const current = ++departmentRevision
  loading.value = true
  try {
    const result = await queryProductionDepartments()
    if (!active || current !== departmentRevision) return
    departments.value = result
    await load()
  } catch (cause) { if (active && current === departmentRevision) { error.value = getApiErrorDetail(cause)?.message || '部门加载失败'; loading.value = false } }
}
onMounted(initialize)
onBeforeUnmount(() => { active = false; revision += 1; departmentRevision += 1 })
</script>
<template>
  <ElTabs v-model="department" class="department-tabs" @tab-change="search"><ElTabPane label="全部计划" name="" /><ElTabPane v-for="item in productionDepartments" :key="item.code" :label="item.name" :name="item.code" /></ElTabs>
  <DataTableCard class="progress-controls">
<template #title>生产进度</template>
<template #actions><ElButton :loading="loading" @click="initialize">刷新</ElButton>
<ElButton :disabled="loading || !departments.length" @click="reportDialog = true">导出报表</ElButton>
<ElButton v-if="focusPlanId" @click="showAllOrders">返回全部计划</ElButton></template>

<template #filters><SearchFilters @submit.prevent="search">
      <ElFormItem><ElInput aria-label="计划号" v-model="planNo" clearable maxlength="200" placeholder="计划号" /></ElFormItem>
      <ElFormItem><ElInput aria-label="产品" v-model="product" clearable maxlength="200" placeholder="产品 / 配件" /></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="showAllOrders">重置</ElButton></ElFormItem>
    </SearchFilters></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="initialize" />
  </DataTableCard>
    <div v-if="!error" v-loading="loading" class="progress-content">
      <ElEmpty v-if="!loading && !(department ? orders.length : plans.length)" description="暂无生产任务" />
      <div v-if="department" class="route-list"><WorkOrderProgressCard v-for="order in orders" :key="order.id" :order="order" department-view tree-style @ledger="ledger = $event" @scheduled="applySchedule" /></div>
      <div v-else class="plan-cards">
        <DataTableCard v-for="plan in plans" :key="plan.production_plan_id">
          <template #title>{{ plan.plan_no }}</template>
          <template #summary><span class="plan-customer">{{ plan.customer_name }}</span></template>
          <div class="route-list"><ProductProgressTree v-for="item in plan.products" :key="item.product_id" :id="productAnchor(plan.production_plan_id, item.product_id)" :product="item" :plan-id="plan.production_plan_id" :expanded="expandedProducts.has(productKey(plan.production_plan_id, item.product_id))" @toggle="toggleProduct(plan.production_plan_id, item.product_id)" @scheduled="applySchedule" /></div>
        </DataTableCard>
      </div>
    </div>
    <ElPagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next, total" @current-change="load" />
    <ProductionReportDialog v-if="reportDialog" :departments="departments" :initial-department="department || undefined" :initial-plan-no="planNo" @close="reportDialog = false" />
    <DepartmentMovementDialog v-if="ledger" :key="ledger.id" :order="ledger" @close="ledger = undefined" />

</template>
<style scoped>
.department-tabs { margin-bottom: 24px; }
.department-tabs :deep(.el-tabs__header) { margin: 0; padding: 0 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.department-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.department-tabs :deep(.el-tabs__item) { height: 56px; }
@media (max-width: 760px) { .department-tabs :deep(.el-tabs__header) { padding-inline: 16px; } }

.route-list { display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; }
.progress-controls :deep(.search-filters) { margin-bottom: 0; }
.progress-content { margin-top: 24px; min-height: 80px; }
.plan-cards { display: grid; gap: 24px; min-width: 0; }
.plan-customer { display: block; margin-top: 6px; color: var(--erp-text-secondary); font-size: 13px; }
.material-section { min-width: 0; margin-bottom: 28px; }
.material-section h3 { margin: 0 0 6px; font-size: 17px; color: var(--erp-text); overflow-wrap: anywhere; }
.material-section > p { margin: 0 0 12px; font-size: 13px; color: var(--erp-text-secondary); }
.el-pagination { margin-top: 24px; max-width: 100%; overflow-x: auto; }

</style>
