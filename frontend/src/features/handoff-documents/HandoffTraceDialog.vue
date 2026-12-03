<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorDetail } from '@/api/request'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { printElement } from '@/shared/printing/printElement'
import { querySalesDocuments, queryTrace, type TraceDocument } from './api'
import SalesHandoffSheet from './SalesHandoffSheet.vue'
const props = defineProps<{ number?: string; orderId?: number; productId?: number }>()
const emit = defineEmits<{ close: [] }>()
const rows = ref<TraceDocument[]>([]), selected = ref<TraceDocument>(), page = ref(1), total = ref(0)
const loading = ref(false), error = ref('')
const auth = useAuthStore()
const salesSheet = ref<HTMLElement>(), printing = ref(false)
let active = true, revision = 0
const statuses: Record<string, string> = { pending: '待确认', confirmed: '待接收', received: '已完成', cancelled: '已取消', revoked: '已撤回' }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    if (props.number) { const row = await queryTrace(props.number); if (active && current === revision) selected.value = row }
    else if (props.orderId && props.productId) {
      const result = await querySalesDocuments(props.orderId, props.productId, page.value, timeQuery.value)
      if (active && current === revision) { rows.value = result.data; total.value = result.total }
    }
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '单据加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function printSales() {
  const record = selected.value
  if (!auth.hasPermission('document:print') || !salesSheet.value || record?.kind !== 'sales' || printing.value) return
  printing.value = true
  try { await printElement(salesSheet.value, `物料交接单 - 销售出库-${record.ticket_no}`) }
  catch (cause) { if (active) ElMessage.error(cause instanceof Error ? cause.message : '打印失败，请重试') }
  finally { if (active) printing.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision++ })
</script>
<template>
  <ElDialog :model-value="true" :title="number ? '关联交接单' : '已出库销售票'" width="min(900px, 94vw)" align-center
    :show-close="!printing" :close-on-click-modal="!printing" :close-on-press-escape="!printing" @closed="emit('close')">
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <DataTableCard v-if="!number" embedded>
      <ResizableTable width-key="handoffs.trace" @sort-change="onTimeSort" :data="rows" v-loading="loading" row-key="id">
        <ElTableColumn label="单号" width="180"><template #default="{ row }"><ElButton link type="primary" @click="selected = row">{{ row.ticket_no }}</ElButton></template></ElTableColumn>
        <ElTableColumn prop="order_no" label="订单号" width="160" />
        <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>
        <ElTableColumn prop="quantity" label="已出库" width="100" />
        <ElTableColumn sortable prop="issued_at" label="出库时间" width="160"><template #default="{ row }">{{ formatBusinessDateTime(row.issued_at) }}</template></ElTableColumn>
      </ResizableTable>
      <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
    </DataTableCard>
    <div v-if="selected?.kind === 'sales'" ref="salesSheet" class="trace-details"><SalesHandoffSheet :record="selected" /></div>
    <ElDescriptions v-else-if="selected" :title="selected.ticket_no" :column="1" border class="trace-details" v-loading="loading">
      <ElDescriptionsItem label="状态">{{ statuses[selected.status] || selected.status }}</ElDescriptionsItem>
      <ElDescriptionsItem label="订单号 / 计划号">{{ selected.order_no || selected.plan_no }}</ElDescriptionsItem>
      <ElDescriptionsItem label="产品">{{ selected.factory_code }} · {{ selected.product_name }} · {{ selected.version_value || '—' }}</ElDescriptionsItem>
      <ElDescriptionsItem label="配件">{{ selected.material_name }}</ElDescriptionsItem>
      <ElDescriptionsItem label="交接">{{ selected.source_department }} → {{ selected.target_department }}</ElDescriptionsItem>
      <ElDescriptionsItem label="交出 / 实收">{{ selected.quantity }} / {{ selected.receipt_quantity ?? '—' }}</ElDescriptionsItem>
      <ElDescriptionsItem label="交出">{{ selected.issued_actor }} · {{ formatBusinessDateTime(selected.issued_at) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="接收">{{ selected.receipt_actor || '—' }} · {{ formatBusinessDateTime(selected.receipt_at) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="交出备注">{{ selected.issue_note || '—' }}</ElDescriptionsItem>
      <ElDescriptionsItem label="接收备注">{{ selected.receipt_note || '—' }}</ElDescriptionsItem>
    </ElDescriptions>
    <template v-if="selected?.kind === 'sales' && auth.hasPermission('document:print')" #footer><ElButton type="primary" :loading="printing" @click="printSales">打印</ElButton></template>
  </ElDialog>
</template>
<style scoped>
.trace-details { margin-top: 20px; overflow-wrap: anywhere; }
</style>
