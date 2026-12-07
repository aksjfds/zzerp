<script setup lang="ts">
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useRoute, useRouter } from 'vue-router'
import { queryProductionDepartments, type ProductionDepartment } from '@/features/production-departments'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryProductionProgress, type ProgressPlan } from '../api/plans'
import ProductProgressTree from './ProductProgressTree.vue'
import ProductionReportDialog from './ProductionReportDialog.vue'

const departments = ref<ProductionDepartment[]>([])
const route = useRoute()
const auth = useAuthStore()
const router = useRouter()
function queryId(value: unknown) {
  if (typeof value !== 'string' || !/^\d+$/.test(value)) return undefined
  const id = Number(value)
  return Number.isSafeInteger(id) && id > 0 ? id : undefined
}
const focusPlanId = computed(() => queryId(route.query.planId))
const focusPlanItemId = computed(() => queryId(route.query.planItemId))
type ScheduleTarget = { startScheduling: () => void }
const productTrees = new Map<string, ScheduleTarget>()
let consumedSchedule: string | undefined
function registerProductTree(planId: number, planItemId: number, instance: unknown) {
  const key = productKey(planId, planItemId)
  if (instance && typeof instance === 'object' && 'startScheduling' in instance && typeof instance.startScheduling === 'function') {
    productTrees.set(key, instance as ScheduleTarget)
  } else productTrees.delete(key)
}
let revealTarget = focusPlanId.value !== undefined
const reportDialog = ref(false)
const plans = ref<ProgressPlan[]>([])
const planNo = ref(''), page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const expandedProducts = ref(new Set<string>())
function productKey(planId: number, planItemId: number) { return `${planId}:${planItemId}` }
function productAnchor(planId: number, planItemId: number) { return `progress-product-${planId}-${planItemId}` }
function toggleProduct(planId: number, planItemId: number) {
  const key = productKey(planId, planItemId), next = new Set(expandedProducts.value)
  if (next.has(key)) next.delete(key); else next.add(key)
  expandedProducts.value = next
}
const pageSize = 20
let active = true, revision = 0, departmentRevision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await queryProductionProgress({ page: page.value, plan_id: focusPlanId.value, summary: true })
    if (!active || current !== revision) return
    plans.value = result.data; total.value = result.total
    const visible = new Set(result.data.flatMap(plan => plan.products.map(item => productKey(plan.production_plan_id, item.plan_item_id))))
    expandedProducts.value = new Set([...expandedProducts.value].filter(key => visible.has(key)))
    const planId = focusPlanId.value, planItemId = focusPlanItemId.value
    if (revealTarget && planId && planItemId && visible.has(productKey(planId, planItemId))) {
      revealTarget = false
      expandedProducts.value = new Set([...expandedProducts.value, productKey(planId, planItemId)])
      await nextTick()
      if (active && current === revision) {
        document.getElementById(productAnchor(planId, planItemId))?.scrollIntoView({ block: 'nearest' })
        const intent = typeof route.query.schedule === 'string' ? route.query.schedule : undefined
        if (intent && intent !== consumedSchedule) {
          const target = productTrees.get(productKey(planId, planItemId))
          if (target) { consumedSchedule = intent; target.startScheduling() }
        }
      }
    }
    if (page.value > 1 && total.value <= (page.value - 1) * pageSize) { page.value = Math.max(1, Math.ceil(total.value / pageSize)); await load() }
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '生产看板加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function search() {
  if (focusPlanId.value) {
    void router.replace({ query: { ...route.query, planId: undefined, planItemId: undefined, schedule: undefined } })
    return
  }
  page.value = 1
  expandedProducts.value = new Set()
  void load()
}
function showAllOrders() {
  planNo.value = ''
  search()
}
watch([focusPlanId, focusPlanItemId, () => route.query.schedule], ([planId], [previousPlanId]) => {
  if (planId !== previousPlanId) { plans.value = []; total.value = 0 }
  if (planId) planNo.value = ''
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
onBeforeUnmount(() => { active = false; revision += 1; departmentRevision += 1; productTrees.clear() })
const searchablePlans = computed(() => plans.value.map(plan => ({
  original: plan, plan_no: plan.plan_no,
  products: plan.products.map(product => ({
    factory_code: product.factory_code, product_name: product.product_name, materials: product.search_materials,
  })),
})))
const localPlans = computed(() => localFilter(searchablePlans.value, planNo.value,
  ['plan_no', 'factory_code', 'product_name', 'part_no', 'part_name']).map(plan => plan.original))
</script>
<template>
  <SearchFilters class="progress-filters" aria-label="生产计划搜索">
    <ElFormItem>
      <ElInput v-model="planNo" placeholder="计划号 / 产品 / 配件" aria-label="计划号 / 产品 / 配件" clearable maxlength="200" />
    </ElFormItem>
    <div class="search-actions">
      <ElButton :loading="loading" @click="initialize">刷新</ElButton>
      <ElButton v-if="auth.hasPermission('plan:report-export')" :disabled="loading || !departments.length" @click="reportDialog = true">导出报表</ElButton>
      <ElButton v-if="focusPlanId" @click="showAllOrders">返回全部计划</ElButton>
    </div>
  </SearchFilters>
  <LoadErrorAlert :message="error" :loading="loading" @retry="initialize" />
  <div v-loading="loading" class="progress-content">
    <ElEmpty v-if="!loading && !localPlans.length" description="暂无生产任务" />
    <div class="plan-cards">
      <DataTableCard v-for="plan in localPlans" :key="plan.production_plan_id">
        <template #title>{{ plan.plan_no }}</template>
        <template #summary><span class="plan-customer">{{ plan.customer_name }}</span></template>
        <div class="route-list"><ProductProgressTree v-for="item in plan.products" :ref="instance => registerProductTree(plan.production_plan_id, item.plan_item_id, instance)" :key="item.plan_item_id" :id="productAnchor(plan.production_plan_id, item.plan_item_id)" :product="item" :plan-id="plan.production_plan_id" :expanded="expandedProducts.has(productKey(plan.production_plan_id, item.plan_item_id))" @toggle="toggleProduct(plan.production_plan_id, item.plan_item_id)" /></div>
      </DataTableCard>
    </div>
  </div>
  <ElPagination v-model:current-page="page" :page-size="pageSize" :total="total" @current-change="load" layout="prev, pager, next, total" />
  <ProductionReportDialog v-if="reportDialog" :departments="departments" :initial-plan-no="planNo" @close="reportDialog = false" />

</template>
<style scoped>
.progress-filters :deep(.el-form-item) { flex: 0 1 420px; }
@media (max-width: 600px) { .progress-filters :deep(.el-form-item) { flex-basis: 100%; } }

.route-list { display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; }
.progress-content { margin-top: 24px; min-height: 80px; }
.plan-cards { display: grid; gap: 24px; min-width: 0; }
.plan-customer { display: block; margin-top: 6px; color: var(--erp-text-secondary); font-size: 13px; }
.el-pagination { margin-top: 24px; max-width: 100%; overflow-x: auto; }

</style>
