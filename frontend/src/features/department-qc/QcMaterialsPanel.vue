<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { DepartmentMovementDialog } from '@/features/production-plans'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { queryQcMaterials, type QcMaterial, type QcReceipt, type QcAssignment } from './api'
import QcAssignmentDialogs from './QcAssignmentDialogs.vue'
import ScrapBatchDialog from './ScrapBatchDialog.vue'

const props = defineProps<{ scrap?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const canOperate = computed(() => auth.user?.department_code === 'qc' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE))
const table = ref<{ clearSelection: () => void }>()
const rows = ref<QcMaterial[]>([])
const assignments = ref<InstanceType<typeof QcAssignmentDialogs>>()
type TableRow = QcMaterial & { key: string; receipt?: QcReceipt; assignment?: QcAssignment; children?: TableRow[] }
const tableRows = computed<TableRow[]>(() => rows.value.map(row => ({
  ...row, key: `order:${row.order.id}`,
  children: props.scrap ? [] : row.receipts.flatMap(receipt => receipt.assignments.map(assignment => ({
    ...row, receipt, assignment, key: `assignment:${assignment.id}`,
  }))),
})))
const selected = ref<TableRow[]>([])
const issuing = ref<QcMaterial>()
const batch = ref<QcMaterial[]>()
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const planNo = ref(''), appliedPlanNo = ref('')
function search() { appliedPlanNo.value = planNo.value.trim(); page.value = 1; refresh() }
function resetSearch() { planNo.value = ''; search() }
let request: AbortController | undefined
const rowKey = (row: TableRow) => row.key
const canIssue = (row: QcMaterial) => canOperate.value && row.order.can_issue && ['confirmed', 'completed'].includes(row.order.plan_status)
const canSelect = (row: TableRow) => !row.assignment && canIssue(row) && BigInt(row.available_scrap) > 0n

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await queryQcMaterials(page.value, current.signal, props.scrap ? 'scrap' : 'good', '', '', { search: appliedPlanNo.value })
    if (current.signal.aborted) return
    if (!result.data.length && page.value > 1) {
      page.value = Math.max(1, Math.ceil(result.total / 50))
      await load()
      return
    }
    rows.value = result.data
    total.value = result.total
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '在部物料加载失败'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
function refresh() {
  table.value?.clearSelection()
  selected.value = []
  void load()
}
function openBatch() {
  const available = selected.value.filter(canSelect)
  if (!available.length || available.length > 100) {
    ElMessage.warning('请选择 1 至 100 条有报废余量的工单')
    return
  }
  batch.value = [...available]
}
function changed() {
  batch.value = undefined
  refresh()
  emit('changed')
}
defineExpose({ refresh })
onMounted(load)
onBeforeUnmount(() => request?.abort())

const localRows = localComputed(() => localFilter(tableRows.value, planNo.value, ['plan_no', 'factory_code', 'product_name', 'part_name', 'part_no', 'material_name'], () => true))
function qcMaterialIdentity(row: TableRow) { return row.assignment ? undefined : row.order }
</script>

<template>
  <DataTableCard class="qc-materials" v-model:search="planNo" search-placeholder="计划号 / 产品 / 配件" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>{{ scrap ? '报废物料' : '在部物料' }}</template>
<template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton>
<ElButton v-if="scrap && canOperate" type="primary" :disabled="loading || !!error || !selected.length" @click="openBatch">
          批量出料<span v-if="selected.length">（{{ selected.length }}）</span>
        </ElButton></template>



    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ResizableTable :width-key="`qc.materials.${scrap ? 'scrap' : 'good'}`" ref="table" v-loading="loading" :data="localRows" :row-key="rowKey" default-expand-all
      empty-text="暂无在部物料" @selection-change="selected = $event">
      <ElTableColumn v-if="scrap && canOperate" type="selection" width="48" :selectable="canSelect" reserve-selection />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          <template v-if="field.key === 'name'">{{ materialIdentity(qcMaterialIdentity(materialRow)).name }}<span v-if="materialRow.assignment">派工单 QC-{{ String(materialRow.assignment.id).padStart(8, '0') }}</span><span v-else-if="materialRow.order.department_occurrence > 1"> · 第{{ materialRow.order.department_occurrence }}次</span></template>
          <template v-else>{{ materialIdentity(qcMaterialIdentity(materialRow))[field.key] }}</template>
        </template>
      </ElTableColumn>

      <ElTableColumn label="计划号" width="160"><template #default="{ row }">{{ row.assignment ? '' : row.order.plan_no }}</template></ElTableColumn>
      <ElTableColumn label="上下游" min-width="175"><template #default="{ row }"><span v-if="row.assignment">工人{{ row.assignment.worker_name }}</span><span v-else>{{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}</span></template></ElTableColumn>
      <ElTableColumn :label="scrap ? '报废数量' : '在部数量'" min-width="180">
        <template #default="{ row }"><span v-if="row.assignment">领料 {{ row.assignment.quantity }} · {{ row.assignment.inspected ? '已质检' : '待质检' }}</span><span v-else-if="!scrap">未派 {{ row.receipts.reduce((sum: bigint, receipt: QcReceipt) => sum + BigInt(receipt.available_quantity), 0n).toString() }} / 合格 </span><strong v-if="!row.assignment" :class="scrap ? 'scrap' : 'good'">{{ scrap ? row.available_scrap : row.available_good }}</strong></template>
      </ElTableColumn>
      <ElTableColumn v-if="canOperate" label="操作" width="150">
        <template #default="{ row }">
          <template v-if="row.assignment"><ElButton type="primary" link :disabled="loading || row.assignment.inspected || !['confirmed', 'completed'].includes(row.order.plan_status)" @click="assignments?.inspect(row.receipt, row.assignment)">质检</ElButton></template>
          <template v-else>
            <ElButton v-if="!scrap" type="primary" link :disabled="loading || !['confirmed', 'completed'].includes(row.order.plan_status) || !row.receipts.some((receipt: QcReceipt) => receipt.available_quantity > 0)" @click="assignments?.assign(row.receipts)">派工</ElButton>
            <ElButton type="primary" link :disabled="loading || !canIssue(row) || (!scrap && BigInt(row.available_good) <= 0n)" @click="scrap ? batch = [row] : issuing = row">出料</ElButton>
          </template>
        </template>
      </ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="localRows.length" :page-size="50" layout="prev, pager, next, total"  />
    <QcAssignmentDialogs v-if="!scrap" ref="assignments" @changed="changed" />
    <DepartmentMovementDialog v-if="issuing" :order="issuing.order" direction="issue"
      initial-quality-status="good" lock-quality-status @changed="changed" @close="issuing = undefined" />
    <ScrapBatchDialog v-if="batch" :materials="batch" @saved="changed" @close="batch = undefined" />

</DataTableCard>
</template>

<style scoped>

.materials-heading, .materials-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.materials-heading { justify-content: space-between; margin-bottom: 16px; }
h2 { margin: 0; font-size: 20px; }
.materials-actions .el-button { margin: 0; }
.good { color: var(--erp-success-strong); }.scrap { color: var(--erp-danger-strong); }
.el-pagination { margin-top: 16px; }

</style>
