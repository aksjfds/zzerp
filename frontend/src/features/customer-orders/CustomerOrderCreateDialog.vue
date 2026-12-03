<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, useId, watch } from 'vue'
import { ElMessage, type FormInstance, type FormItemRule, type FormRules } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryCustomers, type Customer } from '@/features/customers'
import { queryProductVersions, type ProductVersionChoice } from '@/features/process-designer'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { createOrder, queryOrderProducts, type OrderInput, type ProductChoice } from './api'

type OrderLine = {
  product: ProductChoice
  version?: number
  order_quantity: number | undefined
}
type OrderDraft = Omit<OrderInput, 'customer_id' | 'items'> & {
  customer_id?: number
  items: OrderLine[]
}
type VersionOptions = { options: ProductVersionChoice[]; loading: boolean; error: string }

const visible = defineModel<boolean>({ required: true })
const emit = defineEmits<{ saved: [] }>()
const formId = useId()
const formRef = ref<FormInstance>()
const form = reactive<OrderDraft>({ order_no: '', order_date: '', delivery_date: '', note: '', items: [] })
const customers = ref<Customer[]>([])
const products = ref<ProductChoice[]>([])
const versions = reactive(new Map<number, VersionOptions>())
const customerLoading = ref(false)
const productLoading = ref(false)
const saving = ref(false)
const customerError = ref('')
const productError = ref('')
const saveError = ref('')
const keyword = ref('')
let session = 0
let productRequest: AbortController | undefined

const productIds = computed(() => form.items.map(item => item.product.id))
const productOptions = computed(() => new Map(
  [...form.items.map(item => item.product), ...products.value].map(item => [item.id, item]),
))
const versionsLoading = computed(() => productIds.value.some(id => versions.get(id)?.loading))
const maxQuantity = 2147483647
const rules: FormRules<OrderDraft> = {
  customer_id: [{ required: true, message: '请选择客户', trigger: 'change' }],
  order_no: [{ required: true, whitespace: true, message: '请输入订单号', trigger: 'blur' }],
  order_date: [{ required: true, message: '请选择下单日期', trigger: 'change' }],
  delivery_date: [
    { required: true, message: '请选择交货日期', trigger: 'change' },
    { validator: (_rule, value, done) => done(value && form.order_date && value < form.order_date
      ? new Error('交货日期不能早于下单日期') : undefined), trigger: 'change' },
  ],
  items: [{ type: 'array', required: true, min: 1, message: '请至少选择一个产品', trigger: 'change' }],
}
const quantityRule: FormItemRule = {
  type: 'integer', required: true, min: 1, max: maxQuantity, message: '请输入有效的订单数', trigger: 'change',
}
const versionRule: FormItemRule = { required: true, message: '请选择版本', trigger: 'change' }

async function loadCustomers() {
  const current = session
  customerLoading.value = true
  customerError.value = ''
  try {
    const result = await queryCustomers()
    if (current === session) customers.value = result
  } catch (cause) {
    if (current === session) customerError.value = getApiErrorDetail(cause)?.message || '客户加载失败'
  } finally {
    if (current === session) customerLoading.value = false
  }
}

async function searchProducts(term = '') {
  const customerId = form.customer_id
  if (!customerId) return
  const request = new AbortController()
  productRequest?.abort()
  productRequest = request
  keyword.value = term
  productLoading.value = true
  productError.value = ''
  try {
    const result = await queryOrderProducts(customerId, term, request.signal)
    if (!request.signal.aborted) products.value = result
  } catch (cause) {
    if (!request.signal.aborted) productError.value = getApiErrorDetail(cause)?.message || '产品加载失败'
  } finally {
    if (productRequest === request) {
      productRequest = undefined
      productLoading.value = false
    }
  }
}

function resetProducts() {
  productRequest?.abort()
  productRequest = undefined
  productLoading.value = false
  productError.value = ''
  keyword.value = ''
  form.items = []
  products.value = []
  versions.clear()
}

function changeCustomer() {
  resetProducts()
  formRef.value?.clearValidate('items')
  if (form.customer_id) void searchProducts()
}

async function loadVersions(productId: number) {
  const entry = reactive<VersionOptions>({ options: [], loading: true, error: '' })
  versions.set(productId, entry)
  try {
    entry.options = await queryProductVersions(productId)
  } catch (cause) {
    entry.error = getApiErrorDetail(cause)?.message || '版本加载失败'
  } finally {
    entry.loading = false
  }
}

function chooseProducts(ids: number[]) {
  const selected = new Map(form.items.map(item => [item.product.id, item]))
  const options = productOptions.value
  form.items = ids.flatMap(id => {
    const item = selected.get(id)
    if (item) return [item]
    const product = options.get(id)
    return product ? [{ product, order_quantity: 1 }] : []
  })
  formRef.value?.clearValidate('items')
  for (const id of productIds.value) {
    if (!versions.has(id)) void loadVersions(id)
  }
}

function revalidateDeliveryDate() {
  if (form.delivery_date) void formRef.value?.validateField('delivery_date').catch(() => undefined)
}

function disableDeliveryDate(date: Date) {
  return !!form.order_date && date < new Date(`${form.order_date}T00:00:00`)
}

async function save() {
  if (saving.value || versionsLoading.value || !formRef.value) return
  saving.value = true
  saveError.value = ''
  const current = session
  try {
    if (!await formRef.value.validate().catch(() => false) || !form.customer_id) return
    const items: OrderInput['items'] = []
    for (const item of form.items) {
      if (!versions.get(item.product.id)?.options.some(version => version.version === item.version)
        || item.order_quantity === undefined) {
        saveError.value = '请检查产品的版本和订单数'
        return
      }
      items.push({ product_id: item.product.id, version: item.version ?? null, order_quantity: item.order_quantity })
    }
    await createOrder({ customer_id: form.customer_id, order_no: form.order_no.trim(),
      order_date: form.order_date, delivery_date: form.delivery_date, note: form.note, items })
    if (current !== session) return
    ElMessage.success('客户订单已保存')
    visible.value = false
    emit('saved')
  } catch (cause) {
    if (current === session) saveError.value = getApiErrorDetail(cause)?.message || '客户订单保存失败'
  } finally {
    saving.value = false
  }
}

watch(visible, open => {
  session++
  if (!open) {
    productRequest?.abort()
    return
  }
  Object.assign(form, { customer_id: undefined, order_no: '', order_date: '', delivery_date: '', note: '' })
  resetProducts()
  saveError.value = ''
  formRef.value?.clearValidate()
  void loadCustomers()
}, { immediate: true })
onBeforeUnmount(() => {
  session++
  productRequest?.abort()
})
</script>

<template>
  <ElDialog v-model="visible" title="录入客户订单" width="min(760px, calc(100vw - 24px))" align-center destroy-on-close
    :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving">
    <ElForm :id="formId" ref="formRef" :model="form" :rules="rules" class="order-form" label-position="top"
      :disabled="saving" :scroll-to-error="true" @submit.prevent="save">
      <section class="order-section">
        <h3>订单信息</h3>
        <LoadErrorAlert :message="customerError" :loading="customerLoading" @retry="loadCustomers" />
        <div class="order-fields">
          <ElFormItem label="客户" prop="customer_id">
            <ElSelect v-model="form.customer_id" filterable clearable placeholder="选择客户"
              :loading="customerLoading" no-data-text="暂无客户" @change="changeCustomer">
              <ElOption v-for="item in customers" :key="item.id" :value="item.id" :label="item.customer_name" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="订单号" prop="order_no">
            <ElInput v-model="form.order_no" placeholder="输入客户订单号" maxlength="200" clearable />
          </ElFormItem>
          <ElFormItem label="下单日期" prop="order_date">
            <ElDatePicker v-model="form.order_date" type="date" value-format="YYYY-MM-DD" placeholder="选择下单日期"
              :editable="false" :value-on-clear="''" @change="revalidateDeliveryDate" />
          </ElFormItem>
          <ElFormItem label="交货日期" prop="delivery_date">
            <ElDatePicker v-model="form.delivery_date" type="date" value-format="YYYY-MM-DD" placeholder="选择交货日期"
              :editable="false" :value-on-clear="''"
              :disabled-date="disableDeliveryDate" />
          </ElFormItem>
        </div>
      </section>

      <section class="order-section">
        <h3>产品明细</h3>
        <ElFormItem label="产品" prop="items">
          <ElSelect :model-value="productIds" multiple filterable remote collapse-tags collapse-tags-tooltip
            :max-collapse-tags="2" :remote-method="searchProducts" :loading="productLoading" :disabled="!form.customer_id"
            :placeholder="form.customer_id ? '搜索厂编或产品名称' : '请先选择客户'" no-data-text="暂无匹配产品" @change="chooseProducts">
            <ElOption v-for="item in productOptions.values()" :key="item.id" :value="item.id"
              :label="`${item.factory_code} · ${item.product_name}`" />
          </ElSelect>
        </ElFormItem>
        <LoadErrorAlert :message="productError" :loading="productLoading" @retry="searchProducts(keyword)" />

        <ul v-if="form.items.length" class="order-lines">
          <li v-for="(item, index) in form.items" :key="item.product.id" class="order-line">
            <div class="line-identity">
              <strong>{{ item.product.factory_code }}</strong>
              <span>{{ item.product.product_name }}</span>
            </div>
            <ElFormItem label="版本" :prop="`items.${index}.version`" :rules="versionRule">
              <ElSelect v-model="item.version" placeholder="选择版本" no-data-text="暂无可选版本"
                :aria-label="`${item.product.factory_code}版本`" :loading="versions.get(item.product.id)?.loading"
                :disabled="!!versions.get(item.product.id)?.loading || !!versions.get(item.product.id)?.error">
                <ElOption v-for="version in versions.get(item.product.id)?.options" :key="version.version"
                  :value="version.version" :label="version.value" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="订单数" :prop="`items.${index}.order_quantity`" :rules="quantityRule">
              <ElInputNumber v-model="item.order_quantity" :min="1" :max="maxQuantity" :precision="0"
                :aria-label="`${item.product.factory_code}订单数`" />
            </ElFormItem>
            <ElButton class="line-remove" link type="danger" :disabled="saving"
              :aria-label="`移除${item.product.factory_code}`" @click="chooseProducts(productIds.filter(id => id !== item.product.id))">移除</ElButton>
            <div v-if="versions.get(item.product.id)?.error" class="line-status" role="alert">
              {{ versions.get(item.product.id)?.error }}
              <ElButton link type="primary" :disabled="saving" @click="loadVersions(item.product.id)">重新加载</ElButton>
            </div>
            <p v-else-if="versions.get(item.product.id)?.loading === false && !versions.get(item.product.id)?.options.length"
              class="line-status">暂无可选版本，请先在工程资料中发布版本</p>
          </li>
        </ul>
      </section>

      <ElFormItem label="备注" class="order-note">
        <ElInput v-model="form.note" type="textarea" :rows="2" maxlength="1000" show-word-limit placeholder="选填" />
      </ElFormItem>
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" show-icon />
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" native-type="submit" :form="formId" :loading="saving" :disabled="versionsLoading">保存订单</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.order-form { display: grid; gap: 20px; }
.order-section { min-width: 0; }
.order-section + .order-section { border-top: 1px solid var(--erp-border); padding-top: 16px; }
.order-section h3 { margin: 0 0 14px; font-size: 15px; font-weight: 650; color: var(--erp-text); }
.order-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.order-form :deep(.el-form-item) { min-width: 0; margin-bottom: 0; }
.order-form :deep(.el-form-item.is-error) { margin-bottom: 16px; }
.order-form :deep(.el-form-item__label) { margin-bottom: 6px; font-weight: 500; }
.order-form :deep(.el-date-editor),
.order-form :deep(.el-select),
.order-form :deep(.el-input-number) { width: 100%; }
.order-lines { display: grid; gap: 8px; padding: 0; margin: 12px 0 0; list-style: none; }
.order-line { display: grid; grid-template-columns: minmax(130px, 1fr) minmax(110px, 160px) minmax(100px, 132px) auto; gap: 10px 12px; align-items: end; padding: 12px; border: 1px solid var(--erp-border); border-radius: 8px; background: var(--erp-surface-muted); }
.line-identity { display: grid; align-self: center; gap: 3px; min-width: 0; overflow-wrap: anywhere; }
.line-identity strong { color: var(--erp-text); font-size: 14px; }
.line-identity span { color: var(--erp-text-secondary); font-size: 12px; }
.line-remove { min-height: var(--el-component-size); }
.line-status { grid-column: 1 / -1; margin: 0; color: var(--erp-text-secondary); font-size: 12px; }
.line-status :deep(.el-button) { margin-inline-start: 4px; }
@media (max-width: 560px) {
  .order-line { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .line-identity { grid-column: 1; grid-row: 1; }
  .line-remove { grid-column: 2; grid-row: 1; justify-self: end; }
}
@media (max-width: 380px) {
  .order-fields { grid-template-columns: 1fr; }
}
</style>
