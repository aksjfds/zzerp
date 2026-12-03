<script setup lang="ts">
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage, type DialogInstance } from 'element-plus'
import type { ProductionDepartment } from '@/features/production-departments'
import { getApiErrorDetail } from '@/api/request'
import { exportProductionReport, queryReportPlanChoices, type ReportPlanChoice, type ProductionReportFilters } from '../api/reports'

const modalDialog = ref<DialogInstance>()

const props = defineProps<{ departments: ProductionDepartment[]; initialDepartment?: string; initialPlanNo: string }>()
const emit = defineEmits<{ close: [] }>()
const reportType = ref<'summary' | 'department'>(props.initialDepartment ? 'department' : 'summary')
const department = ref(props.initialDepartment || ''), planNos = ref<string[]>([])
const orderOptions = ref<ReportPlanChoice[]>([]), orderLoading = ref(false)
const product = ref('')
const orderSearch = ref(props.initialPlanNo)
const dates = ref<[string, string] | null>(null), saving = ref(false), error = ref('')
const selectedDepartment = computed(() => props.departments.find(item => item.code === department.value))
let active = true, controller: AbortController | undefined
let orderController: AbortController | undefined, orderSequence = 0
const orderError = ref('')
const orderInputKey = computed(() => `${reportType.value}:${department.value}:${dates.value?.join(':') || ''}`)
function reportContext(): Omit<ProductionReportFilters, 'plan_nos'> {
  return { report_type: reportType.value, department_code: reportType.value === 'department' ? department.value : undefined,
    delivery_from: dates.value?.[0], delivery_to: dates.value?.[1] }
}
watch([reportType, department, dates], () => {
  orderSequence += 1; orderController?.abort(); orderError.value = ''; orderOptions.value = []; orderLoading.value = false
})
async function suggestOrders(value: string) {
  orderSearch.value = value
  const current = ++orderSequence
  orderController?.abort(); orderError.value = ''
  if (value.trim().length > 200) { orderOptions.value = []; orderLoading.value = false; orderError.value = '计划号搜索最多200字符'; return }
  if ((reportType.value === 'department' && !selectedDepartment.value) || (dates.value && dates.value[0] > dates.value[1])) { orderOptions.value = []; orderLoading.value = false; return }
  const request = new AbortController(); orderController = request; orderLoading.value = true
  try {
    const choices = await queryReportPlanChoices({ ...reportContext(), plan_no: value.trim() || undefined }, request.signal)
    if (active && current === orderSequence) orderOptions.value = choices
  } catch (cause) {
    if (active && current === orderSequence && !request.signal.aborted) {
      orderError.value = getApiErrorDetail(cause)?.message || '计划号加载失败，请重试'
      orderOptions.value = []
    }
  } finally { if (active && current === orderSequence) orderLoading.value = false }
}
function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob), link = document.createElement('a')
  link.href = url; link.download = filename
  document.body.append(link)
  try { link.click() }
  finally { link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000) }
}
async function save() {
  if (saving.value) return
  error.value = ''
  if (reportType.value === 'department' && !selectedDepartment.value) { error.value = '请选择导出部门'; return }
  if (dates.value && dates.value[0] > dates.value[1]) { error.value = '计划交期开始日期不能晚于结束日期'; return }
  const filters: ProductionReportFilters = { ...reportContext(), plan_nos: [...new Set(planNos.value)], product: product.value.trim() }
  const filename = reportType.value === 'summary' ? '生产进度总表.xlsx' : `${selectedDepartment.value!.name}部门表.xlsx`
  saving.value = true; controller = new AbortController()
  try {
    const blob = await exportProductionReport(filters, controller.signal)
    if (!active) return
    download(blob, filename); ElMessage.success('报表已导出'); emit('close')
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || (cause instanceof Error ? cause.message : '导出失败，请重试') }
  finally { if (active) saving.value = false }
}
onBeforeUnmount(() => { active = false; orderSequence += 1; orderController?.abort(); controller?.abort() })
</script>

<template>
  <ElDialog ref="modalDialog" :model-value="true" title="导出报表" width="min(560px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <SearchFilters :disabled="saving" @submit.prevent="save">
      <ElFormItem><ElSelect aria-label="计划号" :key="orderInputKey" v-model="planNos" multiple filterable remote reserve-keyword clearable collapse-tags collapse-tags-tooltip :max-collapse-tags="3" :remote-method="suggestOrders" :debounce="250" :loading="orderLoading" placeholder="计划号" @visible-change="(visible: boolean) => visible && suggestOrders(orderSearch)"><ElOption v-for="item in orderOptions" :key="item.value" :value="item.value" :label="item.value" /></ElSelect><span v-if="orderError" class="order-error" role="alert">{{ orderError }}</span></ElFormItem>
      <ElFormItem><ElInput v-model="product" aria-label="产品 / 配件" placeholder="产品 / 配件" clearable maxlength="200" /></ElFormItem>
      <ElFormItem><ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" format="YYYY-MM-DD" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" clearable /></ElFormItem>
      <ElFormItem><ElRadioGroup v-model="reportType"><ElRadioButton value="summary">总表</ElRadioButton><ElRadioButton value="department">部门表</ElRadioButton></ElRadioGroup></ElFormItem>
      <ElFormItem v-if="reportType === 'department'"  required><ElSelect aria-label="部门" v-model="department" filterable placeholder="部门"><ElOption v-for="item in departments" :key="item.code" :value="item.code" :label="item.name" /></ElSelect></ElFormItem>
    </SearchFilters>
    <template #footer><ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">导出XLSX</ElButton></template>
  </ElDialog>
</template>

<style scoped>
.el-alert { margin-bottom: 16px; }
.order-error { display: block; color: var(--erp-danger); font-size: 12px; line-height: 1.5; margin-top: 4px; }
.el-form :deep(.el-date-editor) { width: 100%; min-width: 0; }
</style>
