<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { CustomerOrdersCard, type CustomerOrder, type OrderProduct } from '@/features/customer-orders'
import { PLAN_PERMISSIONS } from '@/permission/constants'
import { useAuthStore } from '@/stores/auth'
import PageHeader from '@/shared/layout/PageHeader.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { getApiErrorDetail } from '@/api/request'
import { queryOrderPlanLinks, type OrderPlanLink } from '../api/plans'
import OrderPlanCreateDialog from '../components/OrderPlanCreateDialog.vue'
import ProductionPlansCard from '../components/ProductionPlansCard.vue'
import PlanEditor from '../components/PlanEditor.vue'

const tab = ref('orders')
const auth = useAuthStore()
const selectingOrderId = ref<number>()
const selectedProductIds = ref<number[]>([])
const creating = ref<{ order: CustomerOrder; products: OrderProduct[] }>()
const plansRefreshVersion = ref(0)
const stockRefreshVersion = ref(0), stockCreating = ref(false), stockEditorBusy = ref(false)
function stockCreated() {
  stockCreating.value = false
  stockRefreshVersion.value++
}
const focusPlan = ref<{ planId: number; productId: number }>()
const focusOrder = ref<{ orderId: number }>()
const planLinks = ref<OrderPlanLink[]>([])
const linksLoading = ref(false), linksError = ref('')
let visibleOrders: CustomerOrder[] = []
let linksRequest: AbortController | undefined
const linksByProduct = computed(() => {
  const grouped = new Map<string, OrderPlanLink[]>()
  for (const link of planLinks.value) {
    const key = `${link.customer_order_id}:${link.product_id}`
    const links = grouped.get(key) || []
    links.push(link)
    grouped.set(key, links)
  }
  return grouped
})

async function loadLinks() {
  linksRequest?.abort()
  const current = new AbortController()
  linksRequest = current
  linksError.value = ''; linksLoading.value = true
  try {
    if (!visibleOrders.length) { planLinks.value = []; return }
    const result = await queryOrderPlanLinks(visibleOrders.map(order => order.id), current.signal)
    if (!current.signal.aborted) planLinks.value = result
  } catch (cause) {
    if (!current.signal.aborted) linksError.value = getApiErrorDetail(cause)?.message || '关联生产计划加载失败'
  } finally { if (!current.signal.aborted) linksLoading.value = false }
}

function ordersLoaded(orders: CustomerOrder[]) {
  cancelSelection()
  visibleOrders = orders
  void loadLinks()
}

function showPlan(link: OrderPlanLink) {
  focusPlan.value = { planId: link.plan_id, productId: link.product_id }
  tab.value = 'production'
}
function showOrder(orderId: number) {
  focusOrder.value = { orderId }
  tab.value = 'orders'
}

function planCreated() {
  creating.value = undefined
  plansRefreshVersion.value++
}

function cancelSelection() {
  selectingOrderId.value = undefined
  selectedProductIds.value = []
}

function selectOrder(order: CustomerOrder) {
  if (order.is_closed) return
  cancelSelection()
  selectingOrderId.value = order.id
}

function selectProduct(productId: number, checked: boolean) {
  selectedProductIds.value = checked
    ? [...new Set([...selectedProductIds.value, productId])]
    : selectedProductIds.value.filter(id => id !== productId)
}

function confirmSelection(order: CustomerOrder) {
  if (order.is_closed || selectingOrderId.value !== order.id || !auth.hasPermission(PLAN_PERMISSIONS.add)) return
  const products = order.items.filter(product => selectedProductIds.value.includes(product.product_id))
  if (!products.length) return
  creating.value = { order, products }
  cancelSelection()
}
onBeforeUnmount(() => linksRequest?.abort())
</script>

<template>
  <main class="plans-page">
    <PageHeader section-name="计划管理" page-title="生产计划" />
    <ElTabs v-model="tab" class="plan-tabs">
      <ElTabPane label="客户订单" name="orders">
        <CustomerOrdersCard :expanded-order-id="selectingOrderId" :focus-order="focusOrder" :refresh-version="plansRefreshVersion" @loaded="ordersLoaded">
          <template #feedback><LoadErrorAlert :message="linksError" :loading="linksLoading" @retry="loadLinks" /></template>
          <template #product-plans="{ order, product }">
            <span v-if="linksLoading">加载中</span>
            <div v-else class="plan-links">
              <ElButton v-for="link in linksByProduct.get(`${order.id}:${product.product_id}`) || []" :key="link.plan_id"
                link type="primary" @click="showPlan(link)">{{ link.plan_no }}</ElButton>
              <span v-if="!linksByProduct.has(`${order.id}:${product.product_id}`)">—</span>
            </div>
          </template>
          <template v-if="auth.hasPermission(PLAN_PERMISSIONS.add)" #product-prefix="{ order, product }">
            <ElCheckbox v-if="selectingOrderId === order.id" class="product-checkbox"
              :model-value="selectedProductIds.includes(product.product_id)" :aria-label="`选择${product.product_name}`"
              @change="(value: boolean | string | number) => selectProduct(product.product_id, Boolean(value))" @click.stop />
          </template>
          <template v-if="auth.hasPermission(PLAN_PERMISSIONS.add)" #order-actions="{ order }">
            <template v-if="selectingOrderId === order.id">
              <ElButton link type="primary" :disabled="!selectedProductIds.length" @click="confirmSelection(order)">确认</ElButton>
              <ElButton link @click="cancelSelection">取消</ElButton>
            </template>
            <ElButton v-else link type="primary" :disabled="order.is_closed || selectingOrderId !== undefined" @click="selectOrder(order)">创建计划</ElButton>
          </template>
        </CustomerOrdersCard>
      </ElTabPane>
      <ElTabPane label="生产计划" name="production" lazy><ProductionPlansCard :refresh-version="plansRefreshVersion" :focus="focusPlan" @show-order="showOrder" @changed="plansRefreshVersion++" /></ElTabPane>
      <ElTabPane label="备料计划" name="stock" lazy>
        <ProductionPlansCard kind="stock" :refresh-version="stockRefreshVersion" @changed="stockRefreshVersion++">
          <template #actions><ElButton v-if="auth.hasPermission(PLAN_PERMISSIONS.add)" type="primary" @click="stockCreating = true">创建计划</ElButton></template>
        </ProductionPlansCard>
      </ElTabPane>
    </ElTabs>
    <OrderPlanCreateDialog v-if="creating" :order="creating.order" :products="creating.products"
      @close="creating = undefined" @saved="planCreated" />
    <ElDialog v-model="stockCreating" title="创建备料计划" width="min(640px, 94vw)" align-center destroy-on-close
      :show-close="!stockEditorBusy" :close-on-click-modal="!stockEditorBusy" :close-on-press-escape="!stockEditorBusy">
      <PlanEditor v-if="stockCreating" initial-kind="stock" fixed-kind @busy="stockEditorBusy = $event" @saved="stockCreated" />
    </ElDialog>
  </main>
</template>

<style scoped>
.plans-page { padding: 32px; background: var(--erp-bg); min-width: 0; }
.plan-tabs :deep(.el-tabs__header) { margin: 0 0 24px; padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.plan-tabs :deep(.el-tabs__item) { height: 56px; }
.plan-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.product-checkbox { margin-right: 8px; vertical-align: middle; }
.plan-links { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.plan-links :deep(.el-button) { margin: 0; white-space: normal; overflow-wrap: anywhere; text-align: left; }
@media (max-width: 760px) { .plans-page { padding: 24px 16px; } }
</style>
