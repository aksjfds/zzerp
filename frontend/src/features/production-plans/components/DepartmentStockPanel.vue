<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import MaterialRequestsPanel from './MaterialRequestsPanel.vue'
import { queryStockPlans, queryPlanStocks, createMaterialRequest, type PlanStock } from '../api/workbench'
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore(), plans = ref<{ id: number; plan_no: string }[]>([]), plan = ref<number>()
const rows = ref<PlanStock[]>([]), total = ref(0), page = ref(1), keyword = ref('')
const loading = ref(false), error = ref(''), requesting = ref<PlanStock>(), saving = ref(false), saveError = ref('')
const target = ref<string>(), quantity = ref<number>(), note = ref(''), requests = ref<InstanceType<typeof MaterialRequestsPanel>>()
let requestId = '', signature = '', active = true, revision = 0
function targetKey(target: PlanStock['targets'][number]) { return `${target.warehouse_order_id}:${target.target_order_id}` }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    if (!plan.value) { rows.value = []; total.value = 0; return }
    const result = await queryPlanStocks(plan.value, page.value, '', null)
    if (active && current === revision) {
      if (!result.data.length && page.value > 1) { page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return }
      loadedPlanId.value = plan.value; rows.value = result.data; total.value = result.total
    }
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '仓库库存加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function refresh() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await queryStockPlans(); if (!active || current !== revision) return
    plans.value = result
    if (!result.some(item => item.id === plan.value)) plan.value = result[0]?.id
    await load(); void requests.value?.refresh()
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '排产计划加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function open(row: PlanStock) {
  requesting.value = row; quantity.value = undefined; note.value = ''; saveError.value = ''; signature = ''; requestId = ''
  target.value = row.targets.length === 1 ? targetKey(row.targets[0]!) : undefined
}
async function save() {
  if (!requesting.value || saving.value) return
  const selected = requesting.value.targets.find(item => targetKey(item) === target.value)
  if (!selected || !quantity.value || !Number.isSafeInteger(quantity.value) || quantity.value < 1 || quantity.value > Number(requesting.value.available_quantity)) { saveError.value = '请选择收料工单并填写不超过可用库存的正整数数量'; return }
  const value = { work_order_id: selected.target_order_id, warehouse_order_id: selected.warehouse_order_id, lot_id: requesting.value.id, quantity: quantity.value, note: note.value.trim() }
  const next = JSON.stringify(value); if (signature !== next) { requestId = crypto.randomUUID(); signature = next }
  saving.value = true; saveError.value = ''
  try { await createMaterialRequest({ ...value, request_id: requestId }); if (active) { requesting.value = undefined; ElMessage.success('领料申请已提交仓库'); emit('changed'); void requests.value?.refresh(); await load() } }
  catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '领料申请提交失败' }
  finally { if (active) saving.value = false }
}
defineExpose({ refresh })
onMounted(refresh); onBeforeUnmount(() => { active = false; revision++ })

const loadedPlanId = ref<number>()
const loadedPlan = localComputed(() => loadedPlanId.value)
const localRows = localComputed(() => localFilter(rows.value, keyword.value, ['product', 'material'], () => plan.value === loadedPlan.value))
</script>
<template>
  <div class="stock-workspace">
    <DataTableCard v-model:search="keyword" search-placeholder="产品 / 配件" @search="page = 1; load()" @reset-search="keyword = ''; page = 1; load()" :search-loading="loading">
      <template #title>仓库库存</template><template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>
      <template #filters><ElFormItem><ElSelect v-model="plan" placeholder="计划号" filterable ><ElOption v-for="item in plans" :key="item.id" :value="item.id" :label="item.plan_no" /></ElSelect></ElFormItem></template>
      <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
      <ResizableTable width-key="planning.department-stocks" :data="localRows" v-loading="loading" row-key="id" empty-text="当前计划暂无对应库存">
        <ElTableColumn label="仓位" width="110"><template #default="{ row }">{{ row.stock_location === 'finished' ? '成品仓' : '半成品仓' }}</template></ElTableColumn>
        <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>
        <ElTableColumn label="来源部门/加工状态" min-width="190"><template #default="{ row }">{{ row.source_department || '—' }} / {{ row.processing_status || '—' }}</template></ElTableColumn>
        <ElTableColumn class-name="data-metric" label="库存" width="110"><template #default="{ row }">{{ (BigInt(row.available_quantity) + BigInt(row.reserved_quantity)).toString() }}</template></ElTableColumn>
        <ElTableColumn label="操作" width="120"><template #default="{ row }"><ElButton v-if="auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)" link type="primary" :disabled="loading || saving || !row.targets.length || Number(row.available_quantity) <= 0" @click="open(row)">申请领料</ElButton><span v-else>—</span></template></ElTableColumn>
      </ResizableTable>
      <ElPagination v-model:current-page="page" :total="localRows.length" :page-size="50" layout="prev, pager, next, total"  />
    </DataTableCard>
    <MaterialRequestsPanel ref="requests" @changed="load(); emit('changed')" />
  </div>
  <ElDialog :model-value="!!requesting" title="领料申请" width="min(560px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @close="requesting = undefined">
    <ElForm v-if="requesting" label-position="top" :disabled="saving" @submit.prevent="save"><ElFormItem label="产品">{{ requesting.product }}</ElFormItem><ElFormItem label="配件">{{ requesting.material }} · {{ requesting.version_value }}</ElFormItem><ElFormItem label="收料工单" required><ElSelect v-model="target" placeholder="选择本部门收料工单"><ElOption v-for="item in requesting.targets" :key="targetKey(item)" :value="targetKey(item)" :label="`${item.department} · ${item.material}`" /></ElSelect></ElFormItem><ElFormItem label="领料数" required><ElInputNumber v-model="quantity" :min="1" :max="Number(requesting.available_quantity)" :precision="0" /></ElFormItem><ElFormItem label="备注"><ElInput v-model="note" type="textarea" maxlength="1000" /></ElFormItem><ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" /></ElForm>
    <template #footer><ElButton :disabled="saving" @click="requesting = undefined">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">提交申请</ElButton></template>
  </ElDialog>
</template>
<style scoped>.stock-workspace { display: grid; gap: 24px; min-width: 0; }</style>
