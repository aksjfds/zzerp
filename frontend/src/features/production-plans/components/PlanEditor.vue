<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryProductVersions } from '@/features/process-designer'
import { getOrder, queryOrders, type CustomerOrder } from '@/features/customer-orders'
import PlanProductDesign from './PlanProductDesign.vue'
import { queryPlanProducts, queryPreparationParts, savePlan, type PlanProduct, type PreparationPartChoice } from '../api/plans'
import type { PreparationPart, ProductionPlan, ProductionPlanInput } from '../domain/types'

const props = defineProps<{ plan?: ProductionPlan; order?: CustomerOrder; readonly?: boolean; initialKind?: 'order' | 'stock'; fixedKind?: boolean }>()
const emit = defineEmits<{ saved: []; busy: [value: boolean] }>()
type DraftLine = {
  key: number
  planItemId?: number
  orderItemId?: number
  productId?: number
  version?: number
  versionValue?: string
  orderLabel?: string
  planQuantity?: number
  preparationType: 'finished' | 'parts'
  parts: PreparationPart[]
}
let nextKey = 0
const form = reactive({
  kind: props.plan?.kind || props.initialKind || 'order',
  orderId: props.plan?.customer_order_id ?? props.order?.id ?? null,
  planNo: props.plan?.plan_no || '',
  items: props.plan?.items.map((item): DraftLine => ({
    key: ++nextKey, planItemId: item.plan_item_id, orderItemId: item.customer_order_item_id ?? undefined,
    productId: item.product_id, version: item.version, versionValue: item.version_value,
    orderLabel: [item.order_product_name, item.order_appearance].filter(Boolean).join(' · '),
    planQuantity: item.plan_quantity, preparationType: item.preparation_parts.length ? 'parts' : 'finished',
    parts: item.preparation_parts.map(({ part_node_id, first_department_node_id, plan_quantity }) =>
      ({ part_node_id, first_department_node_id, plan_quantity })),
  })) || [],
})
const source = ref<CustomerOrder | undefined>(props.order)
const orders = ref<CustomerOrder[]>([])
const selected = reactive(new Map<number, PlanProduct>(props.plan?.items.map(item => [item.product_id, {
  id: item.product_id, customer_id: props.plan?.customer_id ?? 0, version: item.version, version_value: item.version_value,
  product_name: item.product_name, factory_code: item.factory_code,
}])))
const products = ref<PlanProduct[]>([])
const productOptions = computed(() => [...new Map([...selected.values(), ...products.value].map(item => [item.id, item])).values()])
const versions = reactive(new Map<number, Awaited<ReturnType<typeof queryProductVersions>>>())
const parts = reactive(new Map<string, PreparationPartChoice[]>())
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const designItemId = ref<number>()
let active = true
let productRevision = 0
let orderRevision = 0
let sourceRevision = 0

function partKey(line: DraftLine) { return `${line.productId}:${line.version}` }
function partOptions(line: DraftLine) { return parts.get(partKey(line)) ?? [] }
function partChoice(line: DraftLine, id: string) { return partOptions(line).find(part => part.part_node_id === id) }
function productLabel(id?: number) {
  const product = selected.get(id ?? 0)
  return product ? `${product.factory_code} · ${product.product_name}` : ''
}

async function loadOrders(keyword = '') {
  const current = ++orderRevision
  try {
    const result = await queryOrders(1, keyword, undefined, { is_closed: false })
    if (active && current === orderRevision) orders.value = result.data
  } catch (cause) {
    if (active && current === orderRevision) error.value = getApiErrorDetail(cause)?.message || '客户订单加载失败'
  }
}

async function searchProducts(keyword = '') {
  const current = ++productRevision
  const customerId = props.plan?.customer_id ?? source.value?.customer_id
  if (form.kind === 'order' && !customerId) return
  try {
    const result = await queryPlanProducts(form.kind === 'order' ? customerId : undefined, keyword)
    if (active && current === productRevision) products.value = result
  } catch (cause) {
    if (active && current === productRevision) error.value = getApiErrorDetail(cause)?.message || '工程产品加载失败'
  }
}

async function loadSource() {
  const current = ++sourceRevision
  loading.value = true
  error.value = ''
  try {
    const data = form.orderId ? await getOrder(form.orderId) : undefined
    if (active && current === sourceRevision) {
      source.value = data
      await searchProducts()
    }
  } catch (cause) {
    if (active && current === sourceRevision) error.value = getApiErrorDetail(cause)?.message || '客户订单加载失败'
  } finally { if (active && current === sourceRevision) loading.value = false }
}

function changeSource() {
  productRevision++
  form.items = []
  products.value = []
  selected.clear()
  source.value = undefined
  if (form.kind === 'stock') form.orderId = null
  void loadSource()
}

async function loadVersions(productId: number) {
  if (versions.has(productId)) return
  try {
    const result = await queryProductVersions(productId)
    if (active) versions.set(productId, result)
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '工程版本加载失败' }
}

function chooseProduct(line: DraftLine) {
  const product = productOptions.value.find(item => item.id === line.productId)
  line.version = undefined
  line.parts = []
  if (!product) return
  selected.set(product.id, product)
  void loadVersions(product.id)
}

async function loadParts(line: DraftLine) {
  const key = partKey(line)
  if (!line.productId || !line.version || line.preparationType !== 'parts' || parts.has(key)) return
  try {
    const result = await queryPreparationParts(line.productId, line.version)
    if (active) parts.set(key, result)
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '备料配件加载失败' }
}

function chooseParts(line: DraftLine, ids: string[]) {
  line.parts = ids.map(id => {
    const available = partChoice(line, id)?.first_departments || []
    return line.parts.find(part => part.part_node_id === id)
      ?? { part_node_id: id, first_department_node_id: available.length === 1 ? available[0]!.id : '', plan_quantity: 1 }
  })
}

function addLine() {
  form.items.push({ key: ++nextKey, preparationType: 'finished', planQuantity: 1, parts: [] })
}

async function save() {
  if (props.readonly || saving.value || loading.value) return
  const items = form.items.flatMap(line => {
    if (!line.productId || !line.version || (form.kind === 'order' && !line.orderItemId)) return []
    const preparation = line.preparationType === 'parts' ? line.parts : []
    if (line.preparationType === 'parts' && (!preparation.length || preparation.some(part =>
      !partChoice(line, part.part_node_id)?.first_departments.some(first => first.id === part.first_department_node_id)
      || !Number.isInteger(part.plan_quantity) || part.plan_quantity < 1))) return []
    const quantity = preparation.length ? preparation.reduce((sum, part) => sum + part.plan_quantity, 0) : line.planQuantity
    if (quantity === undefined || !Number.isInteger(quantity) || quantity < 1 || quantity > 2147483647) return []
    return [{ product_id: line.productId, version: line.version, plan_quantity: quantity, preparation_parts: preparation,
      customer_order_item_id: form.kind === 'order' ? line.orderItemId : undefined }]
  })
  if (!items.length || items.length !== form.items.length || (props.plan && !form.planNo.trim())) {
    error.value = '请完整填写计划明细、工程版本和数量'
    return
  }
  if (new Set(items.map(item => `${item.product_id}:${item.version}`)).size !== items.length) {
    error.value = '同一计划不能重复选择同产品同版本'
    return
  }
  const input: ProductionPlanInput = { kind: form.kind, customer_order_id: form.kind === 'order' ? form.orderId : null,
    plan_no: form.planNo.trim(), items }
  saving.value = true
  emit('busy', true)
  error.value = ''
  try {
    await savePlan(input, props.plan)
    if (active) {
      ElMessage.success('计划已保存')
      emit('saved')
    }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '计划保存失败' }
  finally { saving.value = false; emit('busy', false) }
}

onMounted(() => {
  if (!props.readonly) {
    if (!props.plan && !props.order && form.kind === 'order') void loadOrders()
    if (form.orderId && !source.value) void loadSource()
    else void searchProducts()
    for (const id of selected.keys()) void loadVersions(id)
  }
  for (const line of form.items) void loadParts(line)
})
onBeforeUnmount(() => { active = false })
</script>

<template>
  <ElForm label-position="top" :disabled="saving || loading" @submit.prevent="save">
    <div class="plan-fields">
      <ElFormItem v-if="!fixedKind && !plan" label="计划类型">
        <ElSelect v-model="form.kind" @change="changeSource">
          <ElOption label="生产计划" value="order" /><ElOption label="备料计划" value="stock" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem v-if="form.kind === 'order'" label="客户订单">
        <span v-if="plan || order">{{ plan?.order_no ?? order?.order_no }}</span>
        <ElSelect v-else v-model="form.orderId" filterable remote :remote-method="loadOrders" @change="changeSource">
          <ElOption v-for="candidate in orders" :key="candidate.id" :value="candidate.id" :label="`${candidate.order_no} · ${candidate.customer_name}`" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="计划号">
        <span v-if="readonly">{{ form.planNo }}</span>
        <ElInput v-else v-model="form.planNo" maxlength="200" :placeholder="plan ? '计划号' : '留空自动生成'" />
      </ElFormItem>
    </div>
    <ElButton v-if="!readonly" :disabled="form.kind === 'order' && !source" class="add-line" @click="addLine">添加计划明细</ElButton>
    <section v-for="line in form.items" :key="line.key" class="plan-line">
      <template v-if="readonly">
        <strong>{{ productLabel(line.productId) }} · {{ line.versionValue }}</strong>
        <p v-if="line.orderLabel">{{ line.orderLabel }}</p>
        <ElButton v-if="line.planItemId" link type="primary" @click="designItemId = line.planItemId">查看设计</ElButton>
      </template>
      <div v-else class="plan-fields">
        <ElFormItem v-if="form.kind === 'order'" label="订单明细" required>
          <ElSelect v-model="line.orderItemId" filterable placeholder="选择订单产品">
            <ElOption v-for="item in source?.items" :key="item.id" :value="item.id"
              :label="[item.product_name, item.customer_code, item.appearance].filter(Boolean).join(' · ')" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="工程产品" required>
          <ElSelect v-model="line.productId" filterable remote :remote-method="searchProducts" @change="chooseProduct(line)" placeholder="搜索厂编或产品">
            <ElOption v-for="product in productOptions" :key="product.id" :value="product.id"
              :label="`${product.factory_code} · ${product.product_name}`" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="工程版本" required>
          <ElSelect v-model="line.version" :disabled="!line.productId" placeholder="选择工程版本"
            @visible-change="(open: boolean) => { if (open && line.productId) void loadVersions(line.productId) }"
            @change="() => { line.parts = []; void loadParts(line) }">
            <ElOption v-for="version in versions.get(line.productId ?? 0)" :key="version.version" :value="version.version" :label="version.value" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem v-if="form.kind === 'stock'" label="备料类型">
          <ElRadioGroup v-model="line.preparationType" @change="() => { line.parts = []; void loadParts(line) }">
            <ElRadioButton value="finished">生产成品</ElRadioButton>
            <ElRadioButton value="parts">生产配件</ElRadioButton>
          </ElRadioGroup>
        </ElFormItem>
      </div>
      <template v-if="form.kind === 'stock' && line.preparationType === 'parts'">
        <ElFormItem v-if="!readonly" label="配件" required>
          <ElSelect :model-value="line.parts.map(part => part.part_node_id)" multiple :disabled="!line.version"
            @change="(ids: string[]) => chooseParts(line, ids)">
            <ElOption v-for="part in partOptions(line)" :key="part.part_node_id" :value="part.part_node_id" :disabled="!part.first_departments.length"
              :label="`${part.part_no} · ${part.part_name}`" />
          </ElSelect>
        </ElFormItem>
        <div v-for="part in line.parts" :key="part.part_node_id" class="plan-fields">
          <ElFormItem :label="partChoice(line, part.part_node_id)?.part_name || '配件首步'">
            <ElSelect v-model="part.first_department_node_id">
              <ElOption v-for="first in partChoice(line, part.part_node_id)?.first_departments" :key="first.id" :value="first.id" :label="first.name" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="配件计划数"><ElInputNumber v-model="part.plan_quantity" :min="1" :max="2147483647" :precision="0" /></ElFormItem>
        </div>
      </template>
      <ElFormItem v-else label="计划数" required><ElInputNumber v-model="line.planQuantity" :min="1" :max="2147483647" :precision="0" /></ElFormItem>
      <ElButton v-if="!readonly" link type="danger" @click="form.items = form.items.filter(item => item.key !== line.key)">移除明细</ElButton>
    </section>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <ElButton v-if="!readonly" native-type="submit" type="primary" :loading="saving" :disabled="loading">{{ plan ? '保存计划' : '创建计划' }}</ElButton>
  </ElForm>
  <ElDialog :model-value="designItemId !== undefined" @update:model-value="(visible: boolean) => { if (!visible) designItemId = undefined }"
    title="计划产品设计" width="min(1120px, 96vw)" destroy-on-close>
    <PlanProductDesign v-if="designItemId && plan" :key="designItemId" :plan-id="plan.id" :plan-item-id="designItemId" />
  </ElDialog>
</template>

<style scoped>
.plan-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr)); gap: 0 16px; }
.plan-fields :deep(.el-select) { width: 100%; }
.plan-line { margin-bottom: 16px; padding: 16px; border: 1px solid var(--erp-border); border-radius: 8px; }
.add-line { margin-bottom: 12px; }
</style>
