<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import { formatBusinessDateTime, formatTimeCell } from '@/shared/format/dateTime'
import { labelName } from '@/shared/format/labelName'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import {
  queryOutsourceReceipts,
  type OutsourceReceipt, type OutsourceDispatch,
} from '../api/outsourcing'

const props = defineProps<{ active: boolean }>()
const rows = ref<OutsourceReceipt[]>([]), page = ref(1), total = ref(0)
const loading = ref(false), error = ref('')
let active = true, revision = 0
function remaining(quantity: string, used: string) { return Number(BigInt(quantity) - BigInt(used)) }
function processName(value: string) { return value === 'etching' ? '蚀字' : '电镀' }
async function load() {
  const current = ++revision; loading.value = true; error.value = ''
  try {
    const result = await queryOutsourceReceipts(page.value)
    if (!active || current !== revision) return
    if (!result.data.length && page.value > 1 && result.total <= (page.value - 1) * 50) {
      page.value = Math.max(1, Math.ceil(result.total / 50)); await load(); return
    }
    rows.value = result.data; total.value = result.total
  } catch (cause) {
    if (active && current === revision) { rows.value = []; error.value = getApiErrorDetail(cause)?.message || '委外加工加载失败' }
  } finally { if (active && current === revision) loading.value = false }
}
watch(() => props.active, value => { if (value) void load() })
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>

<template>
  <DataTableCard class="outsourcing-panel">
<template #title>委外加工</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>

    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElTable v-if="!error" v-loading="loading" :data="rows" row-key="id" empty-text="暂无已登记的委外到料">
      <ElTableColumn type="expand" width="44"><template #default="{ row }">
        <div class="processing-history">
          <ElEmpty v-if="!row.dispatches.length" description="尚未外发" :image-size="48" />
          <article v-for="batch in (row.dispatches as OutsourceDispatch[])" :key="batch.id" class="processing-batch">
            <div class="batch-heading"><strong>外发 #{{ batch.id }} · {{ processName(batch.process) }} · {{ batch.vendor }}</strong>
              <span class="batch-quantities">外发 <b>{{ batch.quantity }}</b> / 回料 <b class="returned">{{ batch.returned_quantity }}</b></span>
            </div>
            <p class="event-meta">{{ batch.actor_username }} · {{ formatBusinessDateTime(batch.created_at) }}<span v-if="batch.note"> · {{ batch.note }}</span></p>
            <ElTable :data="batch.returns" size="small" empty-text="等待厂商回料">
              <ElTableColumn class-name="returned-cell" prop="quantity" label="回料数量" width="120" align="right" />
              <ElTableColumn prop="actor_username" label="操作人" min-width="100" />
              <ElTableColumn prop="created_at" label="时间" min-width="180"  :formatter="formatTimeCell" />
              <ElTableColumn prop="note" label="备注" min-width="160" />
            </ElTable>
          </article>
        </div>
      </template></ElTableColumn>
      <ElTableColumn class-name="material-cell" prop="product" label="产品" min-width="180" />
      <ElTableColumn class-name="material-cell" label="配件" prop="material" min-width="220"><template #default="{ row }">{{ labelName(row.material) }}</template></ElTableColumn>
      <ElTableColumn prop="plan_no" label="计划号" min-width="160" />
      <ElTableColumn class-name="quantity-cell" prop="quantity" label="到料数量" width="120" align="right" />
      <ElTableColumn class-name="quantity-cell" prop="dispatched_quantity" label="已外发" width="120" align="right" />
      <ElTableColumn class-name="quantity-cell" label="待外发" width="120" align="right"><template #default="{ row }">{{ remaining(row.quantity, row.dispatched_quantity) }}</template></ElTableColumn>
      <ElTableColumn prop="created_at" label="到料时间" min-width="180"  :formatter="formatTimeCell" />
    </ElTable>
    <ElPagination v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />

</DataTableCard>
</template>
<style scoped>

.batch-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; }

.processing-history { padding: 24px; background: var(--erp-surface-muted); }
.processing-batch { padding: 24px; margin-bottom: 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }.processing-batch:last-child { margin-bottom: 0; }
.batch-heading > strong { font-size: 16px; font-weight: 600; color: var(--erp-text); overflow-wrap: anywhere; }.batch-quantities { font-size: 14px; color: var(--erp-text-secondary); }.batch-quantities b { margin: 0 4px; color: var(--erp-text); font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; }
.event-meta { margin: 12px 0 20px; color: var(--erp-text-secondary); font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; }.returned, .batch-quantities .returned { color: var(--erp-success-strong); }
:deep(.material-cell) { font-weight: 600; }:deep(.quantity-cell) { font-weight: 600; font-variant-numeric: tabular-nums; }:deep(.returned-cell) { color: var(--erp-success-strong); font-weight: 600; font-variant-numeric: tabular-nums; }
.el-pagination { margin-top: 24px; max-width: 100%; overflow-x: auto; }
@media (max-width: 760px) { .processing-history { padding: 16px; }.processing-batch { padding: 16px; }.batch-heading { align-items: flex-start; }.batch-heading > strong { width: 100%; } }
</style>
