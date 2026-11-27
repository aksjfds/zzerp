<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import type { MaterialHistoryFilters } from '../api/plans'
import QcReworkDialog from './QcReworkDialog.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import DepartmentMovementDialog from './DepartmentMovementDialog.vue'
import HandoffReceiptDialog from './HandoffReceiptDialog.vue'
import ProductionDocumentPrintDialog from './ProductionDocumentPrintDialog.vue'
import { actOnHandoff, queryHandoffFeed, type HandoffFeedEntry } from '../api/handoffs'
import { queryDepartmentWorkOrders, type HandoffTicket, type DepartmentWorkOrder } from '../api/plans'
const props = defineProps<{ departmentCode?: string; history?: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const rows = ref<HandoffFeedEntry[]>([]), total = ref(0), page = ref(1)
const loading = ref(false), error = ref('')
const busy = ref(false)
function refresh() { void load() }
function canConfirm(row: HandoffTicket) {
  return !props.history && canRegisterReceipt.value && auth.user?.department_code === row.department_code
}
async function act(row: HandoffTicket, action: 'confirm' | 'cancel') {
  if (busy.value || !canConfirm(row)) return
  busy.value = true
  error.value = ''
  try {
    await actOnHandoff(row, action)
    if (!active) return
    ElMessage.success(action === 'confirm' ? '出料已确认' : '交接票已取消')
    changed()
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '票据操作失败，请刷新后重试' }
  finally { busy.value = false }
}
const ticket = ref<HandoffTicket>(), order = ref<DepartmentWorkOrder>()
const opening = ref(false)
const frozenTicket = ref<HandoffTicket>()
const reworkTicket = ref<HandoffTicket>()
const printTicket = ref<HandoffTicket>()
function rowKey(row: HandoffTicket) { return row.id }
function ticketType(row: HandoffTicket) {
  if (row.kind === 'sales') return '销售出库'
  if (row.kind === 'component') return '配件转仓'
  if (row.kind === 'frozen') return '冻结转仓'
  if (row.kind === 'scrap') return '报废入仓'
  if (row.kind === 'rework') return '返修交接'
  if (row.kind === 'return') return '返修回交'
  if (row.is_finished) return '成品入仓'
  if (row.kind === 'warehouse') return '仓库出料'
  if (row.kind === 'terminal') return '终端出料'
  if (row.document_type === 'piecework') return '磨房计件'
  return '普通交接'
}
function readonlyLabel(row: HandoffFeedEntry) {
  if (row.kind === 'sales' && row.status === 'received') return '已出库'
  if (row.kind === 'terminal' && row.status === 'received') return '已出料'
  return { pending: '待确认', confirmed: '待接收', received: '已接收', cancelled: '已取消', revoked: '已撤回' }[row.status]
}
function actionLabel(row: HandoffTicket) {
  return { none: '—', receive: '登记到料', inspect: '质检', rework_receive: '接收返修', rework_return: '回交QC', outsource: '外发', confirm: '确认出料', frozen_receive: '登记到料', qc_receive: '登记到料', cleanup_receive: '登记到料' }[row.action]
}
const canRegisterReceipt = computed(() => Boolean(auth.user?.department_code)
  && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE))
function hasReceiptAction(row: HandoffTicket) {
  return row.action !== 'none' && row.action !== 'outsource'
    && !(row.action === 'rework_return' && auth.user?.department_code === 'outsource')
}
function canReceive(row: HandoffTicket) {
  return !props.history && canRegisterReceipt.value && hasReceiptAction(row)
    && ['confirmed', 'completed'].includes(row.plan_status)
}
const planNo = ref(''), product = ref(''), dates = ref<[string, string]>()
const appliedFilters = ref<MaterialHistoryFilters>({})
function search() {
  if (dates.value && dates.value[0] > dates.value[1]) { error.value = '开始日期不能晚于结束日期'; return }
  appliedFilters.value = { plan_no: planNo.value.trim(), product: product.value.trim(), date_from: dates.value?.[0], date_to: dates.value?.[1] }
  page.value = 1; void load()
}
function resetSearch() { planNo.value = ''; product.value = ''; dates.value = undefined; search() }
let active = true, revision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''; rows.value = []
  try {
    const result = await queryHandoffFeed(page.value, !!props.history, props.departmentCode, appliedFilters.value)
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value-1)*50) { page.value = Math.max(1,Math.ceil(result.total/50)); await load(); return }
    rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '交接票加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function handleTicket(row: HandoffTicket) {
  if (opening.value || !canReceive(row)) return
  if ((row.action === 'frozen_receive' || row.action === 'qc_receive' || row.action === 'cleanup_receive')) { frozenTicket.value = row; return }
  if (row.kind === 'rework') reworkTicket.value = row
  else await receive(row)
}
async function receive(row: HandoffTicket) {
  if (opening.value || !canReceive(row) || row.target_work_order_id === null) return
  opening.value = true; error.value = ''
  try {
    const result = await queryDepartmentWorkOrders({ page: 1, work_order_id: row.target_work_order_id, department_code: row.is_finished ? 'finished' : props.departmentCode })
    if (!active) return
    if (!result.data[0]) throw new Error('目标工单不可访问')
    order.value = result.data[0]; ticket.value = row
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '目标工单不可访问，请刷新后重试' }
  finally { if (active) opening.value = false }
}
function changed() { reworkTicket.value = undefined; emit('changed') }
defineExpose({ refresh })
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>
<template>
  <DataTableCard class="ticket-panel">
<template #title>{{ history ? '交接票历史' : '物料交接' }}</template>
<template #actions><ElButton :loading="loading" @click="refresh">刷新</ElButton></template>
<template #before-filters>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    </template>
<template #filters><SearchFilters v-if="history" @submit.prevent="search">
      <ElFormItem><ElInput v-model="planNo" aria-label="订单号 / 计划号" placeholder="订单号 / 计划号" clearable maxlength="200" /></ElFormItem>
      <ElFormItem><ElInput v-model="product" aria-label="产品" placeholder="产品 / 配件" clearable maxlength="200" /></ElFormItem>
      <ElFormItem><ElDatePicker v-model="dates" aria-label="交接票创建日期" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" clearable /></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton><ElButton @click="resetSearch">重置</ElButton></ElFormItem>
    </SearchFilters></template>

    <ElTable v-if="!error" v-loading="loading || busy" :data="rows" :row-key="rowKey" empty-text="暂无符合条件的交接票">
      <ElTableColumn label="类型" min-width="110"><template #default="{ row }"><ElTag effect="light">{{ ticketType(row) }}</ElTag></template></ElTableColumn>
      <ElTableColumn label="交接" min-width="190"><template #default="{ row }">
        <ElTooltip trigger="click" placement="top" effect="light" :hide-after="0">
          <template #content><div class="ticket-details"><strong>单号：{{ row.ticket_no }}</strong><span>状态：{{ readonlyLabel(row) }}</span>
            <div class="receipt-side"><strong>{{ row.source_department }} · {{ row.status === 'pending' ? '拟交' : '交出' }} {{ row.quantity }}</strong>
              <span>{{ row.status === 'pending' ? '创建人' : '交出人' }}：{{ row.issued_actor }}</span><span>交出时间：{{ formatBusinessDateTime(row.issued_at) }}</span><span class="ticket-note">交出备注：{{ row.issue_note || '—' }}</span>
            </div>
            <div v-if="row.receipt_applicable" class="receipt-side"><strong>{{ row.target_department }} · {{ row.receipt_quantity === null ? '待接收' : `实收 ${row.receipt_quantity}` }}</strong>
              <span>接收人：{{ row.receipt_actor || '—' }}</span><span>接收时间：{{ formatBusinessDateTime(row.receipt_at) }}</span><span class="ticket-note">接收备注：{{ row.receipt_note || '—' }}</span>
            </div>
            <strong v-if="row.difference_quantity !== null" :class="row.difference_quantity ? 'receipt-difference' : 'receipt-matched'">{{ row.difference_quantity > 0 ? `少收 ${row.difference_quantity}` : row.difference_quantity < 0 ? `多收 ${-row.difference_quantity}` : '数量一致' }}</strong>
          </div></template>
          <ElButton link type="primary" :aria-label="`查看交接单 ${row.ticket_no}`">{{ row.source_department }} → {{ row.target_department }}</ElButton>
        </ElTooltip>
      </template></ElTableColumn>
      <ElTableColumn class-name="data-reference" label="订单号 / 计划号" min-width="150"><template #default="{ row }">{{ row.order_no || row.plan_no }}</template></ElTableColumn>
      <ElTableColumn class-name="data-primary" label="产品" min-width="180"><template #default="{ row }">{{ row.factory_code }} · {{ row.product_name }}</template></ElTableColumn>
      <ElTableColumn class-name="data-primary" label="配件" min-width="200"><template #default="{ row }">{{ row.material_name }}</template></ElTableColumn>
      <ElTableColumn class-name="data-metric" label="数量" min-width="130" align="right"><template #default="{ row }">
        <template v-if="history && row.receipt_applicable"><span>{{ row.quantity }}</span><span class="quantity-arrow"> → </span><strong :class="row.difference_quantity ? 'receipt-difference' : 'receipt-matched'">{{ row.receipt_quantity === null ? '待接收' : row.receipt_quantity }}</strong></template>
        <span v-else>{{ row.quantity }}</span>
      </template></ElTableColumn>
      <ElTableColumn class-name="data-secondary" label="时间" min-width="180"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
      <ElTableColumn label="操作" min-width="170"><template #default="{ row }">
        <template v-if="!history">
            <div class="ticket-actions">
          <template v-if="row.status === 'pending' && canConfirm(row)">
            <ElButton link type="primary" :disabled="loading || busy || !['confirmed', 'completed'].includes(row.plan_status)" @click="act(row, 'confirm')">确认出料</ElButton>
            <ElButton link type="danger" :disabled="loading || busy" @click="act(row, 'cancel')">取消</ElButton>
          </template>
          <template v-else-if="row.direction === 'incoming' && canRegisterReceipt">
            <ElButton v-if="hasReceiptAction(row)" link type="primary" :disabled="loading || busy || opening || !canReceive(row)" @click="handleTicket(row)">{{ actionLabel(row) }}</ElButton>
          </template>
          <span v-else>—</span>

            </div>
        </template><ElButton v-else link type="primary" :disabled="loading" @click="printTicket = row">打印</ElButton>
      </template></ElTableColumn>
      <ElTableColumn label="备注" width="85"><template #default="{ row }">
        <ElTooltip v-if="row.issue_note || row.receipt_note" trigger="click" placement="top" effect="light">
          <template #content><div class="ticket-note">交出备注：{{ row.issue_note || '—' }}<br />接收备注：{{ row.receipt_note || '—' }}</div></template>
          <ElButton link type="primary" :aria-label="`查看 ${row.ticket_no} 的备注`">查看备注</ElButton>
        </ElTooltip><span v-else>—</span>
      </template></ElTableColumn>
    </ElTable>
    <HandoffReceiptDialog v-if="frozenTicket" :ticket="frozenTicket" :qc="frozenTicket.action === 'qc_receive'" @close="frozenTicket = undefined" @saved="changed" />
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
    <QcReworkDialog v-if="reworkTicket" :key="`${reworkTicket.id}:${reworkTicket.action}`" :ticket="reworkTicket" @close="reworkTicket = undefined" @saved="changed" />
    <DepartmentMovementDialog v-if="ticket && order" :order="order" direction="receipt" :ticket="ticket" @close="ticket = undefined; order = undefined" @changed="changed" />

    <ProductionDocumentPrintDialog v-if="printTicket" :document="{ kind: 'handoff', record: printTicket }" @close="printTicket = undefined" />
</DataTableCard>
</template>
<style scoped>

p { color: var(--erp-text-secondary); font-size: 14px; }
.ticket-note { max-width: 360px; white-space: pre-wrap; overflow-wrap: anywhere; }
.ticket-details { display: grid; gap: 8px; max-width: 320px; }
.receipt-side { display: grid; gap: 5px; padding-top: 8px; border-top: 1px solid var(--erp-border); }
.receipt-matched { color: var(--erp-success-strong); }
.receipt-difference { color: var(--erp-warning-strong); font-weight: 700; }
.quantity-arrow { color: var(--erp-text-muted); font-weight: 400; }
.ticket-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.el-pagination { margin-top: 14px; }

</style>
