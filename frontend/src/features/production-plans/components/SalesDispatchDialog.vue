<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import type { CustomerOrder, OrderProduct } from '@/features/customer-orders'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { createSalesDispatch, querySalesStocks, type SalesStock, type SalesDispatchLine } from '../api/salesDispatch'

const props = defineProps<{ order: CustomerOrder; products: OrderProduct[] }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const stocks = ref<SalesStock[]>([]), remaining = ref<Record<number, number>>({}), lines = ref<SalesDispatchLine[]>([])
const loading = ref(false), saving = ref(false), error = ref(''), note = ref('')
const requestId = ref(crypto.randomUUID())
let active = true, revision = 0
const totals = computed(() => Object.fromEntries(props.products.map(product => [product.product_id,
  lines.value.filter(line => line.product_id === product.product_id).reduce((sum, line) => sum + (line.quantity || 0), 0)])))
async function load() {
  const current = ++revision; loading.value = true; error.value = ''; stocks.value = []; remaining.value = {}; lines.value = []
  try {
    const result = await querySalesStocks(props.order.id, props.products.map(product => product.product_id))
    if (!active || current !== revision) return
    stocks.value = result.data; remaining.value = result.remaining
    lines.value = []; requestId.value = crypto.randomUUID()
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '可用库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function selectStocks(productId: number, ids: number[]) {
  const previous = lines.value
  lines.value = [...previous.filter(line => line.product_id !== productId), ...ids.map(lot_id => previous.find(line => line.lot_id === lot_id)
    || { product_id: productId, lot_id, quantity: 1 })]
}
async function save() {
  if (saving.value || loading.value) return
  if (props.products.some(product => !(totals.value[product.product_id]! > 0) || totals.value[product.product_id]! > (remaining.value[product.product_id] ?? 0))
    || lines.value.some(line => !Number.isInteger(line.quantity) || line.quantity < 1 || line.quantity > (stocks.value.find(stock => stock.id === line.lot_id)?.available_quantity ?? 0))) {
    error.value = '请为每个产品选择库存并填写有效数量，不能超过可用库存或订单剩余数'; return
  }
  saving.value = true; error.value = ''
  try {
    await createSalesDispatch(props.order.id, { request_id: requestId.value, lines: lines.value.map(line => ({ ...line })), note: note.value.trim() })
    if (active) { ElMessage.success('已生成仓库销售出库交接票'); emit('saved') }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '销售出库申请失败' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <ElDialog :model-value="true" title="销售出库" width="min(640px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @update:model-value="(value: boolean) => { if (!value && !saving) emit('close') }">
    <div class="sales-order">{{ order.order_no }} · {{ order.customer_name }}</div>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElForm label-position="top" :disabled="saving || loading" v-loading="loading">
      <section v-for="product in products" :key="product.product_id" class="sales-product">
        <div class="product-title">{{ product.factory_code }} · {{ product.product_name }} · {{ product.version_value }}</div>
        <div class="product-quantity">订单数 {{ product.order_quantity }} · 剩余可申请 {{ remaining[product.product_id] ?? '—' }} · 本次 {{ totals[product.product_id] || 0 }}</div>
        <ElFormItem label="成品库存" required><ElSelect class="stock-select" multiple :model-value="lines.filter(line => line.product_id === product.product_id).map(line => line.lot_id)" placeholder="选择成品库存" @change="(ids: number[]) => selectStocks(product.product_id, ids)">
          <ElOption v-for="stock in stocks.filter(row => row.product_id === product.product_id)" :key="stock.id" :value="stock.id" :label="`库存 ${stock.available_quantity} · ${formatBusinessDateTime(stock.arrival_date)} · #${stock.id}`" />
        </ElSelect></ElFormItem>
        <ElFormItem v-for="line in lines.filter(row => row.product_id === product.product_id)" :key="line.lot_id" :label="`库存 #${line.lot_id} · 出库数量`" required>
          <ElInputNumber v-model="line.quantity" :min="1" :max="Math.min(stocks.find(stock => stock.id === line.lot_id)?.available_quantity ?? 0, remaining[product.product_id] ?? 0)" :precision="0" />
        </ElFormItem>
      </section>
      <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" /></ElFormItem>
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="emit('close')">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="loading || !stocks.length" @click="save">确认销售出库</ElButton></template>
  </ElDialog>
</template>
<style scoped>
.sales-order { margin-bottom: 20px; color: var(--erp-text); font-weight: 700; overflow-wrap: anywhere; }
.sales-product { min-width: 0; padding: 16px 0; border-bottom: 1px solid var(--erp-border); margin-bottom: 16px; }
.product-title { color: var(--erp-text); font-size: 15px; font-weight: 600; overflow-wrap: anywhere; }
.product-quantity { margin: 8px 0 16px; color: var(--erp-text-secondary); line-height: 1.6; }
.stock-select { width: 100%; min-width: 0; }
</style>
