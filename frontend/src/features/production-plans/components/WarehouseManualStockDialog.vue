<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryManualStockChoices, recordManualStock, stockLocationNames, type StockLocation } from '../api/warehouse'
const emit = defineEmits<{ close: []; saved: [] }>()
const products = ref<{ id?: number; label: string }[]>([]), materials = ref<{ key?: string; label: string }[]>([])
const productId = ref<number>(), materialKey = ref<string>(), quantity = ref<number>(1), note = ref('')
const stockLocation = ref<StockLocation>('transit'), version = ref<number | null>(null), versionValue = ref('')
const finishedKey = ref('')
const departments = ref<{ code: string; name: string }[]>([])
const sourceDepartment = ref<string>(), processingStatus = ref('')
const checkpoints = ref<{ material_key: string; material_node_id: string; department_node_id: string; sequence: number; department_code: string }[]>([])
const checkpointId = ref<string>()
const checkpointChoices = computed(() => checkpoints.value.filter(row => row.material_key === materialKey.value))
const selectedKey = computed(() => stockLocation.value === 'finished' ? finishedKey.value : materialKey.value)
const loading = ref(false), saving = ref(false), error = ref('')
let active = true, sequence = 0
let pending: Parameters<typeof recordManualStock>[0] | undefined
async function loadProducts(keyword = '') {
  const current = ++sequence; loading.value = true; error.value = ''
  try { const data = await queryManualStockChoices(keyword); if (active && current === sequence) { products.value = data.data; departments.value = data.departments } }
  catch (cause) { if (active && current === sequence) error.value = getApiErrorDetail(cause)?.message || '产品加载失败' }
  finally { if (active && current === sequence) loading.value = false }
}
async function changeProduct() {
  const current = ++sequence; materials.value = []; materialKey.value = undefined; checkpointId.value = undefined; checkpoints.value = []; version.value = null; versionValue.value = ''; finishedKey.value = ''; error.value = ''
  if (!productId.value) return
  loading.value = true
  try { const data = await queryManualStockChoices('', productId.value); if (active && current === sequence) { materials.value = data.data; checkpoints.value = data.checkpoints; finishedKey.value = data.finished_material_key; version.value = data.source_version; versionValue.value = data.source_version_value } }
  catch (cause) { if (active && current === sequence) error.value = getApiErrorDetail(cause)?.message || '物料加载失败' }
  finally { if (active && current === sequence) loading.value = false }
}
async function save() {
  if (saving.value || loading.value) return
  if (!productId.value || !selectedKey.value || !Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1 || !note.value.trim()) {
    error.value = '请选择产品和物料，填写正整数数量及备注'; return
  }
  if (!sourceDepartment.value || !processingStatus.value.trim()) { error.value = '请选择入库部门并填写加工状态'; return }
  const checkpoint = checkpointChoices.value.find(row => row.department_node_id === checkpointId.value)
  if (!version.value || (stockLocation.value === 'transit' && !checkpoint)) { error.value = '请选择已完成工序并核对工程版本'; return }
  if (stockLocation.value === 'finished' && version.value === null) { error.value = '请刷新物料并核对成品外观版本'; return }
  const value = { source_department_code: sourceDepartment.value, processing_status: processingStatus.value.trim(),
    source_version: version.value, completed_material_node_id: checkpoint?.material_node_id ?? null,
    completed_department_node_id: checkpoint?.department_node_id ?? null,
    finished_version: stockLocation.value === 'finished' ? version.value : null, stock_location: stockLocation.value, product_id: productId.value, material_key: selectedKey.value, quantity: quantity.value, note: note.value.trim() }
  if (!pending || JSON.stringify({ ...pending, request_id: undefined }) !== JSON.stringify(value)) pending = { ...value, request_id: crypto.randomUUID() }
  saving.value = true; error.value = ''
  try { await recordManualStock(pending); if (active) { ElMessage.success('库存已录入'); emit('saved') } }
  catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '入库失败，请重试' }
  finally { if (active) saving.value = false }
}
onMounted(loadProducts)
onBeforeUnmount(() => { active = false; sequence += 1 })
</script>
<template>
  <ElDialog :model-value="true" title="无来源录入库存" width="min(560px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @close="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="产品" required><ElSelect v-model="productId" filterable remote :remote-method="loadProducts" :loading="loading" @change="changeProduct"><ElOption v-for="item in products" :key="item.id" :value="item.id!" :label="item.label" /></ElSelect></ElFormItem>
      <ElFormItem v-if="stockLocation !== 'finished'" label="配件/装配体" required><ElSelect v-model="materialKey" filterable :loading="loading" :disabled="!productId || loading" @visible-change="(value: boolean) => value && productId && !materials.length && changeProduct()"><ElOption v-for="item in materials" :key="item.key" :value="item.key!" :label="item.label" /></ElSelect></ElFormItem>
<ElFormItem label="仓位" required><ElSelect v-model="stockLocation"><ElOption v-for="(label, code) in stockLocationNames" :key="code" :value="code" :label="label" /></ElSelect></ElFormItem>
<ElFormItem v-if="stockLocation === 'finished'" label="物料"><span>成品（按产品件数录入）</span></ElFormItem>
<ElFormItem v-if="stockLocation === 'finished'" label="外观版本" required><span>{{ versionValue || '—' }}</span><ElButton text :disabled="!productId || loading" @click="changeProduct">刷新物料</ElButton></ElFormItem>
      <ElFormItem v-else label="工程版本"><span>{{ versionValue || '—' }}</span></ElFormItem>
      <ElFormItem v-if="stockLocation === 'transit'" label="已完成工序" required>
        <ElSelect v-model="checkpointId" placeholder="选择已完成的部门工序" :disabled="loading || !materialKey">
          <ElOption v-for="row in checkpointChoices" :key="row.department_node_id" :value="row.department_node_id"
            :label="`${row.sequence} · ${departments.find(item => item.code === row.department_code)?.name || row.department_code}`" />
        </ElSelect>
      </ElFormItem>
      <div class="processing-fields">
        <ElFormItem label="入库部门" required>
          <ElSelect v-model="sourceDepartment" filterable placeholder="选择部门">
            <ElOption v-for="item in departments" :key="item.code" :value="item.code" :label="item.name" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="加工状态" required><ElInput v-model="processingStatus" placeholder="填写已完成的加工" maxlength="100" /></ElFormItem>
      </div>
      <ElFormItem label="数量" required><ElInputNumber v-model="quantity" :min="1" :max="Number.MAX_SAFE_INTEGER" :precision="0" /></ElFormItem>
      <ElFormItem label="备注" required><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" show-word-limit /></ElFormItem>
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="emit('close')">取消</ElButton><ElButton type="primary" :loading="saving" :disabled="loading" @click="save">录入库存</ElButton></template>
  </ElDialog>
</template>


<style scoped>
.processing-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
@media (max-width: 520px) { .processing-fields { grid-template-columns: 1fr; gap: 0; } }
</style>
