<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryManualStockChoices, recordManualStock, stockLocationNames, type StockLocation, type WarehouseCatalog, type WarehouseCheckpoint } from '../api/warehouse'

const modalDialog = ref<DialogInstance>()

const emit = defineEmits<{ close: []; saved: [] }>()
const products = ref<WarehouseCatalog['data']>([]), materials = ref<WarehouseCatalog['data']>([])
const versions = ref<WarehouseCatalog['versions']>([]), departments = ref<WarehouseCatalog['departments']>([])
const productId = ref<number>(), version = ref<number>(), materialKey = ref<string>(), checkpointId = ref<string>()
const checkpoints = ref<WarehouseCheckpoint[]>([]), finishedKey = ref('')
const stockLocation = ref<StockLocation>('transit'), processingStatus = ref(''), quantity = ref(1), note = ref('')
const isFinished = computed(() => !!finishedKey.value && materialKey.value === finishedKey.value)
const materialChoices = computed(() => finishedKey.value ? [...materials.value, { key: finishedKey.value, label: '成品' }] : materials.value)
const checkpointChoices = computed(() => checkpoints.value.filter(row => row.material_key === materialKey.value))
function checkpointLabel(row: WarehouseCheckpoint) {
  const name = departments.value.find(item => item.code === row.department_code)?.name || row.department_code
  return checkpointChoices.value.filter(item => item.department_code === row.department_code).length > 1
    ? `${name} · 第${row.department_occurrence}次` : name
}
const catalogLoading = ref(false), productLoading = ref(false), saving = ref(false), error = ref('')
let active = true, productRevision = 0, catalogRevision = 0
let productRequest: AbortController | undefined, catalogRequest: AbortController | undefined
let pending: Parameters<typeof recordManualStock>[0] | undefined

async function loadProducts(keyword = '') {
  productRequest?.abort(); const request = new AbortController(); productRequest = request
  const current = ++productRevision; productLoading.value = true
  try {
    const data = await queryManualStockChoices(keyword, undefined, undefined, request.signal)
    if (active && current === productRevision) products.value = data.data
  } catch (cause) {
    if (active && current === productRevision && !request.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '产品加载失败'
  } finally { if (active && current === productRevision) productLoading.value = false }
}
function changeMaterial() {
  checkpointId.value = undefined; processingStatus.value = ''
  if (isFinished.value) stockLocation.value = 'finished'
  else if (stockLocation.value === 'finished') stockLocation.value = 'transit'
}
async function loadCatalog(selectedVersion?: number) {
  catalogRequest?.abort(); const request = new AbortController(); catalogRequest = request
  const current = ++catalogRevision
  materials.value = []; materialKey.value = undefined; checkpoints.value = []; finishedKey.value = ''
  changeMaterial(); catalogLoading.value = false; error.value = ''
  if (!productId.value) return
  catalogLoading.value = true
  try {
    const data = await queryManualStockChoices('', productId.value, selectedVersion, request.signal)
    if (!active || current !== catalogRevision) return
    materials.value = data.data; checkpoints.value = data.checkpoints; finishedKey.value = data.finished_material_key
    versions.value = data.versions; version.value = data.version ?? undefined; departments.value = data.departments
  } catch (cause) {
    if (active && current === catalogRevision && !request.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '版本物料加载失败'
  } finally { if (active && current === catalogRevision) catalogLoading.value = false }
}
function changeProduct() { versions.value = []; version.value = undefined; void loadCatalog() }
async function save() {
  if (saving.value || catalogLoading.value) return
  if (!productId.value || !version.value || !materialKey.value || !Number.isSafeInteger(quantity.value) || quantity.value < 1 || !note.value.trim()) {
    error.value = '请选择产品、版本和物料，填写正整数数量及备注'; return
  }
  const checkpoint = checkpointChoices.value.find(row => row.department_node_id === checkpointId.value)
  if (!isFinished.value && (!checkpoint || !processingStatus.value.trim())) { error.value = '请选择来源部门并填写加工状态'; return }
  const value = {
    version: version.value, completed_material_node_id: isFinished.value ? null : checkpoint!.material_node_id,
    completed_department_node_id: isFinished.value ? null : checkpoint!.department_node_id,
    processing_status: isFinished.value ? null : processingStatus.value.trim(),
    stock_location: isFinished.value ? 'finished' as const : stockLocation.value,
    product_id: productId.value, material_key: materialKey.value, quantity: quantity.value, note: note.value.trim(),
  }
  if (!pending || JSON.stringify({ ...pending, request_id: undefined }) !== JSON.stringify(value)) pending = { ...value, request_id: crypto.randomUUID() }
  saving.value = true; error.value = ''
  try { await recordManualStock(pending); if (active) { ElMessage.success('库存已录入'); emit('saved') } }
  catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '入库失败，请重试' }
  finally { saving.value = false }
}
onMounted(loadProducts)
onBeforeUnmount(() => { active = false; productRevision += 1; catalogRevision += 1; productRequest?.abort(); catalogRequest?.abort() })
</script>

<template>
  <ElDialog ref="modalDialog" :model-value="true" title="无来源录入库存" width="min(560px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="产品" required><ElSelect v-model="productId" filterable remote clearable :remote-method="loadProducts" :loading="productLoading" @change="changeProduct"><ElOption v-for="item in products" :key="item.id" :value="item.id!" :label="item.label" /></ElSelect></ElFormItem>
      <ElFormItem label="版本" required>
        <div class="version-field"><ElSelect v-model="version" filterable :disabled="!productId || catalogLoading" :loading="catalogLoading" placeholder="选择版本" @change="loadCatalog"><ElOption v-for="item in versions" :key="item.version" :value="item.version" :label="item.value" /></ElSelect><ElButton text :disabled="!productId || catalogLoading" @click="loadCatalog(version)">刷新</ElButton></div>
      </ElFormItem>
      <ElFormItem label="配件/成品" required><ElSelect v-model="materialKey" filterable clearable :loading="catalogLoading" :disabled="!version || catalogLoading" placeholder="选择配件或成品" @change="changeMaterial"><ElOption v-for="item in materialChoices" :key="item.key" :value="item.key!" :label="item.label" /></ElSelect></ElFormItem>
      <ElFormItem label="仓位" required><ElSelect v-model="stockLocation"><ElOption v-for="(label, code) in stockLocationNames" :key="code" :value="code" :label="label" :disabled="isFinished ? code !== 'finished' : code === 'finished'" /></ElSelect></ElFormItem>
      <template v-if="!isFinished">
        <ElFormItem label="来源部门" required><ElSelect v-model="checkpointId" :disabled="catalogLoading || !materialKey" placeholder="选择来源工序"><ElOption v-for="row in checkpointChoices" :key="row.department_node_id" :value="row.department_node_id" :label="checkpointLabel(row)" /></ElSelect></ElFormItem>
        <ElFormItem label="加工状态" required><ElInput v-model="processingStatus" placeholder="填写当前加工状态" maxlength="100" /></ElFormItem>
      </template>
      <ElFormItem :label="isFinished ? '数量（件）' : '数量'" required><ElInputNumber v-model="quantity" :min="1" :max="Number.MAX_SAFE_INTEGER" :precision="0" /></ElFormItem>
      <ElFormItem label="备注" required><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" show-word-limit /></ElFormItem>
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="catalogLoading" @click="save">录入库存</ElButton></template>
  </ElDialog>
</template>

<style scoped>
.version-field { display: flex; align-items: center; gap: 8px; width: 100%; }.version-field .el-select { flex: 1; min-width: 0; }
.el-alert { margin-bottom: 16px; }
</style>
