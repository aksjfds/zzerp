<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import type { CustomerOrder } from '@/features/customer-orders'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { stockLocationNames } from '../api/warehouse'
import { createSalesDispatch, querySalesStocks, type SalesStock, type SalesDispatchLine } from '../api/salesDispatch'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ order: CustomerOrder }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const stocks = ref<SalesStock[]>([]), remaining = ref<Record<number, number>>({})
const quantities = ref<Record<number, number | undefined>>({})
const loading = ref(false), saving = ref(false), loadError = ref(''), saveError = ref(''), note = ref('')
const requestId = ref(crypto.randomUUID())
let active = true, revision = 0
const stocksByProduct = computed(() => new Map(stocks.value.map(stock => [stock.product_id, stock])))
const lines = computed<SalesDispatchLine[]>(() => stocks.value.flatMap(stock => {
  const quantity = quantities.value[stock.product_id]
  return quantity === undefined || quantity === 0 ? [] : [{ product_id: stock.product_id, quantity }]
}))
function limit(productId: number) {
  return Math.min(Number(stocksByProduct.value.get(productId)?.available_quantity ?? 0), remaining.value[productId] ?? 0)
}
async function load() {
  const current = ++revision; loading.value = true; loadError.value = ''; saveError.value = ''
  try {
    const result = await querySalesStocks(props.order.id, props.order.items.map(product => product.product_id))
    if (!active || current !== revision) return
    stocks.value = result.data; remaining.value = result.remaining
    quantities.value = {}; requestId.value = crypto.randomUUID()
  } catch (cause) { if (active && current === revision) loadError.value = getApiErrorDetail(cause)?.message || '可用库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function save() {
  if (saving.value || loading.value || loadError.value || !lines.value.length) return
  if (lines.value.length > 200) { saveError.value = '一次最多提交 200 条出库明细'; return }
  if (lines.value.some(line => !Number.isSafeInteger(line.quantity) || line.quantity < 1 || line.quantity > limit(line.product_id))) {
    saveError.value = '出库数量须为整数，且不能超过可用库存或订单剩余数'; return
  }
  saving.value = true; saveError.value = ''
  try {
    await createSalesDispatch(props.order.id, { request_id: requestId.value, lines: lines.value.map(line => ({ ...line })), note: note.value.trim() })
    if (active) { ElMessage.success('已生成仓库销售出库交接票'); emit('saved') }
  } catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '销售出库申请失败' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <ElDialog ref="modalDialog" :model-value="true" title="销售出库" width="min(640px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @update:model-value="(value: boolean) => { if (!value && !saving) emit('close') }">
    <div class="sales-order">{{ order.order_no }} · {{ order.customer_name }}</div>
    <LoadErrorAlert :message="loadError" :loading="loading" @retry="load" />
    <ElForm class="sales-form" label-position="top" :disabled="saving || loading || Boolean(loadError)" v-loading="loading" @submit.prevent="save">
      <section v-for="product in order.items" :key="product.product_id" class="sales-product">
        <div class="product-title">{{ product.factory_code }} · {{ product.product_name }} · {{ product.version_value }}</div>
        <div class="product-quantity">订单数 {{ product.order_quantity }} · 剩余可申请 {{ remaining[product.product_id] ?? '—' }}</div>
        <template v-if="(remaining[product.product_id] ?? 0) > 0">
          <div v-if="stocksByProduct.has(product.product_id)" class="stock-row">
            <span>{{ stockLocationNames.finished }} · 可用 {{ stocksByProduct.get(product.product_id)?.available_quantity }}</span>
            <ElInputNumber v-model="quantities[product.product_id]" :aria-label="`${product.factory_code} 出库数量`" placeholder="出库数量"
              :min="0" :max="limit(product.product_id)" :precision="0" />
          </div>
          <span v-else class="empty-stock">暂无可用成品库存</span>
        </template>
      </section>
      <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" /></ElFormItem>
    </ElForm>
    <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" show-icon />
    <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="loading || Boolean(loadError) || !lines.length" @click="save">确认销售出库</ElButton></template>
  </ElDialog>
</template>
<style scoped>
.sales-order { margin-bottom: 20px; color: var(--erp-text); font-weight: 700; overflow-wrap: anywhere; }
.sales-form { max-height: 60vh; overflow: auto; padding: 2px 4px; }
.sales-product { min-width: 0; padding: 12px 0 16px; border-bottom: 1px solid var(--erp-border); margin-bottom: 12px; }
.product-title { color: var(--erp-text); font-size: 15px; font-weight: 600; overflow-wrap: anywhere; }
.product-quantity { margin: 6px 0 10px; color: var(--erp-text-secondary); }
.stock-row { display: flex; flex-wrap: wrap; gap: 6px 12px; align-items: center; justify-content: space-between; padding: 6px 0; }
.stock-row span, .empty-stock { color: var(--erp-text-secondary); overflow-wrap: anywhere; }
</style>
