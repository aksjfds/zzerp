<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, useId } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryRepairTargets, queryQualityOrigin, saveInspection, type QualityOrigin, type InspectionBatch, type RepairTarget } from '../api/quality'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ batch: InspectionBatch }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const form = reactive({ good: 0, scrap: 0, rework: 0, lost: 0, target: undefined as string | undefined, note: '' })
const countFields = [
  { key: 'good', label: '合格数' },
  { key: 'scrap', label: '报废数' },
  { key: 'rework', label: '返修数' },
  { key: 'lost', label: '遗失数' },
] as const
const formId = useId()
const targets = ref<RepairTarget[]>([])
const origin = ref<QualityOrigin>()
const auth = useAuthStore()
const canRepairOriginal = computed(() => auth.hasPermission('qc:repair-original') && origin.value?.department_code !== 'qc')
const canRepairCross = computed(() => auth.hasPermission('qc:repair-cross'))
const repairKind = ref<'original' | 'cross'>(canRepairOriginal.value ? 'original' : 'cross')
const loading = ref(false), saving = ref(false), error = ref('')
const formDisabled = computed(() => saving.value || loading.value || !!error.value)
const batchQuantity = computed(() => Number(props.batch.quantity))
const remaining = computed(() => {
  const counts = countFields.map(({ key }) => form[key])
  if (counts.some(value => !Number.isSafeInteger(value) || value < 0)) return undefined
  return BigInt(props.batch.quantity) - counts.reduce((sum, value) => sum + BigInt(value), 0n)
})
const quantityStatus = computed(() => {
  const quantity = remaining.value
  if (quantity === undefined) return '请补齐质检数量'
  if (quantity === 0n) return '数量已核对'
  return quantity > 0n ? `未分配 ${quantity}` : `超出 ${-quantity}`
})
const noteRequired = computed(() => form.scrap > 0 || form.rework > 0 || form.lost > 0)
const originalTarget = computed(() => targets.value.find(target => target.code === origin.value?.department_code))
const crossTargets = computed(() => targets.value.filter(target => target.code !== origin.value?.department_code))
const requestId = crypto.randomUUID()
let active = true

function fillGood() {
  const quantity = remaining.value
  if (quantity !== undefined && quantity > 0n) form.good += Number(quantity)
}

async function load() {
  loading.value = true
  error.value = ''
  try { const [result, source] = await Promise.all([queryRepairTargets(props.batch.work_order_id), queryQualityOrigin(props.batch)]); if (active) { targets.value = result; origin.value = source; if (!canRepairOriginal.value) repairKind.value = 'cross' } }
  catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '返修部门加载失败' }
  finally { if (active) loading.value = false }
}
async function save() {
  if (formDisabled.value) return
  if (remaining.value !== 0n) {
    ElMessage.warning('合格、报废、返修和遗失数量之和必须等于待质检数量')
    return
  }
  if (noteRequired.value && !form.note.trim()) { ElMessage.warning('有报废、返修或遗失时必须填写备注'); return }
  const repairDepartment = repairKind.value === 'original' ? origin.value?.department_code : form.target
  if (form.rework > 0 && !(repairKind.value === 'original' ? canRepairOriginal.value : canRepairCross.value)) {
    ElMessage.warning('当前账号无权发起此类返修')
    return
  }
  if (form.rework > 0 && !repairDepartment) { ElMessage.warning('请选择返修部门'); return }
  if (!props.batch.source_kind) return
  saving.value = true
  try {
    await saveInspection({ assignment_id: props.batch.assignment_id,
      lost_quantity: form.lost, good_quantity: form.good, scrap_quantity: form.scrap, rework_quantity: form.rework,
      repair_department_code: form.rework > 0 ? repairDepartment! : null, repair_kind: form.rework > 0 ? repairKind.value : null, request_id: requestId, note: form.note.trim() })
    if (active) { ElMessage.success(form.rework > 0 ? '质检已登记，返修交接票已创建' : '质检已登记'); emit('saved') }
  } catch (cause) { if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '质检保存失败') }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false })
</script>
<template>
  <ElDialog ref="modalDialog" :model-value="true" title="来料质检" width="min(580px, 94vw)" align-center
    :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <div class="inspection-summary">
      <div class="inspection-material">
        <p class="product-name">{{ batch.product }}</p>
        <p class="material-name">{{ batch.material }}</p>
        <p class="inspection-meta">
          <span>{{ batch.plan_no }}</span>
          <span v-if="origin?.worker_name">加工工人 {{ origin.worker_name }}</span>
        </p>
      </div>
      <div class="inspection-total">
        <span>待质检数量</span>
        <strong>{{ batch.quantity }}</strong>
      </div>
    </div>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElForm :id="formId" class="inspection-form" label-position="top" :disabled="formDisabled" :aria-busy="loading" @submit.prevent="save">
      <div class="qc-counts">
        <ElFormItem v-for="{ key, label } in countFields" :key="key" :label="label" :class="`count-${key}`">
          <ElInputNumber v-model="form[key]" :disabled="key === 'rework' && !canRepairOriginal && !canRepairCross" :min="0" :max="batchQuantity" :precision="0" />
        </ElFormItem>
      </div>
      <div class="quantity-check">
        <span role="status" :class="{ balanced: remaining === 0n, exceeded: remaining !== undefined && remaining < 0n }">{{ quantityStatus }}</span>
        <ElButton type="primary" link :disabled="formDisabled || remaining === undefined || remaining <= 0n" @click="fillGood">剩余计为合格</ElButton>
      </div>
      <ElFormItem v-if="form.rework > 0" label="返修方式" required>
        <div class="repair-options">
          <ElRadioGroup v-model="repairKind" aria-label="返修方式">
            <ElRadioButton value="original"  :disabled="!canRepairOriginal">原部门原工人</ElRadioButton>
            <ElRadioButton value="cross" :disabled="!canRepairCross">跨部门返修</ElRadioButton>
          </ElRadioGroup>
          <span v-if="repairKind === 'original' && (originalTarget || origin?.worker_name)" class="repair-recipient">{{ originalTarget?.label }} {{ origin?.worker_name }}</span>
          <ElSelect v-if="repairKind === 'cross'" v-model="form.target" aria-label="返修部门" filterable placeholder="选择返修部门">
            <ElOption v-for="item in crossTargets" :key="item.code" :value="item.code" :label="item.label" />
          </ElSelect>
        </div>
      </ElFormItem>
      <ElFormItem class="inspection-note" label="备注" :required="noteRequired">
        <ElInput v-model="form.note" type="textarea" :rows="2" maxlength="2000"
          :placeholder="noteRequired ? '请填写报废、返修或遗失说明' : '填写质检备注'" />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton>
      <ElButton type="primary" native-type="submit" :form="formId" :loading="saving" :disabled="formDisabled">登记质检</ElButton>
    </template>
  </ElDialog>
</template>
<style scoped>
.inspection-summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px 24px;
  padding: 14px 16px;
  border: 1px solid var(--erp-border);
  border-radius: 8px;
  background: var(--erp-surface-muted);
}
.inspection-material { flex: 1 1 200px; min-width: 0; overflow-wrap: anywhere; }
.inspection-summary p { margin: 0; }
.product-name { font-size: 16px; font-weight: 700; }
.material-name { color: var(--erp-text-secondary); }
.inspection-summary .inspection-meta { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 6px; color: var(--erp-text-secondary); font-size: 13px; }
.inspection-total { display: grid; gap: 2px; text-align: end; color: var(--erp-text-secondary); font-size: 13px; }
.inspection-total strong { color: var(--erp-primary-strong); font-size: 24px; font-variant-numeric: tabular-nums; }
.inspection-form { margin-top: 16px; padding-top: var(--erp-control-lift); }
.qc-counts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.qc-counts .el-form-item { margin-bottom: 0; }
.qc-counts .el-input-number { width: 100%; }
.count-good :deep(.el-form-item__label), .balanced { color: var(--erp-success-strong); }
.count-rework :deep(.el-form-item__label) { color: var(--erp-warning-strong); }
.count-scrap :deep(.el-form-item__label), .count-lost :deep(.el-form-item__label), .exceeded { color: var(--erp-danger-strong); }
.quantity-check { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 12px; margin: 12px 0 16px; color: var(--erp-text-secondary); font-weight: 600; }
.repair-options { display: grid; width: 100%; gap: 8px; }
.repair-recipient { color: var(--erp-text-secondary); }
.inspection-note { margin-bottom: 0; }
</style>
