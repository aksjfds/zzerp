<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void search() })
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import { DEPARTMENT_REPORT_PREFIXES } from '@/permission/constants'
import PageHeader from '@/shared/layout/PageHeader.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { exportDepartmentReport, queryDepartmentReport, type DepartmentReportFilters, type DepartmentReportPage, type DepartmentReportType } from '../api/department-reports'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const reportPermission = (type: DepartmentReportType, action: 'view' | 'export') => `${DEPARTMENT_REPORT_PREFIXES[type]}:${action}`
const props = defineProps<{ departmentCode: string }>()
const availableTypes = computed<{ value: DepartmentReportType; label: string; date: string }[]>(() => {
  if (props.departmentCode === 'outsource') return [{ value: 'outsource', label: '委外加工表', date: '外发日期' }]
  const values: { value: DepartmentReportType; label: string; date: string }[] = [{ value: 'issues', label: '出料报表', date: '出料日期' }]
  if (props.departmentCode === 'grinding') values.push({ value: 'grinding_workers', label: '磨房工人质检表', date: '原始交接日期' })
  if (props.departmentCode === 'qc') values.push({ value: 'qc_workers', label: 'QC工人工作表', date: '派工日期' })
  return values
})
const types = computed(() => availableTypes.value.filter(item =>
  auth.hasPermission([reportPermission(item.value, 'view'), reportPermission(item.value, 'export')])))
const preferredType = ref<DepartmentReportType>()
const selectedType = computed(() => types.value.find(item => item.value === preferredType.value) ?? types.value[0])
const reportType = computed({
  get: () => selectedType.value?.value,
  set: (type) => { preferredType.value = type },
})
const canPreview = computed(() => !!selectedType.value && auth.hasPermission(reportPermission(selectedType.value.value, 'view')))
const canExport = computed(() => !!selectedType.value && auth.hasPermission(reportPermission(selectedType.value.value, 'export')))
const planNo = ref('')
const result = ref<DepartmentReportPage>(), page = ref(1), loading = ref(false), exporting = ref(false), error = ref('')
let active = true, revision = 0, request: AbortController | undefined, exportRequest: AbortController | undefined
function filters(type: DepartmentReportType): DepartmentReportFilters {
  return { report_type: type, plan_nos: [], product: '', worker: '', process: '', vendor: '',
    table_filters: { search: planNo.value.trim(), ...timeQuery.value } }
}
async function load() {
  request?.abort()
  const current = ++revision
  const type = selectedType.value?.value
  error.value = ''
  if (!type || !canPreview.value) {
    result.value = undefined
    loading.value = false
    return
  }
  const controller = new AbortController()
  request = controller
  loading.value = true
  try {
    const data = await queryDepartmentReport(props.departmentCode, { ...filters(type), table_filters: {} }, page.value, controller.signal)
    if (!active || current !== revision) return
    if (page.value > 1 && !data.data.length) {
      page.value = 1; await load(); return
    }
    loadedReport.value = type; loadedDepartment.value = props.departmentCode; result.value = data
  } catch (cause) {
    if (active && current === revision && !controller.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '报表加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
function search() { page.value = 1; void load() }
function reset() { planNo.value = ''; search() }
async function download() {
  const type = selectedType.value
  if (!type || exporting.value || loading.value || !canExport.value) return
  const selected = filters(type.value)
  const code = props.departmentCode
  const filename = hasCurrentReport.value ? `${result.value?.department}-${type.label}.xlsx` : `${type.label}.xlsx`
  exporting.value = true; error.value = ''; const controller = new AbortController(); exportRequest = controller
  try {
    const blob = await exportDepartmentReport(code, selected, controller.signal)
    if (!active || controller.signal.aborted) return
    const url = URL.createObjectURL(blob), link = document.createElement('a')
    link.href = url; link.download = filename; document.body.append(link)
    try { link.click() } finally { link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000) }
  } catch (cause) { if (active && !controller.signal.aborted) error.value = getApiErrorDetail(cause)?.message || (cause instanceof Error ? cause.message : '导出失败') }
  finally { if (active && exportRequest === controller) exporting.value = false }
}
watch([() => props.departmentCode, reportType, canPreview], ([department], [previousDepartment]) => {
  if (department !== previousDepartment) {
    exportRequest?.abort()
    exporting.value = false
    planNo.value = ''
  }
  timeQuery.value = {}
  search()
})
onMounted(search)
onBeforeUnmount(() => { active = false; request?.abort(); exportRequest?.abort(); revision += 1 })

const loadedReport = ref<string>(), loadedDepartment = ref<string>()
const hasCurrentReport = computed(() => canPreview.value && !!result.value
  && loadedReport.value === reportType.value && loadedDepartment.value === props.departmentCode)
const localRows = localComputed(() => localFilter(result.value?.data || [], planNo.value, ['plan_no', 'product', 'material', 'material_no', 'worker', 'process', 'vendor'], () => hasCurrentReport.value))
const detailColumns = computed(() => result.value?.columns.filter(column => !['product', 'material', 'version_value'].includes(column.key)) || [])
function reportIdentity(row: DepartmentReportPage['data'][number]) {
  return { product: row.product || '', material: row.material || '', material_no: row.material_no || '', version_value: row.version_value || '', is_finished: row.identity_finished === '1' }
}
</script>

<template>
  <main class="department-reports">
    <PageHeader section-name="生产报表" :page-title="result ? `${result.department}报表` : '部门报表'" />
      <ElTabs class="report-tabs" v-model="reportType"><ElTabPane v-for="item in types" :key="item.value" :label="item.label" :name="item.value" :disabled="exporting" /></ElTabs>
    <DataTableCard v-if="selectedType" class="report-card" v-model:search="planNo" :search-placeholder="reportType === 'outsource' ? '计划号 / 产品 / 配件 / 工艺 / 厂商' : reportType === 'grinding_workers' ? '计划号 / 产品 / 配件 / 工人 / 工艺' : reportType === 'qc_workers' ? '计划号 / 产品 / 配件 / 工人' : '计划号 / 产品 / 配件'" @search="search" @reset-search="reset" :search-disabled="exporting" :search-loading="loading">
<template #title>{{ (hasCurrentReport ? result?.title : '') || selectedType.label }}</template>
<template #actions><ElButton v-if="canPreview" :loading="loading" @click="search">刷新</ElButton><ElButton v-if="canExport" :loading="exporting" :disabled="loading" @click="download">导出XLSX</ElButton></template>
<template #summary><span v-if="result && hasCurrentReport" class="result-count">{{ localRows.length }} 条记录</span></template>
<template #before-filters>

      <LoadErrorAlert :message="error" :loading="loading || exporting" @retry="canPreview ? search() : download()" />
      </template>


      <ResizableTable :width-key="`reports.${departmentCode}.${reportType}`" @sort-change="onTimeSort" v-if="result && hasCurrentReport" v-loading="loading" :data="localRows" empty-text="筛选范围内暂无记录" stripe>
          <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(reportIdentity(materialRow))[field.key] }}
        </template>
      </ElTableColumn>
          <ElTableColumn v-for="column in detailColumns" :key="column.key" :prop="column.key" :sortable="/(?:_at|^time$)/.test(column.key) ? true : false" :label="column.label" :width="column.numeric ? 116 : /(?:_at|^time$)/.test(column.key) ? 160 : undefined" :min-width="column.numeric ? undefined : 165" :class-name="column.numeric ? 'report-number' : undefined">
            <template #default="{ row }">{{ row[column.key] ?? '—' }}</template>
          </ElTableColumn>
        </ResizableTable>
      <ElPagination v-if="result && hasCurrentReport" v-model:current-page="page" :page-count="page + Number(result.has_more)" @current-change="load" layout="prev, next" />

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
