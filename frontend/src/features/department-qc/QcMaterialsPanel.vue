<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { localFilter } from '@/shared/table/localFilter'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { DepartmentLedgerPanel, DepartmentMovementDialog } from '@/features/production-plans'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { queryQcMaterials, type QcMaterial, type QcReceipt } from './api'
import QcAssignmentDialogs from './QcAssignmentDialogs.vue'
import QcAssignmentDetails from './QcAssignmentDetails.vue'
import ScrapBatchDialog from './ScrapBatchDialog.vue'

const props = defineProps<{ scrap?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const canAssign = computed(() => auth.hasPermission('qc:assign'))
const canIssueScrap = computed(() => auth.hasPermission('qc:scrap-issue'))
const canBatchScrap = computed(() => auth.hasPermission('qc:scrap-batch'))
const table = ref<{ clearSelection: () => void }>()
const rows = ref<QcMaterial[]>([])
const assignments = ref<InstanceType<typeof QcAssignmentDialogs>>()
const selected = ref<QcMaterial[]>([])
const issuing = ref<QcMaterial>()
const ledgerOrderId = ref<number>()
const batch = ref<QcMaterial[]>()
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const planNo = ref(''), appliedPlanNo = ref('')
function search() { appliedPlanNo.value = planNo.value.trim(); page.value = 1; refresh() }
function resetSearch() { planNo.value = ''; search() }
let request: AbortController | undefined
type MaterialRow = QcMaterial & { receipt?: QcReceipt }
const rowKey = (row: MaterialRow) => row.receipt ? `receipt:${row.receipt.id}` : `order:${row.order.id}`
const hasAssignments = (row: MaterialRow) => !!row.receipt?.assignments.length
const canProcessPlan = (row: QcMaterial) => ['confirmed', 'completed'].includes(row.order.plan_status)
const canIssue = (row: QcMaterial) => row.order.can_issue && canProcessPlan(row)
const canIssueGood = (row: QcMaterial) => auth.hasPermission(row.order.is_frozen || row.order.plan_status === 'completed' ? 'transfer:create' : 'qc:good-issue') && canIssue(row) && BigInt(row.available_good) > 0n
const canSelect = (row: QcMaterial) => canIssue(row) && BigInt(row.available_scrap) > 0n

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

const localRows = computed(() => localFilter(rows.value, planNo.value, ['plan_no', 'factory_code', 'product_name', 'part_name', 'part_no', 'material_name']))
const tableRows = computed<MaterialRow[]>(() => props.scrap ? localRows.value : localRows.value.flatMap(material =>
  material.receipts.map(receipt => ({ ...material, receipt }))))
</script>

<template>
  <DataTableCard class="qc-materials" v-model:search="planNo" search-placeholder="计划号 / 产品 / 配件" @search="search" @reset-search="resetSearch" :search-loading="loading">
<template #title>{{ scrap ? '报废物料' : '在部物料' }}</template>
    <template #actions>
      <ElButton :loading="loading" @click="refresh">刷新</ElButton>
      <ElButton v-if="scrap && canBatchScrap" type="primary" :disabled="loading || !!error || !selected.length" @click="openBatch">
        批量出料<span v-if="selected.length">（{{ selected.length }}）</span>
      </ElButton>
    </template>



    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ResizableTable :width-key="`qc.materials.${scrap ? 'scrap' : 'good'}`" ref="table" v-loading="loading" :data="tableRows" :row-key="rowKey"
      :row-expandable="hasAssignments" empty-text="暂无在部物料" @selection-change="selected = $event">
      <ElTableColumn v-if="scrap && canBatchScrap" type="selection" width="48" :selectable="canSelect" reserve-selection />
      <ElTableColumn v-if="!scrap" type="expand" width="44">
        <template #default="{ row }">
          <QcAssignmentDetails :receipt="row.receipt" :can-operate="auth.hasPermission(row.receipt.source_kind === 'return' ? 'qc:reinspect' : 'qc:inspect')" :disabled="loading || !canProcessPlan(row)"
            @inspect="assignments?.inspect(row.receipt, $event)" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="计划号" prop="order.plan_no" width="160" />
      <ElTableColumn label="检验类型" prop="order.department_name" width="100" />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row }">
          {{ materialIdentity(row.order)[field.key] }}
          <span v-if="field.key === 'name' && row.order.department_occurrence > 1"> · 第{{ row.order.department_occurrence }}次</span>
        </template>
      </ElTableColumn>

      <ElTableColumn v-if="scrap" label="上下游" min-width="175"><template #default="{ row }">
        {{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}
      </template></ElTableColumn>
      <ElTableColumn v-if="scrap" label="可出报废数量" min-width="180">
        <template #default="{ row }">
          <strong class="scrap">{{ row.available_scrap }}</strong>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!scrap" label="加工工人" min-width="132">
        <template #default="{ row }">
          <span class="processing-worker" :title="row.receipt.handoff_no">
            <span v-if="row.receipt.worker_name">{{ row.receipt.worker_name }}</span>
            <ElTag :type="row.receipt.document_type === 'piecework' ? 'primary' : 'info'" size="small">
              {{ row.receipt.document_type === 'piecework' ? '计件单' : '普通单' }}
            </ElTag>
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="!scrap" label="已派/数量" width="135">
        <template #default="{ row }">{{ row.receipt.quantity - row.receipt.available_quantity }} / {{ row.receipt.quantity }}</template>
      </ElTableColumn>
      <ElTableColumn v-if="!scrap || canIssueScrap || canBatchScrap" label="操作" :width="scrap ? 150 : 180">
        <template #default="{ row }">
          <ElButton v-if="scrap && (canIssueScrap || canBatchScrap)" type="primary" link :disabled="loading || !canSelect(row)" @click="batch = [row]">出料</ElButton>
          <template v-else>
            <ElButton v-if="canAssign" type="primary" link :disabled="loading || !canProcessPlan(row) || row.receipt.available_quantity <= 0"
              @click="assignments?.assign(row.receipt)">派工</ElButton>
            <ElButton v-if="auth.hasPermission(['transfer:create', 'qc:good-issue'])" type="primary" link :disabled="loading || !canIssueGood(row)"
              title="按工单合格余量出料" @click="issuing = row">出料</ElButton>
            <ElButton v-if="auth.hasPermission('ledger:view')" type="primary" link @click="ledgerOrderId = row.order.id">流水</ElButton>
          </template>
        </template>
      </ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next" @current-change="load" />
    <QcAssignmentDialogs v-if="!scrap" ref="assignments" @changed="changed" />
    <ElDialog v-if="ledgerOrderId" :model-value="true" title="工单流水" width="min(1100px, 96vw)" align-center @closed="ledgerOrderId = undefined">
      <DepartmentLedgerPanel department-code="qc" :work-order-id="ledgerOrderId" readonly />
    </ElDialog>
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
.processing-worker { display: inline-flex; align-items: center; gap: 6px; }
.scrap { color: var(--erp-danger-strong); }
.el-pagination { margin-top: 16px; }

</style>
