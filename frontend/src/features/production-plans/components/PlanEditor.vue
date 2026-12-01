<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryProductVersions, type ProductVersionChoice } from '@/features/process-designer'
import { queryOrders, getOrder, type CustomerOrder } from '@/features/customer-orders'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import PlanProductDesign from './PlanProductDesign.vue'
import { queryPlanProducts, queryPreparationParts, savePlan, type PlanProduct, type PreparationPartChoice } from '../api/plans'
import type { PreparationPart, ProductionPlan, ProductionPlanInput, ProductionPlanItemInput } from '../domain/types'

const props = defineProps<{ plan?: ProductionPlan; readonly?: boolean; initialKind?: 'order' | 'stock'; fixedKind?: boolean }>()
const emit = defineEmits<{ saved: []; busy: [value: boolean] }>()
const sourceOrders = ref<CustomerOrder[]>([]), sourceOrder = ref<CustomerOrder>()
let orderSequence = 0, sourceSequence = 0
async function loadSourceOrders(keyword = '') {
  const current = ++orderSequence
  try { const result = await queryOrders(1, keyword, undefined, { is_closed: false }); if (active && current === orderSequence) sourceOrders.value = result.data }
  catch (cause) { if (active && current === orderSequence) productError.value = getApiErrorDetail(cause)?.message || '客户订单加载失败' }
}
async function changeSource() {
  sourceSequence++
  changeCustomer()
  sourceOrder.value = undefined
  if (form.kind === 'stock' || !form.customer_order_id) { form.customer_order_id = null; void searchProducts(); return }
  const current = ++sourceSequence
  try { const order = await getOrder(form.customer_order_id); if (!active || current !== sourceSequence) return
    sourceOrder.value = order; void searchProducts()
  } catch (cause) { if (active && current === sourceSequence) productError.value = getApiErrorDetail(cause)?.message || '客户订单加载失败' }
}
const products = ref<PlanProduct[]>([])
const appearanceVersions = ref<Record<number, ProductVersionChoice[]>>({})
const versionLoading = ref(false)
const versionError = ref('')
let versionSequence = 0
const productLoading = ref(false)
const saving = ref(false)
const designProductId = ref<number>()
function closeDesign(visible: boolean) { if (!visible) designProductId.value = undefined }
const productError = ref('')
const partOptions = ref<Record<number, PreparationPartChoice[]>>({})
const partsLoading = ref(false), partsError = ref('')
let partsRevision = 0
let active = true
let searchSequence = 0
type EditablePlanItem = ProductionPlanItemInput & { preparationType: 'finished' | 'parts' }
const initialItems: EditablePlanItem[] = props.plan?.items.map(item => ({
  product_id: item.product_id,
  preparationType: item.preparation_parts.length ? 'parts' : 'finished',
  preparation_parts: item.preparation_parts.map(({ part_node_id, first_department_node_id, plan_quantity }) =>
    ({ part_node_id, first_department_node_id, plan_quantity })),
  plan_quantity: item.preparation_parts.length ? 1 : item.plan_quantity,
  version: item.version,
})) ?? []
const form = reactive({
  kind: props.plan?.kind || props.initialKind || 'order' as 'order' | 'stock',
  customer_order_id: props.plan?.customer_order_id ?? null,
  plan_no: props.plan?.plan_no || '',
  items: initialItems,
})
function isParts(item: EditablePlanItem) {
  return form.kind === 'stock' && item.preparationType === 'parts'
}
const selectedProducts = ref<PlanProduct[]>(props.plan?.items.map(item => ({
  id: item.product_id, customer_id: props.plan!.customer_id ?? 0, version: item.version,
  version_value: item.version_value,
  product_name: item.product_name, factory_code: item.factory_code,
})) ?? [])
const selectedIds = computed(() => form.items.map(item => item.product_id))
const options = computed(() => {
  const byId = new Map([...products.value, ...selectedProducts.value].map(item => [item.id, item]))
  return [...byId.values()]
})
const disabled = computed(() => props.readonly || saving.value)

function changeVersion(item: ProductionPlanItemInput) {
  item.preparation_parts = []
  void loadPartOptions()
}

async function loadPartOptions() {
  const current = ++partsRevision
  partsError.value = ''
  const items = form.items.filter(isParts)
  if (!items.length) { partOptions.value = {}; partsLoading.value = false; return }
  partsLoading.value = true
  try {
    const values = await Promise.all(items.map(async item => [item.product_id,
      item.version ? await queryPreparationParts(item.product_id, item.version) : []] as const))
    if (active && current === partsRevision) partOptions.value = Object.fromEntries(values)
  } catch (cause) {
    if (active && current === partsRevision) partsError.value = getApiErrorDetail(cause)?.message || '配件及首步加载失败'
  } finally { if (active && current === partsRevision) partsLoading.value = false }
}

function changePreparationType(item: EditablePlanItem) {
  item.preparation_parts = []
  void loadPartOptions()
}

function chooseParts(item: ProductionPlanItemInput, ids: string[]) {
  item.preparation_parts = ids.map(id => {
    const previous = item.preparation_parts?.find(part => part.part_node_id === id)
    const choices = partOptions.value[item.product_id]?.find(part => part.part_node_id === id)?.first_departments || []
    return previous || { part_node_id: id, plan_quantity: 1, first_department_node_id: choices.length === 1 ? choices[0]!.id : '' }
  })
}

function partChoice(productId: number, part: PreparationPart) {
  return partOptions.value[productId]?.find(choice => choice.part_node_id === part.part_node_id)
}

async function searchProducts(keyword = '') {
  const sequence = ++searchSequence
  products.value = []
  productError.value = ''
  if (form.kind === 'order' && !sourceOrder.value) {
    productLoading.value = false
    return
  }
  productLoading.value = true
  try {
    const result = form.kind === 'order' && sourceOrder.value
      ? sourceOrder.value.items.filter(item => `${item.factory_code} ${item.product_name}`.includes(keyword)).map(item => ({ ...item, id: item.product_id }))
      : await queryPlanProducts(undefined, keyword)
    if (active && sequence === searchSequence) products.value = result
  } catch (error) {
    if (active && sequence === searchSequence) productError.value = getApiErrorDetail(error)?.message || '产品列表加载失败'
  } finally {
    if (active && sequence === searchSequence) productLoading.value = false
  }
}

async function loadAppearanceVersions() {
  if (form.kind === 'order') return
  const current = ++versionSequence
  versionLoading.value = true
  versionError.value = ''
  try {
    const values = await Promise.all(selectedIds.value.map(async id => [id, await queryProductVersions(id)] as const))
    if (active && current === versionSequence) appearanceVersions.value = Object.fromEntries(values)
  } catch (cause) {
    if (active && current === versionSequence) versionError.value = getApiErrorDetail(cause)?.message || '版本加载失败'
  } finally { if (active && current === versionSequence) versionLoading.value = false }
}

function changeCustomer() {
  form.items = []
  selectedProducts.value = []
  versionSequence += 1
  versionLoading.value = false
  versionError.value = ''
  appearanceVersions.value = {}
  partsRevision++; partOptions.value = {}; partsError.value = ''; partsLoading.value = false
  void searchProducts()
}

function chooseProducts(ids: number[]) {
  const previous = new Map(form.items.map(item => [item.product_id, item]))
  selectedProducts.value = options.value.filter(item => ids.includes(item.id))
  form.items = ids.map(product_id => previous.get(product_id)
    ?? { product_id, preparationType: 'finished', preparation_parts: [], plan_quantity: 1, version: options.value.find(item => item.id === product_id)?.version })
  void loadAppearanceVersions()
  void loadPartOptions()
}
function productLabel(id: number) {
  const item = selectedProducts.value.find(product => product.id === id)
  return item ? `${item.factory_code} · ${item.product_name}` : String(id)
}

function productVersionValue(id: number) {
  return sourceOrder.value?.items.find(item => item.product_id === id)?.version_value || selectedProducts.value.find(item => item.id === id)?.version_value
}

async function save() {
  if (disabled.value || productLoading.value || versionLoading.value || partsLoading.value || productError.value || versionError.value || partsError.value) return
  if (form.items.some(item => isParts(item) && (!item.preparation_parts?.length || item.preparation_parts.some(part =>
    !Number.isInteger(part.plan_quantity) || part.plan_quantity < 1 || part.plan_quantity > 2147483647
    || !partChoice(item.product_id, part)?.first_departments.some(first => first.id === part.first_department_node_id))))) {
    ElMessage.warning('请选择配件、填写实际件数，并为每个配件选择一个首步')
    return
  }
  if (form.kind === 'order' && !sourceOrder.value) { ElMessage.warning('请等待关联订单加载完成'); return }
  const items = form.items.map((item): ProductionPlanItemInput => {
    const parts = isParts(item) ? item.preparation_parts || [] : []
    return {
      product_id: item.product_id,
      version: form.kind === 'order' ? undefined : item.version,
      plan_quantity: parts.length ? parts.reduce((sum, part) => sum + part.plan_quantity, 0) : item.plan_quantity,
      preparation_parts: parts,
    }
  })
  if ((form.kind === 'order' && !form.customer_order_id) || (props.plan && !form.plan_no.trim()) || !items.length
    || items.some(item => !Number.isInteger(item.plan_quantity)
      || item.plan_quantity < 1 || item.plan_quantity > 2147483647
      )) {
    ElMessage.warning(form.kind === 'stock' ? '请选择产品并填写有效的正整数计划数' : '请选择订单产品并填写有效的正整数计划数')
    return
  }
  if (form.kind === 'stock' && items.some(item => !appearanceVersions.value[item.product_id]?.some(version => version.version === item.version))) {
    ElMessage.warning('请为每个产品选择版本')
    return
  }
  saving.value = true
  emit('busy', true)
  const input: ProductionPlanInput = {
    kind: form.kind, customer_order_id: form.kind === 'order' ? form.customer_order_id : null,
    plan_no: form.plan_no.trim(),
    items,
  }
  try {
    await savePlan(input, props.plan)
    if (!active) return
    ElMessage.success(`${form.kind === 'stock' ? '备料计划' : '生产计划'}已${props.plan ? '保存' : '创建'}`)
    emit('saved')
  } catch (error) {
    if (active) ElMessage.error(getApiErrorDetail(error)?.message || '计划保存失败')
  } finally {
    saving.value = false
    emit('busy', false)
  }
}

onMounted(() => {
  if (form.kind === 'order') void loadSourceOrders()
  if (form.customer_order_id) {
    void getOrder(form.customer_order_id).then(order => { if (active && form.kind === 'order' && form.customer_order_id === order.id) { sourceOrder.value = order; void searchProducts() } }).catch(cause => { if (active) productError.value = getApiErrorDetail(cause)?.message || '客户订单加载失败' })
  }
  if (!props.readonly) {
    void searchProducts()
    void loadAppearanceVersions()
  }
  void loadPartOptions()
})
onBeforeUnmount(() => { active = false; searchSequence += 1; versionSequence += 1; partsRevision++ })
</script>

<template>
  <ElForm label-position="top" :disabled="disabled" @submit.prevent="save">
    <LoadErrorAlert :message="productError" :loading="productLoading" @retry="form.kind === 'order' && !sourceOrder ? changeSource() : searchProducts()" />
    <LoadErrorAlert :message="versionError" :loading="versionLoading" @retry="loadAppearanceVersions" />
    <LoadErrorAlert :message="partsError" :loading="partsLoading" @retry="loadPartOptions" />
    <section class="form-section">
      <header class="form-section-heading"><span>01</span><div><h3>计划资料</h3></div></header>
    <div class="plan-form">
      <ElFormItem v-if="!fixedKind && !plan" label="计划类型" required><ElSelect v-model="form.kind" @change="changeSource"><ElOption label="客户订单生产计划" value="order" /><ElOption label="备料计划" value="stock" /></ElSelect></ElFormItem>
      <ElFormItem v-if="form.kind === 'order'" label="客户订单" required>
        <span v-if="plan">{{ plan.order_no }}</span>
        <ElSelect v-else v-model="form.customer_order_id" filterable remote :remote-method="loadSourceOrders" @change="changeSource"><ElOption v-for="item in sourceOrders" :key="item.id" :value="item.id" :label="`${item.order_no} · ${item.customer_name}`" /></ElSelect>
      </ElFormItem>
      <ElFormItem label="计划号" :required="!!plan">
        <span v-if="readonly">{{ form.plan_no }}</span>
        <ElInput v-else v-model="form.plan_no" maxlength="200" :placeholder="plan ? '填写计划号' : '留空则自动生成'" />
      </ElFormItem>
    </div>
    </section>
    <section class="form-section">
      <header class="form-section-heading"><span>02</span><div><h3>产品与数量</h3></div></header>
    <ElFormItem v-if="!readonly" label="产品（可多选）" required>
      <ElSelect :model-value="selectedIds" multiple filterable remote :remote-method="searchProducts" :loading="productLoading" :disabled="(form.kind === 'order' && !sourceOrder)" placeholder="选择一个或多个产品" @change="chooseProducts">
        <ElOption v-for="item in options" :key="item.id" :label="`${item.factory_code} · ${item.product_name}`" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <section v-for="(item, index) in form.items" :key="item.product_id" class="product-item card-motion">
      <span class="line-number">明细 {{ String(index + 1).padStart(2, '0') }}</span>
      <div v-if="readonly"><h3>{{ productLabel(item.product_id) }}</h3><button type="button" class="design-link" @click="designProductId = item.product_id">查看计划产品设计</button></div>
      <h3 v-else>{{ productLabel(item.product_id) }}</h3>
      <ElFormItem v-if="!readonly && form.kind === 'stock'" label="版本" required>
        <ElSelect v-model="item.version" :loading="versionLoading" :disabled="versionLoading || !!versionError" placeholder="选择工程版本" @change="changeVersion(item)">
          <ElOption v-for="version in appearanceVersions[item.product_id] || []" :key="version.version" :value="version.version" :label="version.value" />
        </ElSelect>
      </ElFormItem>
      <p v-else class="design-version">{{ productVersionValue(item.product_id) }}</p>
      <ElFormItem v-if="form.kind === 'stock'" label="备料类型" required>
        <span v-if="readonly">{{ isParts(item) ? '生产配件' : '生产成品' }}</span>
        <ElRadioGroup v-else v-model="item.preparationType" @change="changePreparationType(item)">
          <ElRadioButton value="finished">生产成品</ElRadioButton>
          <ElRadioButton value="parts">生产配件</ElRadioButton>
        </ElRadioGroup>
      </ElFormItem>
      <template v-if="isParts(item)">
        <ElFormItem label="配件（可多选）" required>
          <ElSelect :model-value="(item.preparation_parts || []).map(part => part.part_node_id)" multiple filterable :loading="partsLoading" :disabled="partsLoading"
            placeholder="选择需要生产的配件" @change="(ids: string[]) => chooseParts(item, ids)">
            <ElOption v-for="part in partOptions[item.product_id] || []" :key="part.part_node_id" :value="part.part_node_id" :label="`${part.part_no} · ${part.part_name}`" :disabled="!part.first_departments.length" />
          </ElSelect>
        </ElFormItem>
        <section v-for="part in item.preparation_parts || []" :key="part.part_node_id" class="preparation-part card-motion">
          <h4 v-if="partChoice(item.product_id, part)">{{ partChoice(item.product_id, part)?.part_no }} · {{ partChoice(item.product_id, part)?.part_name }}</h4>
          <h4 v-else>配件已移除，请重新选择</h4>
          <ElFormItem label="第一步" required><ElSelect v-model="part.first_department_node_id" placeholder="选择一个首步">
            <ElOption v-for="first in partChoice(item.product_id, part)?.first_departments || []" :key="first.id" :value="first.id" :label="first.name" />
          </ElSelect></ElFormItem>
          <ElFormItem label="计划数（配件实际件数）" required><ElInputNumber v-model="part.plan_quantity" :min="1" :max="2147483647" :precision="0" /></ElFormItem>
        </section>
      </template>
      <div v-else class="plan-form">
        <ElFormItem label="计划数" required>
          <span v-if="readonly">{{ item.plan_quantity }}</span>
          <ElInputNumber v-else v-model="item.plan_quantity" :min="1" :max="2147483647" :precision="0" />
        </ElFormItem>
      </div>
    </section>
    <ElEmpty v-if="!form.items.length" :image-size="64" />
    </section>
    <footer v-if="!readonly" class="form-submit">
    <ElButton v-if="!readonly" type="primary" native-type="submit" :loading="saving" :disabled="productLoading || versionLoading || partsLoading || !!productError || !!versionError || !!partsError">{{ plan ? '保存计划' : '创建计划' }}</ElButton></footer>
  </ElForm>
  <ElDialog :model-value="designProductId !== undefined" @update:model-value="closeDesign" title="计划产品设计" width="min(1120px, 96vw)" destroy-on-close>
    <PlanProductDesign v-if="designProductId && plan" :key="`${plan.id}:${designProductId}`" :plan-id="plan.id" :product-id="designProductId" />
  </ElDialog>
</template>

<style scoped>
.plan-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 24px; }
.preparation-part { margin-top: 12px; padding: 16px; border: 1px solid var(--erp-border); border-radius: 8px; background: var(--erp-surface); }
.preparation-part h4 { margin: 0 0 12px; }
.el-select { width: 100%; }
.product-item { margin-bottom: 16px; padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface-muted); }
.product-item h3 { margin: 0 0 12px; font-size: 16px; overflow-wrap: anywhere; }

@media (max-width: 640px) { .plan-form { grid-template-columns: 1fr; } }
@media (max-width: 640px) { .product-item { padding: 16px; } }
.form-section + .form-section { margin-top: 24px; padding-top: 24px; border-top: 1px solid var(--erp-border); }
.form-section-heading { display: flex; gap: 12px; margin-bottom: 24px; align-items: flex-start; }
.form-section-heading > span { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 8px; background: var(--erp-primary-soft); color: var(--erp-primary); font-size: 12px; font-weight: 600; }
.form-section-heading h3 { margin: 0; font-size: 16px; font-weight: 600; }
.line-number { display: block; margin-bottom: 8px; font-size: 11px; color: var(--erp-text-muted); }.product-item :deep(.el-input-number) { width: 100%; }.product-item .plan-form { margin-top: 16px; }

.form-submit { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 16px; padding-top: 24px; border-top: 1px solid var(--erp-border); }
.design-version { font-size: 12px; color: var(--erp-text-muted); }
.design-link { min-height: 44px; padding: 8px 0; border: 0; background: transparent; color: var(--erp-primary); font: inherit; font-size: 14px; cursor: pointer; }
</style>
