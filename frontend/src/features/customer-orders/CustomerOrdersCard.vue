<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { closeOrder } from './api'
import { getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import CustomerOrderCreateDialog from './CustomerOrderCreateDialog.vue'
import { queryOrders, type CustomerOrder, type OrderFilters, type OrderProduct } from './api'
const props = defineProps<{ refreshVersion?: number; focusOrder?: { orderId: number } }>()
const closedFilter = ref<boolean>()
const closing = ref(false)
async function close(order: CustomerOrder) {
  if (closing.value || order.is_closed) return
  try { await ElMessageBox.confirm('结单后不能再创建此订单的生产计划，是否结单？', '客户订单结单', { type: 'warning', confirmButtonText: '结单', cancelButtonText: '取消' }) } catch { return }
  closing.value = true
  try { await closeOrder(order); if (active) await load() }
  catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '结单失败' }
  finally { closing.value = false }
}
const focusedOrderId = ref<number>()
const card = ref<{ $el: HTMLElement }>()
const emit = defineEmits<{ loaded: [orders: CustomerOrder[]] }>()
const auth = useAuthStore()
const rows = ref<CustomerOrder[]>([]), page = ref(1), total = ref(0), keyword = ref(''), applied = ref('')
const appliedFilters = ref<OrderFilters>({})
type OrderRow = { key: string; order: CustomerOrder; product?: OrderProduct; children?: OrderRow[] }
const tableRows = computed<OrderRow[]>(() => rows.value.map(order => ({
  key: `order:${order.id}`, order,
  children: order.items.map(product => ({ key: `item:${product.id}`, order, product })),
})))
const loading = ref(false), error = ref(''), editing = ref(false)
let active = true, revision = 0

async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try { const result = await queryOrders(page.value, '', undefined, { ...appliedFilters.value, search: applied.value, ...timeQuery.value }); if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
    emit('loaded', result.data)
    if (focusedOrderId.value) {
      await nextTick()
      if (active && current === revision) card.value?.$el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '客户订单加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function search() {
  focusedOrderId.value = undefined
  applied.value = keyword.value.trim()
  appliedFilters.value = {
    is_closed: closedFilter.value,
  }
  page.value = 1; void load()
}
function reset() { closedFilter.value = undefined; keyword.value = ''; search() }
function locateOrder() {
  if (!props.focusOrder) return
  focusedOrderId.value = props.focusOrder.orderId
  closedFilter.value = undefined; keyword.value = ''; applied.value = ''
  appliedFilters.value = { order_id: props.focusOrder.orderId }
  page.value = 1
  void load()
}
watch(() => props.focusOrder, locateOrder)
onMounted(() => { if (props.focusOrder) locateOrder(); else void load() })
watch(() => props.refreshVersion, load)
onBeforeUnmount(() => { active = false; revision++ })

const localRows = localComputed(() => localFilter(tableRows.value, keyword.value, ['order_no', 'product_name', 'factory_code', 'customer_code', 'appearance'], row => closedFilter.value === undefined || row.order.is_closed === closedFilter.value))
</script>
<template>
    <DataTableCard ref="card" v-model:search="keyword" search-placeholder="订单号 / 品名 / 厂编 / 客编 / 外观" @search="search" @reset-search="reset" :search-loading="loading">
      <template #title>客户订单</template>
      <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton><ElButton v-if="auth.hasPermission('order:add')" type="primary" @click="editing = true">录入订单</ElButton></template>
      <template #before-filters><LoadErrorAlert :message="error" :loading="loading" @retry="load" /><slot name="feedback" /></template>
      <template #filters><ElFormItem><ElSelect v-model="closedFilter" placeholder="结单状态" clearable><ElOption label="未结单" :value="false" /><ElOption label="已结单" :value="true" /></ElSelect></ElFormItem></template>
      <ResizableTable width-key="sales.customer-orders" @sort-change="onTimeSort" :data="localRows" row-key="key" :expand-row-keys="focusedOrderId ? [`order:${focusedOrderId}`] : undefined"
        highlight-current-row :current-row-key="focusedOrderId ? `order:${focusedOrderId}` : undefined" v-loading="loading">
        <ElTableColumn label="订单号" width="180">
          <template #default="{ row }">
            <slot v-if="row.product" name="product-plans" :order="row.order" :product="row.product" />
            <template v-else-if="!row.product">
              {{ row.order.order_no }}
              <ElTag v-if="row.order.is_closed" type="info" size="small">已结单</ElTag>
            </template>
          </template>
        </ElTableColumn>
        <ElTableColumn label="客户/客编" min-width="190">
          <template #default="{ row }">{{ row.product ? row.product.customer_code : row.order.customer_name }}</template>
        </ElTableColumn>
        <ElTableColumn label="厂编/品名" min-width="250" class-name="data-primary">
          <template #default="{ row }">{{ row.product ? [row.product.factory_code, row.product.product_name].filter(Boolean).join(' · ') : '' }}</template>
        </ElTableColumn>
        <ElTableColumn label="外观" min-width="130"><template #default="{ row }">{{ row.product?.appearance }}</template></ElTableColumn>
        <ElTableColumn label="订单数" width="100"><template #default="{ row }">{{ row.product?.order_quantity }}</template></ElTableColumn>
        <ElTableColumn sortable prop="order.order_date" label="下单日期" width="120"><template #default="{ row }">{{ row.product ? '' : row.order.order_date }}</template></ElTableColumn>
        <ElTableColumn sortable prop="order.delivery_date" label="交货日期" width="120"><template #default="{ row }">{{ row.product ? '' : row.order.delivery_date }}</template></ElTableColumn>
        <ElTableColumn label="备注" min-width="160"><template #default="{ row }">{{ row.product ? '' : row.order.note }}</template></ElTableColumn>
        <ElTableColumn v-if="$slots['order-actions'] || auth.hasPermission('order:close')" label="操作" width="160">
          <template #default="{ row }">
            <template v-if="!row.product">
              <slot name="order-actions" :order="row.order" />
              <ElButton v-if="auth.hasPermission('order:close') && !row.order.is_closed" link type="warning"
                :disabled="closing || loading" @click="close(row.order)">结单</ElButton>
            </template>
          </template>
        </ElTableColumn>
      </ResizableTable>
      <ElPagination v-model:current-page="page" :total="total" @current-change="load" :page-size="50" layout="prev, pager, next, total" />
    </DataTableCard>
    <CustomerOrderCreateDialog v-model="editing" @saved="load" />
</template>
