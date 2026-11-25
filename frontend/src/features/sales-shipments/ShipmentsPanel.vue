<script setup lang="ts">
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { DEPARTMENT_WORK_ORDER_OPERATE, PLAN_PERMISSIONS } from '@/permission/constants'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { handleShipment, queryShipments, type Shipment, type ShipmentStatus } from './api'
import ShipmentRequestDialog from './ShipmentRequestDialog.vue'

const props = defineProps<{ warehouse?: boolean }>()
const emit = defineEmits<{ shipped: [] }>()
const auth = useAuthStore()
const canOperate = computed(() => props.warehouse
  ? auth.user?.department_code === 'warehouse' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)
  : !auth.user?.department_code && auth.hasPermission(PLAN_PERMISSIONS.edit))
const statusLabel = { pending: '待出库', shipped: '已出库', cancelled: '已取消' }
const rows = ref<Shipment[]>([])
const state = ref<ShipmentStatus | ''>(props.warehouse ? 'pending' : '')
const page = ref(1), total = ref(0)
const loading = ref(false), creating = ref(false), error = ref('')
const handling = ref<number>()
let request: AbortController | undefined
let active = true

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await queryShipments(page.value, state.value || undefined, current.signal)
    if (current.signal.aborted) return
    rows.value = result.data
    total.value = result.total
    if (!rows.value.length && page.value > 1) {
      page.value = Math.max(1, Math.ceil(total.value / 30))
      await load()
    }
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '销售出库记录加载失败'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
function filter() { page.value = 1; void load() }
function saved() { creating.value = false; state.value = ''; filter(); ElMessage.success('出库申请已提交') }

async function process(row: Shipment) {
  if (!canOperate.value || handling.value !== undefined || row.status !== 'pending') return
  const action = props.warehouse ? 'confirm' : 'cancel'
  const label = props.warehouse ? '确认出库' : '取消申请'
  handling.value = row.id
  try {
    await ElMessageBox.confirm(`确定${label}出库单 XS-${row.id}？`, label, { type: 'warning' })
    await handleShipment(row.id, action)
    if (!active) return
    ElMessage.success(props.warehouse ? '成品已出库' : '出库申请已取消')
    if (props.warehouse) emit('shipped')
    await load()
  } catch (cause) {
    if (active && cause !== 'cancel' && cause !== 'close') ElMessage.error(getApiErrorDetail(cause)?.message || '操作失败，请重试')
  } finally { handling.value = undefined }
}
defineExpose({ refresh: load })
onMounted(load)
onBeforeUnmount(() => { active = false; request?.abort() })
</script>

<template>
  <section class="shipments">
    <header class="shipment-toolbar">
      <h2 v-if="warehouse">销售出库交接</h2>
      <ElSelect v-model="state" aria-label="出库状态" class="status-filter" @change="filter">
        <ElOption label="全部状态" value="" />
        <ElOption v-for="(label, key) in statusLabel" :key="key" :value="key" :label="label" />
      </ElSelect>
      <div class="shipment-actions">
        <ElButton :loading="loading" @click="load">刷新</ElButton>
        <ElButton v-if="!warehouse && canOperate" type="primary" @click="creating = true">申请出库</ElButton>
      </div>
    </header>
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElTable v-if="!error" v-loading="loading" :data="rows" row-key="id" empty-text="暂无出库申请">
      <ElTableColumn label="单号" min-width="100"><template #default="{ row }">XS-{{ row.id }}</template></ElTableColumn>
      <ElTableColumn label="订单号" prop="order_no" min-width="130" />
      <ElTableColumn label="产品及数量" min-width="230">
        <template #default="{ row }">
          <div v-for="item in row.items" :key="item.product_id" class="shipment-line">
            <span>{{ item.product }} · {{ item.version }}</span><strong>{{ item.quantity }} 件</strong>
            <small v-if="item.lots.length">库存批次 <span v-for="lot in item.lots" :key="lot.lot_id" class="lot-detail">#{{ lot.lot_id }} · {{ lot.quantity }} 件</span></small>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="100"><template #default="{ row }">{{ statusLabel[row.status as ShipmentStatus] }}</template></ElTableColumn>
      <ElTableColumn label="申请" min-width="155"><template #default="{ row }">{{ row.requested_by }}<div>{{ formatBusinessDateTime(row.created_at) }}</div></template></ElTableColumn>
      <ElTableColumn label="处理" min-width="155"><template #default="{ row }">{{ row.handled_by || '—' }}<div>{{ formatBusinessDateTime(row.handled_at) }}</div></template></ElTableColumn>
      <ElTableColumn label="备注" prop="note" min-width="115" show-overflow-tooltip />
      <ElTableColumn v-if="canOperate" label="操作" width="112">
        <template #default="{ row }">
          <ElButton v-if="row.status === 'pending'" link type="primary" :loading="handling === row.id"
            :disabled="handling !== undefined" @click="process(row)">{{ warehouse ? '确认出库' : '取消申请' }}</ElButton>
        </template>
      </ElTableColumn>
    </ElTable>
    <ElPagination v-if="!error" v-model:current-page="page" :page-size="30" :total="total" layout="prev, pager, next, total" @current-change="load" />
    <ShipmentRequestDialog v-if="creating" @close="creating = false" @saved="saved" />
  </section>
</template>

<style scoped>
.shipments { min-width: 0; padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.shipment-toolbar, .shipment-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.shipment-toolbar { margin-bottom: 16px; }
.shipment-actions { margin-left: auto; }
.shipment-actions .el-button { margin: 0; }
h2 { margin: 0; font-size: 20px; }
.status-filter { width: 140px; }
.shipment-line { display: grid; gap: 2px 8px; grid-template-columns: 1fr auto; }
.shipment-line + .shipment-line { margin-top: 6px; }
.shipment-line small { grid-column: 1 / -1; color: var(--erp-text-secondary); }
.lot-detail { display: inline-block; margin-left: 8px; }
.el-pagination { margin-top: 16px; }
@media (max-width: 760px) { .shipments { padding: 16px; } }
</style>
