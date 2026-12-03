<script setup lang="ts">
import { useAuthStore } from '@/stores/auth'
import { HandoffTraceDialog } from '@/features/handoff-documents'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { materialIdentity } from '@/shared/format/materialIdentity'
import { localFilter } from '@/shared/table/localFilter'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryQuality, type QualityBatch, type QualityEvent, type QualityRow } from '../api/quality'
import ProductionDocumentPrintDialog from './ProductionDocumentPrintDialog.vue'

const rows = ref<QualityBatch[]>([]), total = ref(0), page = ref(1)
const keyword = ref('')
const expanded = ref<number[]>([])
const traceNumber = ref<string>()
const summaryFields = [
  { key: 'scrap', label: '报废', tone: 'quality-scrap' },
  { key: 'lost', label: '遗失', tone: 'quality-scrap' },
  { key: 'unsettled', label: '未结', tone: 'quality-unsettled' },
] as const
const inspectionFields = [
  { key: 'scrap_quantity', label: '报废', tone: 'quality-scrap' },
  { key: 'rework_quantity', label: '返修', tone: 'quality-unsettled' },
  { key: 'lost_quantity', label: '遗失', tone: 'quality-scrap' },
] as const
const statusLabels: Record<QualityBatch['status'], string> = {
  stocked: '已转仓', awaiting_stock: '待仓库接收', finished: '质检结束', awaiting_repair_receipt: '待接收返修', repairing: '返修中', awaiting_reinspection: '待复检',
}
type DisplayEvent = QualityEvent & { remark: string }
type TimelineEntry = { key: string; title: string; kind: 'inspection' | 'repair'; events: DisplayEvent[] }
function displayRemark(event: QualityEvent) {
  const note = event.note.trim()
  if (event.kind !== 'return') return note
  const summary = `返修情况：修好 ${event.repaired_quantity}，未修好 ${event.unrepaired_quantity}`
  if (note === summary) return ''
  const suffix = `；${summary}`
  return note.endsWith(suffix) ? note.slice(0, -suffix.length).trim() : note
}
function timelineEntries(events: QualityEvent[]) {
  const entries: TimelineEntry[] = [], repairs = new Map<number, TimelineEntry>()
  for (const record of events) {
    const event = { ...record, remark: displayRemark(record) }
    if (event.kind === 'inspection') {
      entries.push({ key: event.key, title: event.round === 0 ? '首次质检' : `第${event.round}次复检`, kind: 'inspection', events: [event] })
    } else {
      let entry = repairs.get(event.round)
      if (!entry) {
        entry = { key: `repair:${event.round}`, title: `第${event.round}次返修`, kind: 'repair', events: [] }
        repairs.set(event.round, entry)
        entries.push(entry)
      }
      entry.events.push(event)
    }
  }
  return entries
}
function batchSummary(batch: QualityBatch) {
  let good = 0n, scrap = 0n, lost = 0n
  for (const event of batch.events) {
    if (!event.inspection) continue
    good += BigInt(event.inspection.good_quantity)
    scrap += BigInt(event.inspection.scrap_quantity)
    lost += BigInt(event.inspection.lost_quantity)
  }
  return { good: String(good), scrap: String(scrap), lost: String(lost), unsettled: String(BigInt(batch.quantity) - good - scrap - lost) }
}
const batches = computed(() => localFilter(rows.value, keyword.value, ['plan_no', 'product', 'material', 'version_value', 'source_ref'])
  .map(batch => ({ ...batch, identity: materialIdentity(batch), summary: batchSummary(batch), timeline: timelineEntries(batch.events) })))
const loading = ref(false), error = ref('')
const auth = useAuthStore()
const printRecord = ref<QualityRow>()
let active = true, revision = 0
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await queryQuality(page.value)
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 20) {
      page.value = Math.max(1, Math.ceil(result.total / 20)); await load(); return
    }
    rows.value = result.data; total.value = result.total
    expanded.value = expanded.value.filter(id => result.data.some(batch => batch.id === id))
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '质检记录加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
defineExpose({ refresh: load })
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>
<template>
  <DataTableCard v-model:search="keyword" class="quality-card" search-placeholder="计划号 / 产品 / 配件 / 版本 / 来源单号">
    <template #title>质检记录</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <div v-loading="loading">
      <ElEmpty v-if="!loading && !batches.length" :description="rows.length ? '当前页没有匹配的质检记录' : '暂无质检记录'" />
      <ElCollapse v-model="expanded" class="quality-batches">
        <ElCollapseItem v-for="batch in batches" :key="batch.id" :name="batch.id">
          <template #title>
            <span class="batch-heading">
              <span class="record-line batch-title">
                <strong>{{ batch.identity.factoryCode }} · {{ batch.identity.name }}</strong>
                <span class="record-meta">{{ batch.identity.version }}</span>
                <ElTag size="small" :type="['finished', 'stocked'].includes(batch.status) ? 'success' : 'warning'">
                  {{ statusLabels[batch.status] }}
                </ElTag>
              </span>
              <span class="record-line record-meta">
                <span>{{ batch.plan_no }}</span>
                <ElButton v-if="batch.source_ref" link type="primary" :aria-label="`查看来源单 ${batch.source_ref}`"
                  @click.stop="traceNumber = batch.source_ref" @keydown.enter.stop @keydown.space.stop>{{ batch.source_ref }}</ElButton>
                <span class="quantity-item quality-good" title="合格数 / 来料数">合格 <b>{{ batch.summary.good }}</b><span class="quantity-total"> / {{ batch.quantity }}</span></span>
                <span v-for="item in summaryFields" v-show="batch.summary[item.key] !== '0'"
                  :key="item.key" class="quantity-item" :class="item.tone">{{ item.label }} <b>{{ batch.summary[item.key] }}</b></span>
              </span>
            </span>
          </template>
          <ElTimeline class="inspection-timeline">
            <ElTimelineItem v-for="entry in batch.timeline" :key="entry.key"
              :type="entry.kind === 'inspection' ? 'primary' : entry.events.some(event => event.kind === 'return') ? 'success' : 'warning'">
              <h3 class="timeline-heading">{{ entry.title }}</h3>
              <div v-for="event in entry.events" :key="event.key" class="event-detail">
                <div class="record-line record-meta">
                  <strong v-if="entry.kind === 'repair'">{{ event.kind === 'receive' ? '接收返修' : '回交 QC' }}</strong>
                  <span>{{ formatBusinessDateTime(event.created_at) }}</span>
                  <span :title="event.actor_username">{{ event.inspection?.qc_worker_name || event.worker_name || event.actor_username }}</span>
                  <span v-if="entry.kind === 'repair'">{{ event.department }}</span>
                  <ElButton v-if="event.inspection && auth.hasPermission('document:print')" link type="primary" aria-label="打印质检单" :disabled="loading" @click="printRecord = event.inspection">打印</ElButton>
                  <ElButton v-else-if="event.ticket_no" link type="primary" @click="traceNumber = event.ticket_no">{{ event.ticket_no }}</ElButton>
                </div>
                <div class="record-line">
                  <template v-if="event.inspection">
                    <span class="quantity-item quality-good" :title="event.quantity !== event.inspection.good_quantity ? '合格数 / 质检数' : undefined">合格 <b>{{ event.inspection.good_quantity }}</b><span
                      v-if="event.quantity !== event.inspection.good_quantity" class="quantity-total"> / {{ event.quantity }}</span></span>
                    <span v-for="item in inspectionFields" v-show="event.inspection[item.key] !== '0'"
                      :key="item.key" class="quantity-item" :class="item.tone">{{ item.label }} <b>{{ event.inspection[item.key] }}</b></span>
                    <span v-if="event.inspection.repair_department" class="record-meta">
                      {{ event.inspection.repair_kind === 'cross' ? '跨部门' : '原部门' }} · {{ event.inspection.repair_department }} {{ event.inspection.repair_worker_name }}
                      <ElButton v-if="event.ticket_no" link type="primary" @click="traceNumber = event.ticket_no">{{ event.ticket_no }}</ElButton>
                    </span>
                  </template>
                  <template v-else-if="event.kind === 'return'">
                    <span class="quantity-item quality-good">修好 <b>{{ event.repaired_quantity }}</b></span>
                    <span v-if="event.unrepaired_quantity !== '0'" class="quantity-item quality-scrap">未修好 <b>{{ event.unrepaired_quantity }}</b></span>
                  </template>
                  <span v-else class="quantity-item">实收 <b>{{ event.quantity }}</b></span>
                  <span v-if="event.remark" class="event-note">（备注：{{ event.remark }}）</span>
                </div>
              </div>
            </ElTimelineItem>
          </ElTimeline>
        </ElCollapseItem>
      </ElCollapse>
    </div>
    <ElPagination v-model:current-page="page" :total="total" :page-size="20" layout="prev, pager, next, total" @current-change="load" />
    <ProductionDocumentPrintDialog v-if="printRecord" :document="{ kind: 'quality', record: printRecord }" @close="printRecord = undefined" />

  </DataTableCard>
  <HandoffTraceDialog v-if="traceNumber" :key="traceNumber" :number="traceNumber" @close="traceNumber = undefined" />
</template>
<style scoped>
.quality-batches { border-top: 0; }
.quality-batches :deep(.el-collapse-item__header) { height: auto; padding-inline: 4px; }
.quality-batches :deep(.el-collapse-item__title) { min-width: 0; }
.quality-batches :deep(.el-collapse-item__content) { padding-bottom: 0; }
.batch-heading { display: grid; gap: 3px; padding: 8px 12px 8px 0; text-align: start; line-height: 1.45; }
.batch-title { font-size: 14px; }
.batch-title strong { color: var(--erp-text); font-size: 18px; }
.record-line { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 12px; overflow-wrap: anywhere; }
.record-meta { color: var(--erp-text-secondary); font-size: 13px; }
.record-line .el-button { max-width: 100%; margin: 0; }
.quantity-item { color: var(--erp-text-secondary); font-variant-numeric: tabular-nums; }
.quantity-item b { color: var(--erp-text); font-size: 18px; font-weight: 700; line-height: 1.25; }
.batch-heading .quantity-item b { font-size: 21px; }
.quantity-total { color: var(--erp-text); font-size: 15px; font-weight: 600; }
.quality-good b { color: var(--erp-success-strong); }
.quality-scrap b { color: var(--erp-danger-strong); }
.quality-unsettled b { color: var(--erp-warning-strong); }
.inspection-timeline { margin: 0; padding: 10px 8px 0; }
.timeline-heading { margin: 0 0 3px; color: var(--erp-text); font-size: 14px; font-weight: 700; }
.event-detail + .event-detail { margin-top: 6px; }
.event-note { min-width: 0; color: var(--erp-text-secondary); font-size: 13px; white-space: pre-wrap; }
.el-pagination { margin-top: 16px; }
</style>
