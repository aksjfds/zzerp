<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import MaterialRequestsPanel from './MaterialRequestsPanel.vue'
import { stockLocationNames, type StockLocation } from '../api/warehouse'
import { queryStockPlans, queryPlanStocks, createMaterialRequest, type PlanStock } from '../api/workbench'
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore(), plans = ref<{ id: number; plan_no: string }[]>([]), plan = ref<number>()
const rows = ref<PlanStock[]>([]), page = ref(1), keyword = ref(''), loadedPlanId = ref<number>()
const loading = ref(false), error = ref(''), requesting = ref<PlanStock>(), saving = ref(false), saveError = ref('')
const target = ref<string>(), quantity = ref<number>(), note = ref(''), requests = ref<InstanceType<typeof MaterialRequestsPanel>>()
let requestId = '', signature = '', active = true, revision = 0
function targetKey(target: PlanStock['targets'][number]) { return `${target.warehouse_order_id}:${target.target_order_id}` }
const selectedTarget = computed(() => requesting.value?.targets.find(item => targetKey(item) === target.value))
const available = computed(() => {
  const selected = selectedTarget.value
  return selected ? Math.min(Number(selected.available_quantity) * selected.source_units_per_item, Number.MAX_SAFE_INTEGER) : 0
})
const filteredRows = computed(() => localFilter(rows.value, keyword.value, ['product', 'material'], () => plan.value === loadedPlanId.value))
const visibleRows = computed(() => filteredRows.value.slice((page.value - 1) * 50, page.value * 50))
watch(keyword, () => { page.value = 1 })
function changePlan() { page.value = 1; void load() }
function usableTargets(row: PlanStock) { return row.targets.filter(item => Number(item.available_quantity) > 0) }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  const planId = plan.value
  try {
    if (!planId) { rows.value = []; loadedPlanId.value = undefined; return }
    const loaded: PlanStock[] = []
    for (let nextPage = 1; ; nextPage++) {
      const result = await queryPlanStocks(planId, nextPage, '', null)
      if (!active || current !== revision) return
      loaded.push(...result.data)
      if (!result.data.length || loaded.length >= result.total) break
    }
    loadedPlanId.value = planId
    rows.value = [...new Map(loaded.map(row => [row.key, row])).values()]
    page.value = Math.min(page.value, Math.max(1, Math.ceil(filteredRows.value.length / 50)))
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
  const choices = usableTargets(row)
  target.value = choices.length === 1 && choices[0] ? targetKey(choices[0]) : undefined
}
async function save() {
  if (!requesting.value || saving.value) return
  const selected = selectedTarget.value
  if (!selected || !quantity.value || !Number.isSafeInteger(quantity.value) || quantity.value < 1 || quantity.value > available.value) { saveError.value = '请选择收料工单并填写不超过可用库存的正整数数量'; return }
  const value = { work_order_id: selected.target_order_id, warehouse_order_id: selected.warehouse_order_id, group_key: requesting.value.key, quantity: quantity.value, note: note.value.trim() }
  const next = JSON.stringify(value); if (signature !== next) { requestId = crypto.randomUUID(); signature = next }
  saving.value = true; saveError.value = ''
  try { await createMaterialRequest({ ...value, request_id: requestId }); if (active) { requesting.value = undefined; ElMessage.success('领料申请已提交仓库'); emit('changed'); void requests.value?.refresh(); await load() } }
  catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '领料申请提交失败' }
  finally { if (active) saving.value = false }
}
defineExpose({ refresh })
onMounted(refresh); onBeforeUnmount(() => { active = false; revision++ })

</script>
<template>
  <div class="stock-workspace">
    <DataTableCard v-model:search="keyword" search-placeholder="产品 / 配件">
      <template #title>仓库库存</template><template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>
      <template #filters><ElFormItem><ElSelect v-model="plan" placeholder="计划号" filterable @change="changePlan"><ElOption v-for="item in plans" :key="item.id" :value="item.id" :label="item.plan_no" /></ElSelect></ElFormItem></template>
      <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
      <ResizableTable width-key="planning.department-stocks" :data="visibleRows" v-loading="loading" row-key="key" empty-text="当前计划暂无对应库存">
        <ElTableColumn label="仓位" width="110"><template #default="{ row }">{{ stockLocationNames[row.stock_location as StockLocation] }}</template></ElTableColumn>
        <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>
        <ElTableColumn label="来源部门/加工状态" min-width="190"><template #default="{ row }">{{ row.source_department || '—' }} / {{ row.processing_status || '—' }}</template></ElTableColumn>
        <ElTableColumn class-name="data-metric" label="库存" width="110"><template #default="{ row }">{{ (BigInt(row.available_quantity) + BigInt(row.reserved_quantity)).toString() }}</template></ElTableColumn>
        <ElTableColumn label="操作" width="120"><template #default="{ row }"><ElButton v-if="auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)" link type="primary" :disabled="loading || saving || !usableTargets(row).length" @click="open(row)">申请领料</ElButton><span v-else>—</span></template></ElTableColumn>
      </ResizableTable>
      <ElPagination v-model:current-page="page" :total="filteredRows.length" :page-size="50" layout="prev, pager, next, total"  />
    </DataTableCard>
    <MaterialRequestsPanel ref="requests" @changed="load(); emit('changed')" />
  </div>
  <ElDialog :model-value="!!requesting" title="领料申请" width="min(560px, 94vw)" align-center :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @close="requesting = undefined">
    <ElForm v-if="requesting" label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="仓位">{{ stockLocationNames[requesting.stock_location] }}</ElFormItem>
      <ElFormItem label="配件">{{ materialIdentity(requesting).factoryCode }} · {{ materialIdentity(requesting).name }} · {{ requesting.version_value }}</ElFormItem>
      <ElFormItem label="来源部门/加工状态">{{ requesting.source_department || '—' }} / {{ requesting.processing_status || '—' }}</ElFormItem>
      <ElFormItem label="收料工单" required><ElSelect v-model="target" placeholder="选择本部门收料工单">
        <ElOption v-for="item in requesting.targets" :key="targetKey(item)" :value="targetKey(item)" :label="item.department + ' · ' + item.material" :disabled="Number(item.available_quantity) <= 0" />
      </ElSelect></ElFormItem>
      <ElFormItem :label="'领料数（可领 ' + available + '）'" required><ElInputNumber v-model="quantity" :disabled="available === 0" :min="1" :max="Math.max(available, 1)" :precision="0" /></ElFormItem>
      <ElFormItem label="备注"><ElInput v-model="note" type="textarea" maxlength="1000" /></ElFormItem>
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" />
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="requesting = undefined">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">提交申请</ElButton></template>
  </ElDialog>
</template>
<style scoped>.stock-workspace { display: grid; gap: 24px; min-width: 0; }</style>
