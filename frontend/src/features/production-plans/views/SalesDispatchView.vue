<script setup lang="ts">
import { ref } from 'vue'
import { CustomerOrdersCard, type CustomerOrder, type OrderProduct } from '@/features/customer-orders'
import { useAuthStore } from '@/stores/auth'
import PageHeader from '@/shared/layout/PageHeader.vue'
import FinishedStocksCard from '../components/FinishedStocksCard.vue'
import SalesDispatchDialog from '../components/SalesDispatchDialog.vue'
import SalesDispatchRecordsCard from '../components/SalesDispatchRecordsCard.vue'

const auth = useAuthStore()
const tab = ref('stocks'), refreshVersion = ref(0), selectingOrderId = ref<number>(), selectedProductIds = ref<number[]>([])
const shipping = ref<{ order: CustomerOrder; products: OrderProduct[] }>()
function cancelSelection() { selectingOrderId.value = undefined; selectedProductIds.value = [] }
function selectOrder(order: CustomerOrder) { cancelSelection(); selectingOrderId.value = order.id }
function selectProduct(id: number, checked: boolean) {
  selectedProductIds.value = checked ? [...new Set([...selectedProductIds.value, id])] : selectedProductIds.value.filter(value => value !== id)
}
function confirmSelection(order: CustomerOrder) {
  if (selectingOrderId.value !== order.id || !selectedProductIds.value.length) return
  shipping.value = { order, products: order.items.filter(product => selectedProductIds.value.includes(product.product_id)) }
  cancelSelection()
}
function saved() { shipping.value = undefined; refreshVersion.value++ }
</script>
<template>
  <main class="sales-page">
    <PageHeader section-name="业务部" page-title="销售出库" />
    <ElTabs v-model="tab" class="sales-tabs">
      <ElTabPane label="库存" name="stocks"><FinishedStocksCard :refresh-version="refreshVersion" /></ElTabPane>
      <ElTabPane label="客户订单" name="orders" lazy>
        <CustomerOrdersCard :expanded-order-id="selectingOrderId" :refresh-version="refreshVersion" @loaded="cancelSelection">
          <template #product-prefix="{ order, product }"><ElCheckbox v-if="selectingOrderId === order.id" class="product-checkbox" :model-value="selectedProductIds.includes(product.product_id)" :aria-label="`选择${product.product_name}`" @change="(value: boolean | string | number) => selectProduct(product.product_id, Boolean(value))" @click.stop /></template>
          <template v-if="auth.hasPermission('sales:add')" #order-actions="{ order }">
            <template v-if="selectingOrderId === order.id"><ElButton link type="primary" :disabled="!selectedProductIds.length" @click="confirmSelection(order)">确认</ElButton><ElButton link @click="cancelSelection">取消</ElButton></template>
            <ElButton v-else link type="primary" :disabled="selectingOrderId !== undefined" @click="selectOrder(order)">销售出库</ElButton>
          </template>
        </CustomerOrdersCard>
        <SalesDispatchRecordsCard :refresh-version="refreshVersion" />
      </ElTabPane>
    </ElTabs>
    <SalesDispatchDialog v-if="shipping" :order="shipping.order" :products="shipping.products" @close="shipping = undefined" @saved="saved" />
  </main>
</template>
<style scoped>
.sales-page { padding: 32px; background: var(--erp-bg); min-width: 0; }
.sales-tabs :deep(.el-tabs__header) { margin: 0 0 24px; padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.sales-tabs :deep(.el-tabs__item) { height: 56px; }
.sales-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.product-checkbox { margin-right: 8px; vertical-align: middle; }
@media (max-width: 760px) { .sales-page { padding: 24px 16px; } }
</style>
