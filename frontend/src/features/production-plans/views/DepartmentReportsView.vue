<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import PageHeader from '@/shared/layout/PageHeader.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { exportDepartmentReport, queryDepartmentReport, type DepartmentReportFilters, type DepartmentReportPage, type DepartmentReportType } from '../api/department-reports'

const props = defineProps<{ departmentCode: string }>()
const types = computed<{ value: DepartmentReportType; label: string; date: string }[]>(() => {
  if (props.departmentCode === 'outsource') return [{ value: 'outsource', label: '委外加工表', date: '外发日期' }]
  const values: { value: DepartmentReportType; label: string; date: string }[] = [{ value: 'issues', label: '出料报表', date: '出料日期' }]
  if (props.departmentCode === 'grinding') values.push({ value: 'grinding_workers', label: '磨房工人质检表', date: '原始交接日期' })
  if (props.departmentCode === 'qc') values.push({ value: 'qc_workers', label: 'QC工人工作表', date: '派工日期' })
  return values
})
const reportType = ref<DepartmentReportType>(types.value[0]!.value)
function monthDates(): [string, string] {
  const now = new Date(), prefix = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
  return [`${prefix}-01`, `${prefix}-${String(now.getDate()).padStart(2, '0')}`]
}
const dates = ref<[string, string] | null>(monthDates()), planNo = ref('')
const product = ref(''), worker = ref(''), process = ref(''), vendor = ref('')
const result = ref<DepartmentReportPage>(), page = ref(1), loading = ref(false), exporting = ref(false), error = ref('')
const dateLabel = computed(() => types.value.find(item => item.value === reportType.value)?.date || '日期')
const workerReport = computed(() => reportType.value === 'grinding_workers' || reportType.value === 'qc_workers')
let active = true, revision = 0, request: AbortController | undefined, exportRequest: AbortController | undefined
const applied = ref<DepartmentReportFilters>()
const dirty = computed(() => JSON.stringify(filters()) !== JSON.stringify(applied.value))
function filters(): DepartmentReportFilters {
  return { report_type: reportType.value, date_from: dates.value?.[0], date_to: dates.value?.[1],
    plan_nos: planNo.value.trim() ? [planNo.value.trim()] : [], product: product.value.trim(),
    worker: workerReport.value ? worker.value.trim() : '',
    process: ['grinding_workers', 'outsource'].includes(reportType.value) ? process.value.trim() : '',
    vendor: reportType.value === 'outsource' ? vendor.value.trim() : '' }
}
async function load() {
  request?.abort(); const current = ++revision; const controller = new AbortController(); request = controller
  loading.value = true; error.value = ''
  try {
    const data = await queryDepartmentReport(props.departmentCode, applied.value!, page.value, controller.signal)
    if (!active || current !== revision) return
    if (page.value > 1 && !data.data.length && data.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(data.total / 50)); await load(); return
    }
    result.value = data
  } catch (cause) {
    if (active && current === revision && !controller.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '报表加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
function validDates() {
  if (dates.value && dates.value[0] > dates.value[1]) { error.value = '开始日期不能晚于结束日期'; return false }
  return true
}
function search() { if (!validDates()) return; applied.value = filters(); page.value = 1; result.value = undefined; void load() }
function reset() { dates.value = monthDates(); planNo.value = ''; product.value = ''; worker.value = ''; process.value = ''; vendor.value = ''; search() }
async function download() {
  if (exporting.value || loading.value || dirty.value || !applied.value || !validDates()) return
  const selected = applied.value, code = props.departmentCode, departmentName = result.value?.department || props.departmentCode, title = types.value.find(item => item.value === selected.report_type)!.label
  exporting.value = true; error.value = ''; const controller = new AbortController(); exportRequest = controller
  try {
    const blob = await exportDepartmentReport(code, selected, controller.signal)
    if (!active || controller.signal.aborted) return
    const url = URL.createObjectURL(blob), link = document.createElement('a')
    link.href = url; link.download = `${departmentName}-${title}.xlsx`; document.body.append(link)
    try { link.click() } finally { link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000) }
  } catch (cause) { if (active && !controller.signal.aborted) error.value = getApiErrorDetail(cause)?.message || (cause instanceof Error ? cause.message : '导出失败') }
  finally { if (active && exportRequest === controller) exporting.value = false }
}
watch(() => props.departmentCode, () => { exportRequest?.abort(); exporting.value = false; reportType.value = types.value[0]!.value; reset() })
watch(reportType, () => { worker.value = ''; process.value = ''; vendor.value = ''; search() })
onMounted(search)
onBeforeUnmount(() => { active = false; request?.abort(); exportRequest?.abort(); revision += 1 })
</script>

<template>
  <main class="department-reports">
    <PageHeader section-name="生产报表" :page-title="result ? `${result.department}报表` : '部门报表'" />
      <ElTabs class="report-tabs" v-model="reportType"><ElTabPane v-for="item in types" :key="item.value" :label="item.label" :name="item.value" :disabled="exporting" /></ElTabs>
    <DataTableCard class="report-card">
<template #title>{{ result?.title || types.find(item => item.value === reportType)?.label }}</template>
<template #actions><ElButton :loading="exporting" :disabled="loading || dirty || !result || !!error" @click="download">导出XLSX</ElButton></template>
<template #summary><span v-if="result && !error" class="result-count">{{ result.total }} 条记录</span></template>
<template #before-filters>

      <LoadErrorAlert :message="error" :loading="loading" @retry="search" />
      </template>
<template #filters><SearchFilters :disabled="exporting" @submit.prevent="search">
        <ElFormItem><ElInput aria-label="计划号" v-model="planNo" placeholder="计划号" clearable maxlength="200" /></ElFormItem>
        <ElFormItem><ElInput aria-label="产品" v-model="product" placeholder="产品 / 配件" clearable maxlength="100" /></ElFormItem>
        <ElFormItem><ElDatePicker :aria-label="dateLabel" v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" clearable /></ElFormItem>
        <ElFormItem v-if="workerReport" ><ElInput aria-label="工人" v-model="worker" clearable maxlength="100" placeholder="工人" /></ElFormItem>
        <ElFormItem v-if="reportType === 'grinding_workers'" ><ElInput aria-label="原计件工艺" v-model="process" clearable maxlength="100" placeholder="原计件工艺" /></ElFormItem>
        <ElFormItem v-if="reportType === 'outsource'" ><ElSelect aria-label="工艺" v-model="process" clearable placeholder="工艺"><ElOption label="蚀字" value="蚀字" /><ElOption label="电镀" value="电镀" /></ElSelect></ElFormItem>
        <ElFormItem v-if="reportType === 'outsource'" ><ElInput aria-label="加工厂商" v-model="vendor" clearable maxlength="100" placeholder="加工厂商" /></ElFormItem>
        <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton><ElButton @click="reset">重置</ElButton></ElFormItem>
      </SearchFilters></template>

      <ElTable v-if="result && !error" v-loading="loading" :data="result.data" empty-text="筛选范围内暂无记录" stripe>
          <ElTableColumn v-for="column in result.columns" :key="column.key" :prop="column.key" :label="column.label" :min-width="column.numeric ? 110 : 165" :align="column.numeric ? 'right' : 'left'" :class-name="column.numeric ? 'report-number' : undefined">
            <template #default="{ row }">{{ row[column.key] ?? '—' }}</template>
          </ElTableColumn>
        </ElTable>
      <ElPagination v-if="result && !error" v-model:current-page="page" :page-size="50" :total="result.total" layout="prev, pager, next, total" @current-change="load" />

</DataTableCard>
  </main>
</template>

<style scoped>
.department-reports { min-width: 0; padding: 32px; display: grid; gap: 20px; }
.report-tabs :deep(.el-tabs__header) { margin: 0; padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.report-tabs :deep(.el-tabs__item) { height: 56px; }
.report-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }

.result-count { color: var(--erp-text-secondary); font-size: 13px; }
:deep(.report-number) { font-weight: 600; font-variant-numeric: tabular-nums; }.el-pagination { margin-top: 20px; max-width: 100%; overflow-x: auto; }
@media (max-width: 760px) { .department-reports { padding: 24px 16px; } }
</style>
