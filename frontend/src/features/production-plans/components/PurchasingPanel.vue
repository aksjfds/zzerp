<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import DepartmentLedgerPanel from './DepartmentLedgerPanel.vue'
import { createPurchase, queryPurchaseWorkOrders, receivePurchase, type PurchaseRecord, type PurchaseWorkOrder } from '../api/purchasing'
import type { DialogInstance } from 'element-plus'

const modalDialog = ref<DialogInstance>()

const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const canPurchase = computed(() => auth.hasPermission('purchase:create'))
const canReceive = computed(() => auth.hasPermission('purchase:receive'))
const rows = ref<PurchaseWorkOrder[]>([]), page = ref(1), total = ref(0), loading = ref(false), error = ref('')
type PurchaseRow = {
  rowKey: string
  order: PurchaseWorkOrder
  record?: PurchaseRecord
  children?: PurchaseRow[]
}
const tableRows = computed<PurchaseRow[]>(() => rows.value.map(order => ({
  rowKey: `order:${order.id}`,
  order,
  children: order.purchases.map(record => ({ rowKey: `purchase:${record.id}`, order, record })),
})))
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date())
const expanded = ref<string[]>([])
const selected = ref<PurchaseWorkOrder>(), purchase = ref<PurchaseRecord>(), ledgerOrder = ref<PurchaseWorkOrder>()
const quantity = ref<number>(), note = ref(''), saving = ref(false), saveError = ref('')
const vendor = ref(''), purchaseNo = ref('')
let active = true, revision = 0
defineExpose({ refresh: () => load() })
let pending: { signature: string; requestId: string } | undefined
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await queryPurchaseWorkOrders(page.value)
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === revision) { error.value = getApiErrorDetail(cause)?.message || '采购工单加载失败' } }
  finally { if (active && current === revision) loading.value = false }
}
function open(row: PurchaseWorkOrder, record?: PurchaseRecord) {
  if (!(record ? canReceive.value : canPurchase.value) || (row.plan_status !== 'confirmed' && !(record && row.plan_status === 'completed'))
    || record?.remaining_quantity === '0') return
  selected.value = row; purchase.value = record; quantity.value = undefined; note.value = ''; saveError.value = ''; pending = undefined
  vendor.value = ''; purchaseNo.value = ''
}
function expandChanged(row: PurchaseRow, isExpanded: boolean) {
  expanded.value = isExpanded ? [...new Set([...expanded.value, row.rowKey])]
    : expanded.value.filter(key => key !== row.rowKey)
}
function close() { if (!saving.value) { selected.value = undefined; purchase.value = undefined } }
function visibilityChanged(value: boolean) { if (!value) close() }
async function changed() { emit('changed'); await load() }
async function save() {
  if (!selected.value || !(purchase.value ? canReceive.value : canPurchase.value) || saving.value) return
  if (!Number.isSafeInteger(quantity.value) || !quantity.value || quantity.value < 1) { saveError.value = '请输入正整数数量'; return }
  if (purchase.value && quantity.value > Number(purchase.value.remaining_quantity)) {
    saveError.value = '本次到货不能超过剩余数量'
    return
  }
  if (!purchase.value && (!vendor.value.trim() || !purchaseNo.value.trim())) {
    saveError.value = '请填写厂商和采购编号'
    return
  }
  const common = { quantity: quantity.value, note: note.value.trim() }
  const details = { vendor: vendor.value.trim(), purchase_no: purchaseNo.value.trim() }
  const value = purchase.value ? common : { ...common, ...details }
  const signature = JSON.stringify({ ...value, order: selected.value.id, purchase: purchase.value?.id })
  if (!pending || pending.signature !== signature) pending = { signature, requestId: crypto.randomUUID() }
  const input = { ...common, request_id: pending.requestId }
  saving.value = true; saveError.value = ''
  try {
    if (purchase.value) await receivePurchase(purchase.value.id, input)
    else await createPurchase(selected.value.id, { ...input, ...details })
    if (!active) return
    if (!purchase.value) expanded.value = [...new Set([...expanded.value, `order:${selected.value.id}`])]
    selected.value = undefined; purchase.value = undefined; await changed()
  } catch (cause) { if (active) saveError.value = getApiErrorDetail(cause)?.message || '采购登记失败' }
  finally { if (active) saving.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>

<template>
  <DataTableCard class="purchasing-panel">
    <template #title>外购件采购</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ResizableTable width-key="warehouse.purchasing" v-loading="loading" :data="tableRows" row-key="rowKey" :expand-row-keys="expanded"
      stripe empty-text="暂无外购节点工单" @expand-change="expandChanged">
      <ElTableColumn class-name="data-reference" label="计划号" width="160">
        <template #default="{ row }">{{ row.record ? '' : row.order.plan_no }}</template>
      </ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label"
        :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row }">
          <template v-if="row.record">
            <template v-if="field.key === 'factoryCode'">厂商{{ row.record.vendor }}</template>
            <template v-else-if="field.key === 'name'">采购编号{{ row.record.purchase_no }}</template>
          </template>
          <template v-else>
            {{ materialIdentity(row.order)[field.key] }}
            <span v-if="field.key === 'name' && row.order.department_occurrence > 1"> · 第{{ row.order.department_occurrence }}次</span>
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="上游/下游" min-width="220">
        <template #default="{ row }">
          <span v-if="row.record">采购{{ row.record.quantity }}</span>
          <span v-else>{{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="已到料/计划数" width="150">
        <template #default="{ row }">
          <strong v-if="row.record" class="received-count">已到{{ row.record.received_quantity }}</strong>
          <span v-else>
            <strong class="received-count">{{ row.order.received_quantity }}</strong>
            <span class="count-divider"> / </span>
            <strong class="plan-count">{{ row.order.plan_quantity }}</strong>
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="交料日期" width="120">
        <template #default="{ row }">
          <template v-if="!row.record">
            <ElTag v-if="row.order.is_frozen" type="danger" size="small">冻结</ElTag>
            <ElTag v-else-if="!row.order.scheduled_date" type="warning" size="small">未安排</ElTag>
            <template v-else>
              {{ row.order.scheduled_date }}
              <ElTag v-if="row.order.scheduled_date < today && BigInt(row.order.received_quantity) < BigInt(row.order.plan_quantity)"
                type="danger" size="small">逾期</ElTag>
            </template>
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="150">
        <template #default="{ row }">
          <template v-if="row.record">
            <ElButton v-if="canReceive" link type="primary"
              :disabled="row.record.remaining_quantity === '0' || !['confirmed', 'completed'].includes(row.order.plan_status)"
              @click="open(row.order, row.record)">{{ row.record.remaining_quantity === '0' ? '已到齐' : '登记到货' }}</ElButton>
          </template>
          <template v-else>
            <ElButton v-if="canPurchase" link type="primary" :disabled="row.order.plan_status !== 'confirmed'" @click="open(row.order)">采购</ElButton>
            <ElButton v-if="auth.hasPermission('ledger:view')" link type="primary" @click="ledgerOrder = row.order">流水</ElButton>
          </template>
        </template>
      </ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />

    <ElDialog ref="modalDialog" :model-value="!!selected" :title="purchase ? '登记到货' : '采购'" width="min(480px, 94vw)" align-center
      :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @update:model-value="visibilityChanged">
      <template v-if="selected">
        <div class="purchase-context">
          <strong>{{ selected.factory_code }} · {{ selected.product_name }}</strong>
          <div>{{ selected.part_no }} · {{ selected.part_name }}</div>
          <div>{{ selected.plan_no }}</div>
          <template v-if="purchase">
            <div>{{ purchase.vendor }} · {{ purchase.purchase_no }}</div>
            <div>采购 {{ purchase.quantity }} · 已到 {{ purchase.received_quantity }} · 待到 {{ purchase.remaining_quantity }}</div>
          </template>
        </div>
        <ElForm label-position="top" :disabled="saving" @submit.prevent="save">
          <template v-if="!purchase">
            <ElFormItem label="厂商" required><ElInput v-model="vendor" maxlength="100" /></ElFormItem>
            <ElFormItem label="采购编号" required><ElInput v-model="purchaseNo" maxlength="100" /></ElFormItem>
          </template>
          <ElFormItem :label="purchase ? '本次到料数量' : '采购数量'" required>
            <ElInputNumber v-model="quantity" :min="1" :max="purchase ? Number(purchase.remaining_quantity) : Number.MAX_SAFE_INTEGER"
              :precision="0" />
          </ElFormItem>
          <ElFormItem label="备注"><ElInput v-model="note" type="textarea" :rows="3" maxlength="1000" /></ElFormItem>
        </ElForm>
        <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" show-icon />
      </template>
      <template #footer>
        <ElButton :disabled="saving" @click="modalDialog?.handleClose()">取消</ElButton>
        <ElButton type="primary" :loading="saving" @click="save">{{ purchase ? '登记到货' : '确认采购' }}</ElButton>
      </template>
    </ElDialog>
    <ElDialog v-if="ledgerOrder" :model-value="true" title="工单流水" width="min(1100px, 96vw)" align-center @closed="ledgerOrder = undefined">
      <DepartmentLedgerPanel department-code="warehouse" :work-order-id="ledgerOrder.id" readonly />
    </ElDialog>
  </DataTableCard>
</template>

<style scoped>
.purchase-context { display: grid; gap: 8px; margin-bottom: 20px; overflow-wrap: anywhere; }
.received-count { color: var(--erp-success-strong); font-size: 17px; }
.plan-count { color: var(--erp-primary); font-size: 17px; }
.count-divider { color: var(--erp-text-muted); }
</style>
