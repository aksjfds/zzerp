<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { ProductionDepartment } from '@/features/production-departments'
import { getApiErrorDetail } from '@/api/request'
import { exportProductionReport, queryReportOrderChoices, type ReportOrderChoice, type ProductionReportFilters } from '../api/reports'

const props = defineProps<{ departments: ProductionDepartment[]; initialDepartment?: string; initialOrderNo: string }>()
const emit = defineEmits<{ close: [] }>()
const reportType = ref<'summary' | 'department'>(props.initialDepartment ? 'department' : 'summary')
const department = ref(props.initialDepartment || ''), orderNos = ref<string[]>([])
const orderOptions = ref<ReportOrderChoice[]>([]), orderLoading = ref(false)
const orderSearch = ref(props.initialOrderNo)
const dates = ref<[string, string] | null>(null), saving = ref(false), error = ref('')
const selectedDepartment = computed(() => props.departments.find(item => item.code === department.value))
let active = true, controller: AbortController | undefined
let orderController: AbortController | undefined, orderSequence = 0
const orderError = ref('')
const orderInputKey = computed(() => `${reportType.value}:${department.value}:${dates.value?.join(':') || ''}`)
function reportContext(): Omit<ProductionReportFilters, 'order_nos'> {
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
  if (value.trim().length > 200) { orderOptions.value = []; orderLoading.value = false; orderError.value = '订单号搜索最多200字符'; return }
  if ((reportType.value === 'department' && !selectedDepartment.value) || (dates.value && dates.value[0] > dates.value[1])) { orderOptions.value = []; orderLoading.value = false; return }
  const request = new AbortController(); orderController = request; orderLoading.value = true
  try {
    const choices = await queryReportOrderChoices({ ...reportContext(), order_no: value.trim() || undefined }, request.signal)
    if (active && current === orderSequence) orderOptions.value = choices
  } catch (cause) {
    if (active && current === orderSequence && !request.signal.aborted) {
      orderError.value = getApiErrorDetail(cause)?.message || '订单号加载失败，请重试'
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
  if (dates.value && dates.value[0] > dates.value[1]) { error.value = '订单交期开始日期不能晚于结束日期'; return }
  const filters: ProductionReportFilters = { ...reportContext(), order_nos: [...new Set(orderNos.value)] }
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
  <ElDialog :model-value="true" title="导出报表" width="min(560px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @close="emit('close')">
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
      <ElFormItem label="报表类型"><ElRadioGroup v-model="reportType"><ElRadioButton value="summary">总表</ElRadioButton><ElRadioButton value="department">部门表</ElRadioButton></ElRadioGroup></ElFormItem>
      <ElFormItem v-if="reportType === 'department'" label="部门" required><ElSelect v-model="department" filterable placeholder="选择部门"><ElOption v-for="item in departments" :key="item.code" :value="item.code" :label="item.name" /></ElSelect></ElFormItem>
      <ElFormItem label="订单交期"><ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" format="YYYY-MM-DD" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" clearable /></ElFormItem>
      <ElFormItem label="订单号"><ElSelect :key="orderInputKey" v-model="orderNos" multiple filterable remote reserve-keyword clearable collapse-tags collapse-tags-tooltip :max-collapse-tags="3" :remote-method="suggestOrders" :debounce="250" :loading="orderLoading" placeholder="搜索并选择订单号" @visible-change="(visible: boolean) => visible && suggestOrders(orderSearch)"><ElOption v-for="item in orderOptions" :key="item.value" :value="item.value" :label="item.value" /></ElSelect><span v-if="orderError" class="order-error" role="alert">{{ orderError }}</span></ElFormItem>
    </ElForm>
    <template #footer><ElButton :disabled="saving" @click="emit('close')">取消</ElButton><ElButton type="primary" :loading="saving" @click="save">导出XLSX</ElButton></template>
  </ElDialog>
</template>

<style scoped>
.el-alert { margin-bottom: 16px; }
.order-error { display: block; color: var(--erp-danger); font-size: 12px; line-height: 1.5; margin-top: 4px; }
.el-form :deep(.el-date-editor) { width: 100%; min-width: 0; }
</style>
