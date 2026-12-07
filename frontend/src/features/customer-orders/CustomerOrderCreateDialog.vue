<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryCustomers, type Customer } from '@/features/customers'
import { createOrder, queryOrderProducts, type OrderInput, type ProductChoice } from './api'

const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ saved: [] }>()
const customers = ref<Customer[]>([])
const choices = ref<ProductChoice[]>([])
const selected = ref<number>()
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const searchError = ref('')
const form = reactive({ customer_id: undefined as number | undefined, order_no: '', order_date: '', delivery_date: '', note: '' })
const lines = ref<(OrderInput['items'][number] & { key: number })[]>([])
let revision = 0
let key = 0
let productRequest: AbortController | undefined

async function searchProducts(keyword = '') {
  if (!form.customer_id) return
  productRequest?.abort()
  const request = new AbortController()
  productRequest = request
  loading.value = true
  searchError.value = ''
  try {
    const result = await queryOrderProducts(form.customer_id, keyword, request.signal)
    if (!request.signal.aborted) choices.value = result
  } catch (cause) {
    if (!request.signal.aborted) searchError.value = getApiErrorDetail(cause)?.message || '产品加载失败'
  } finally { if (productRequest === request) loading.value = false }
}

function addLine(product?: ProductChoice) {
  lines.value.push({ key: ++key, product_name: product?.product_name || '', factory_code: product?.factory_code || '',
    customer_code: product?.customer_code || '', appearance: '', order_quantity: 1 })
  selected.value = undefined
}

function changeCustomer() {
  productRequest?.abort()
  productRequest = undefined
  choices.value = []
  selected.value = undefined
  searchError.value = ''
  loading.value = false
  if (form.customer_id) void searchProducts()
}

async function loadCustomers() {
  const current = revision
  try {
    const result = await queryCustomers()
    if (current === revision) customers.value = result
  } catch (cause) {
    if (current === revision) error.value = getApiErrorDetail(cause)?.message || '客户加载失败'
  }
}

async function save() {
  if (saving.value) return
  if (!form.customer_id || !form.order_no.trim() || !form.order_date || !form.delivery_date || form.delivery_date < form.order_date) {
    error.value = '请选择客户，填写订单号，并核对下单和交货日期'
    return
  }
  const items = lines.value.map(({ key: _key, ...item }) => ({ ...item, product_name: item.product_name.trim(),
    customer_code: item.customer_code.trim(), factory_code: item.factory_code.trim(), appearance: item.appearance.trim() }))
  if (!items.length || items.some(item => !item.product_name || !Number.isInteger(item.order_quantity) || item.order_quantity < 1)) {
    error.value = '请填写每条明细的品名和有效订单数'
    return
  }
  saving.value = true
  error.value = ''
  try {
    await createOrder({ ...form, customer_id: form.customer_id, items })
    if (visible.value) {
      ElMessage.success('客户订单已保存')
      visible.value = false
      emit('saved')
    }
  } catch (cause) { if (visible.value) error.value = getApiErrorDetail(cause)?.message || '客户订单保存失败' }
  finally { saving.value = false }
}

watch(visible, open => {
  revision++
  productRequest?.abort()
  if (!open) return
  Object.assign(form, { customer_id: undefined, order_no: '', order_date: '', delivery_date: '', note: '' })
  lines.value = []
  error.value = ''
  changeCustomer()
  void loadCustomers()
}, { immediate: true })
onBeforeUnmount(() => { revision++; productRequest?.abort() })
</script>

<template>
  <ElDialog v-model="visible" title="录入客户订单" width="min(800px, 94vw)" align-center destroy-on-close
    :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving">
    <ElForm :disabled="saving" label-position="top" @submit.prevent="save">
      <div class="order-grid">
        <ElFormItem label="客户" required>
          <ElSelect v-model="form.customer_id" filterable placeholder="选择客户" @change="changeCustomer">
            <ElOption v-for="customer in customers" :key="customer.id" :label="customer.customer_name" :value="customer.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="订单号" required><ElInput v-model="form.order_no" maxlength="200" /></ElFormItem>
        <ElFormItem label="下单日期" required><ElDatePicker v-model="form.order_date" type="date" value-format="YYYY-MM-DD" /></ElFormItem>
        <ElFormItem label="交货日期" required><ElDatePicker v-model="form.delivery_date" type="date" value-format="YYYY-MM-DD" /></ElFormItem>
      </div>
      <div class="line-tools">
        <ElSelect v-model="selected" filterable remote :remote-method="searchProducts" :loading="loading"
          :disabled="!form.customer_id" placeholder="查找工程产品并带入订单明细"
          @change="(id: number) => { const product = choices.find(item => item.id === id); if (product) addLine(product) }">
          <ElOption v-for="product in choices" :key="product.id" :value="product.id" :label="`${product.factory_code} · ${product.product_name}`" />
        </ElSelect>
        <ElButton @click="addLine()">自定义明细</ElButton>
      </div>
      <ElAlert v-if="searchError" :title="searchError" type="error" :closable="false" />
      <section v-for="line in lines" :key="line.key" class="order-line">
        <div class="order-grid">
          <ElFormItem label="品名" required><ElInput v-model="line.product_name" maxlength="200" /></ElFormItem>
          <ElFormItem label="外观"><ElInput v-model="line.appearance" maxlength="200" placeholder="填写客户要求" /></ElFormItem>
          <ElFormItem label="客编"><ElInput v-model="line.customer_code" maxlength="200" /></ElFormItem>
          <ElFormItem label="厂编"><ElInput v-model="line.factory_code" maxlength="200" /></ElFormItem>
          <ElFormItem label="订单数" required><ElInputNumber v-model="line.order_quantity" :min="1" :max="2147483647" :precision="0" /></ElFormItem>
        </div>
        <ElButton link type="danger" @click="lines = lines.filter(item => item.key !== line.key)">移除明细</ElButton>
      </section>
      <ElFormItem label="备注"><ElInput v-model="form.note" type="textarea" :rows="2" maxlength="1000" /></ElFormItem>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="visible = false">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">保存订单</ElButton></template>
  </ElDialog>
</template>

<style scoped>
.order-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 0 16px; }
.order-grid :deep(.el-select), .order-grid :deep(.el-date-editor) { width: 100%; }
.line-tools { display: flex; gap: 12px; margin-bottom: 12px; }
.line-tools .el-select { flex: 1; min-width: 0; }
.order-line { padding: 14px; margin-bottom: 12px; border: 1px solid var(--erp-border); border-radius: 8px; }
</style>
