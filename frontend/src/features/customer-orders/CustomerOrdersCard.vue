<script setup lang="ts">
import { HandoffTraceDialog, queryShippedQuantities } from '@/features/handoff-documents'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { closeOrder } from './api'
import { getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { queryCustomers, type Customer } from '@/features/customers'
import { queryProductVersions, type ProductVersionChoice } from '@/features/process-designer'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryOrders, createOrder, queryOrderProducts, type CustomerOrder, type OrderInput, type OrderFilters, type OrderProduct, type ProductChoice } from './api'
const props = defineProps<{ expandedOrderId?: number; refreshVersion?: number; focusOrder?: { orderId: number } }>()
const shippingProduct = ref<{ orderId: number; productId: number }>()
const shipped = ref<Record<string, number>>({})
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
const productKeyword = ref('')
const orderDates = ref<[string, string] | null>(null), deliveryDates = ref<[string, string] | null>(null)
const appliedFilters = ref<OrderFilters>({})
type OrderRow = { key: string; order: CustomerOrder; product?: OrderProduct; children?: OrderRow[] }
const tableRows = computed<OrderRow[]>(() => rows.value.map(order => ({
  key: `order:${order.id}`, order,
  children: order.items.map(product => ({ key: `product:${order.id}:${product.product_id}`, order, product })),
})))
const loading = ref(false), error = ref(''), editing = ref(false), saving = ref(false), saveError = ref('')
const customers = ref<Customer[]>([]), products = ref<ProductChoice[]>([])
const versionOptions = ref<Record<number, ProductVersionChoice[]>>({})
const versionLoading = ref(false), versionError = ref('')
let versionRevision = 0
const form = reactive<OrderInput>({ customer_id: 0, order_no: '', order_date: '', delivery_date: '', note: '', items: [] })
let active = true, revision = 0, productRevision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try { const result = await queryOrders(page.value, applied.value, undefined, appliedFilters.value); if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    const quantities = await queryShippedQuantities(result.data.map(order => order.id))
    if (!active || current !== revision) return
    shipped.value = Object.fromEntries(quantities.map(row => [`${row.order_id}:${row.product_id}`, row.quantity]))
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
    is_closed: closedFilter.value, product_keyword: productKeyword.value.trim(),
    order_date_from: orderDates.value?.[0], order_date_to: orderDates.value?.[1],
    delivery_date_from: deliveryDates.value?.[0], delivery_date_to: deliveryDates.value?.[1],
  }
  page.value = 1; void load()
}
function reset() { closedFilter.value = undefined; keyword.value = ''; productKeyword.value = ''; orderDates.value = null; deliveryDates.value = null; search() }
async function open() {
  productRevision++
  versionRevision++; versionOptions.value = {}; versionLoading.value = false; versionError.value = ''
  Object.assign(form, { customer_id: 0, order_no: '', order_date: '', delivery_date: '', note: '', items: [] })
  products.value = []; saveError.value = ''; editing.value = true
  try { const result = await queryCustomers(); if (active) customers.value = result }
  catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '客户加载失败' }
}
async function searchProducts(keyword = '') {
  if (!form.customer_id) return
  const current = ++productRevision
  try { const result = await queryOrderProducts(form.customer_id, keyword)
    if (active && current === productRevision) products.value = result
  } catch (cause) { if (active && current === productRevision) saveError.value = getApiErrorDetail(cause)?.message || '产品加载失败' }
}
async function loadVersions() {
  const current = ++versionRevision
  versionLoading.value = true; versionError.value = ''
  try {
    const values = await Promise.all(form.items.map(async item => [item.product_id, await queryProductVersions(item.product_id)] as const))
    if (active && current === versionRevision) versionOptions.value = Object.fromEntries(values)
  } catch (cause) {
    if (active && current === versionRevision) versionError.value = getApiErrorDetail(cause)?.message || '版本加载失败'
  } finally { if (active && current === versionRevision) versionLoading.value = false }
}
function chooseProducts(ids: number[]) {
  form.items = ids.map(product_id => form.items.find(item => item.product_id === product_id) || { product_id, order_quantity: 1, version: null })
  void loadVersions()
}
function changeCustomer() {
  productRevision++; versionRevision++; versionOptions.value = {}; versionLoading.value = false; versionError.value = ''
  form.items = []; products.value = []; void searchProducts()
}
async function save() {
  if (saving.value || versionLoading.value || versionError.value) return
  if (!form.customer_id || !form.order_no.trim() || !form.order_date || !form.delivery_date || form.delivery_date < form.order_date || !form.items.length) {
    saveError.value = '请填写客户、订单号、有效日期和产品'; return
  }
  if (form.items.some(item => !versionOptions.value[item.product_id]?.some(version => version.version === item.version))) {
    saveError.value = '请为每个产品选择版本'; return
  }
  saving.value = true; saveError.value = ''
  try { await createOrder({ ...form, items: form.items.map(item => ({ ...item })) }); if (active) { editing.value = false; await load() } }
  catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '客户订单保存失败' }
  finally { if (active) saving.value = false }
}
function locateOrder() {
  if (!props.focusOrder) return
  focusedOrderId.value = props.focusOrder.orderId
  closedFilter.value = undefined; keyword.value = ''; applied.value = ''; productKeyword.value = ''; orderDates.value = null; deliveryDates.value = null
  appliedFilters.value = { order_id: props.focusOrder.orderId }
  page.value = 1
  void load()
}
watch(() => props.focusOrder, locateOrder)
onMounted(() => { if (props.focusOrder) locateOrder(); else void load() })
watch(() => props.refreshVersion, load)
onBeforeUnmount(() => { active = false; revision++; productRevision++; versionRevision++ })
</script>
<template>
    <DataTableCard ref="card">
      <template #title>客户订单</template>
      <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton><ElButton v-if="auth.hasPermission('order:add')" type="primary" @click="open">录入订单</ElButton></template>
      <template #before-filters><LoadErrorAlert :message="error" :loading="loading" @retry="load" /><slot name="feedback" /></template>
      <template #filters>
        <SearchFilters @submit.prevent="search">
          <ElFormItem><ElInput v-model="keyword" placeholder="订单号" clearable maxlength="200" /></ElFormItem>
          <ElFormItem><ElInput v-model="productKeyword" placeholder="产品名称 / 厂编" clearable maxlength="200" /></ElFormItem>
          <ElFormItem class="date-range-filter"><span class="date-range-label">下单</span><ElDatePicker v-model="orderDates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" aria-label="下单日期范围" /></ElFormItem>
          <ElFormItem class="date-range-filter"><span class="date-range-label">交货</span><ElDatePicker v-model="deliveryDates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" aria-label="交货日期范围" /></ElFormItem>
          <ElFormItem><ElSelect v-model="closedFilter" placeholder="结单状态" clearable><ElOption label="未结单" :value="false" /><ElOption label="已结单" :value="true" /></ElSelect></ElFormItem>
          <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="reset">重置</ElButton></ElFormItem>
        </SearchFilters>
      </template>
      <ElTable :data="tableRows" row-key="key" :expand-row-keys="expandedOrderId || focusedOrderId ? [`order:${expandedOrderId || focusedOrderId}`] : undefined"
        highlight-current-row :current-row-key="focusedOrderId ? `order:${focusedOrderId}` : undefined" v-loading="loading">
        <ElTableColumn label="订单号 / 产品" min-width="420"><template #default="{ row }"><template v-if="row.product"><slot name="product-prefix" :order="row.order" :product="row.product" />{{ row.order.customer_name }} · {{ row.product.customer_code }} · {{ row.product.factory_code }} · {{ row.product.product_name }} · {{ row.product.version_value }}</template><template v-else>{{ row.order.order_no }}<ElTag v-if="row.order.is_closed" type="info" size="small">已结单</ElTag></template></template></ElTableColumn>
        <ElTableColumn label="已交货/订单数" min-width="150" align="right"><template #default="{ row }"><span v-if="row.product" class="delivery-quantity"><ElButton link type="primary" :aria-label="`查看${row.product.product_name}已交货销售票`" @click="shippingProduct = { orderId: row.order.id, productId: row.product.product_id }">{{ shipped[`${row.order.id}:${row.product.product_id}`] || 0 }}</ElButton><span>/ {{ row.product.order_quantity }}</span></span></template></ElTableColumn>
        <ElTableColumn label="下单日期" width="120"><template #default="{ row }">{{ row.product ? '' : row.order.order_date }}</template></ElTableColumn>
        <ElTableColumn label="交货日期" width="120"><template #default="{ row }">{{ row.product ? '' : row.order.delivery_date }}</template></ElTableColumn>
        <ElTableColumn label="备注" min-width="160"><template #default="{ row }">{{ row.product ? '' : row.order.note }}</template></ElTableColumn>
        <ElTableColumn v-if="$slots['product-plans']" label="生产计划" min-width="200"><template #default="{ row }"><slot v-if="row.product" name="product-plans" :order="row.order" :product="row.product" /></template></ElTableColumn>
        <ElTableColumn v-if="$slots['order-actions'] || auth.hasPermission('order:add')" label="操作" min-width="160"><template #default="{ row }"><template v-if="!row.product"><slot name="order-actions" :order="row.order" /><ElButton v-if="auth.hasPermission('order:add') && !row.order.is_closed" link type="warning" :disabled="closing || loading" @click="close(row.order)">结单</ElButton></template></template></ElTableColumn>
      </ElTable>
      <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
    </DataTableCard>
    <HandoffTraceDialog v-if="shippingProduct" :key="`${shippingProduct.orderId}:${shippingProduct.productId}`" v-bind="shippingProduct" @close="shippingProduct = undefined" />
    <ElDialog v-model="editing" title="录入客户订单" width="min(760px, 96vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving">
      <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
        <ElFormItem label="客户" required><ElSelect v-model="form.customer_id" filterable @change="changeCustomer"><ElOption v-for="item in customers" :key="item.id" :value="item.id" :label="item.customer_name" /></ElSelect></ElFormItem>
        <ElFormItem label="订单号" required><ElInput v-model="form.order_no" maxlength="200" /></ElFormItem>
        <ElFormItem label="下单日期" required><ElDatePicker v-model="form.order_date" type="date" value-format="YYYY-MM-DD" /></ElFormItem><ElFormItem label="交货日期" required><ElDatePicker v-model="form.delivery_date" type="date" value-format="YYYY-MM-DD" /></ElFormItem>
        <ElFormItem label="产品" required><ElSelect :model-value="form.items.map(item => item.product_id)" multiple filterable remote :remote-method="searchProducts" :disabled="!form.customer_id" @change="chooseProducts"><ElOption v-for="item in products" :key="item.id" :value="item.id" :label="`${item.factory_code} · ${item.product_name}`" /></ElSelect></ElFormItem>
        <LoadErrorAlert :message="versionError" :loading="versionLoading" @retry="loadVersions" />
        <ElFormItem v-for="item in form.items" :key="item.product_id" :label="products.find(product => product.id === item.product_id)?.product_name || String(item.product_id)" required>
          <ElSelect v-model="item.version" class="product-version" placeholder="版本" :aria-label="`产品${item.product_id}版本`" :loading="versionLoading" :disabled="versionLoading">
            <ElOption v-for="version in versionOptions[item.product_id] || []" :key="version.version" :value="version.version" :label="version.value" />
          </ElSelect>
          <ElInputNumber v-model="item.order_quantity" :min="1" :max="2147483647" :precision="0" aria-label="订单数" />
        </ElFormItem>
        <ElFormItem label="备注"><ElInput v-model="form.note" type="textarea" maxlength="1000" /></ElFormItem><ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" />
      </ElForm>
      <template #footer><ElButton :disabled="saving" @click="editing = false">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="versionLoading || !!versionError" @click="save">保存订单</ElButton></template>
    </ElDialog>
</template>
<style scoped>
.date-range-filter :deep(.el-form-item__content) { flex-wrap: nowrap; }
.date-range-filter :deep(.el-date-editor) { flex: 1; width: 0; }
.date-range-label { flex-shrink: 0; color: var(--el-text-color-regular); }
.delivery-quantity { display: inline-flex; align-items: baseline; gap: 4px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.product-version { width: 180px; margin-right: 12px; }
</style>
