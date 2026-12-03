<script setup lang="ts">
import ResizableTable from '@/shared/table/ResizableTable.vue'
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { service } from '@/api/request'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatTimeCell } from '@/shared/format/dateTime'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { type HandoffTicket } from '../api/plans'
import ProductionDocumentPrintDialog from './ProductionDocumentPrintDialog.vue'

const props = defineProps<{ departmentCode?: string }>()
const emit = defineEmits<{ close: [] }>()
const rows = ref<HandoffTicket[]>([]), total = ref(0), page = ref(1)
const loading = ref(false), error = ref(''), selected = ref<HandoffTicket>()
let active = true, revision = 0
function rowKey(row: HandoffTicket) { return `${row.kind}:${row.id}` }
async function load() {
  const current = ++revision
  loading.value = true; error.value = ''
  try {
    const result = (await service.get<{ data: HandoffTicket[]; total: number }>('/production-plans/handoffs/issued', { params: { page: page.value, department_code: props.departmentCode, ...timeQuery.value } })).data
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '交接单据加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>
<template>
  <ElDialog :model-value="true" title="交接单据" width="min(1000px, 96vw)" @closed="emit('close')">
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <DataTableCard embedded>
<ResizableTable width-key="handoffs.issued-documents" @sort-change="onTimeSort" v-loading="loading" :data="rows" :row-key="rowKey" empty-text="暂无已出料交接单据">
      <ElTableColumn prop="ticket_no" label="单据编号" width="180" />
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          {{ materialIdentity(materialRow)[field.key] }}
        </template>
      </ElTableColumn>

      <ElTableColumn label="订单号 / 计划号" min-width="150"><template #default="{ row }">{{ row.order_no || row.plan_no }}</template></ElTableColumn>
      <ElTableColumn label="类型 / 状态" min-width="170"><template #default="{ row }">{{ row.kind === 'sales' ? '销售出库' : row.is_finished ? '成品入库' : row.document_type === 'piecework' ? '计件单' : ({ normal: '普通交接', rework: '返修交接', return: '返修回交', warehouse: '仓库出料', frozen: '冻结转仓', component: '配件转仓', scrap: '报废出料', terminal: '终端出料' } as Record<string, string>)[row.kind] }} / {{ row.status === 'received' ? row.kind === 'sales' ? '已出库' : row.kind === 'terminal' ? '已出料' : '已接收' : '待接收' }}</template></ElTableColumn>
      <ElTableColumn label="交接" min-width="220"><template #default="{ row }">{{ row.source_department }} -&gt; {{ row.target_department }}，{{ row.quantity }}</template></ElTableColumn>
      <ElTableColumn sortable class-name="data-secondary" prop="created_at" label="时间" width="160"  :formatter="formatTimeCell" />
      <ElTableColumn label="操作" width="80"><template #default="{ row }"><ElButton link type="primary" @click="selected = row">打印</ElButton></template></ElTableColumn>
    </ResizableTable>
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
</DataTableCard>
  </ElDialog>
  <ProductionDocumentPrintDialog v-if="selected" :document="{ kind: 'handoff', record: selected }" @close="selected = undefined" />
</template>
