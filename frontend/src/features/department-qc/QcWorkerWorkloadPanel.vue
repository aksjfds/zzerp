<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import SearchFilters from '@/shared/layout/SearchFilters.vue'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { labelName } from '@/shared/format/labelName'

type Workload = { worker_id: number; worker_name: string; enabled: boolean; assigned_quantity: string; inspected_quantity: string; pending_quantity: string; good_quantity: string; scrap_quantity: string; rework_quantity: string; lost_quantity: string }
type Assignment = { id: number; worker_name: string; plan_no: string; product: string; material: string; quantity: string; created_at: string; inspected_at: string | null; good_quantity: string | null; scrap_quantity: string | null; rework_quantity: string | null; lost_quantity: string | null }
const rows = ref<Workload[]>([]), name = ref(''), page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const detailOrder = ref(''), detailProduct = ref(''), detailDates = ref<[string, string]>()
function searchDetails() { detailPage.value = 1; void loadDetails() }
function resetDetails() { detailOrder.value = ''; detailProduct.value = ''; detailDates.value = undefined; searchDetails() }
const selected = ref<Workload>(), details = ref<Assignment[]>([]), detailPage = ref(1), detailTotal = ref(0), detailLoading = ref(false), detailError = ref('')
let active = true, revision = 0, detailRevision = 0
async function load() {
  const current = ++revision
  loading.value = true; error.value = ''; rows.value = []
  try {
    const { data } = await service.get<{ data: Workload[]; total: number }>('/departments/qc/worker-workload', { params: { page: page.value, name: name.value } })
    if (!active || current !== revision) return
    if (!data.data.length && page.value > 1 && data.total <= (page.value - 1) * 20) { page.value = Math.max(1, Math.ceil(data.total / 20)); await load(); return }
    rows.value = data.data; total.value = data.total
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '工人工作情况加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
async function loadDetails() {
  if (!selected.value) return
  const current = ++detailRevision
  detailLoading.value = true; detailError.value = ''; details.value = []
  try {
    const { data } = await service.get<{ data: Assignment[]; total: number }>(`/departments/qc/workers/${selected.value.worker_id}/assignments`, { params: { page: detailPage.value, plan_no: detailOrder.value, product: detailProduct.value, date_from: detailDates.value?.[0], date_to: detailDates.value?.[1] } })
    if (!active || current !== detailRevision) return
    if (!data.data.length && detailPage.value > 1 && data.total <= (detailPage.value - 1) * 20) { detailPage.value = Math.max(1, Math.ceil(data.total / 20)); await loadDetails(); return }
    details.value = data.data; detailTotal.value = data.total
  } catch (cause) { if (active && current === detailRevision) detailError.value = getApiErrorDetail(cause)?.message || '派工明细加载失败' }
  finally { if (active && current === detailRevision) detailLoading.value = false }
}
function open(worker: Workload) { detailOrder.value = ''; detailProduct.value = ''; detailDates.value = undefined; selected.value = worker; detailPage.value = 1; detailTotal.value = 0; void loadDetails() }
function close() { selected.value = undefined; detailRevision += 1 }
function resetSearch() { name.value = ''; search() }
function search() { page.value = 1; void load() }
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1; detailRevision += 1 })
</script>

<template>
  <DataTableCard class="workload-panel">
<template #title>QC工人工作情况</template>
<template #actions><ElButton :loading="loading" @click="load">刷新</ElButton></template>

<template #before-filters>

    <p class="scope">按有效派工统计，复检计入本次派工工人的工作量。</p>
    </template>
<template #filters><SearchFilters @submit.prevent="search">
      <ElFormItem><ElInput aria-label="工人姓名" v-model="name" clearable maxlength="100" placeholder="工人" /></ElFormItem>
      <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="resetSearch">重置</ElButton></ElFormItem>
    </SearchFilters></template>

    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <div v-loading="loading" class="workers">
      <ElEmpty v-if="!loading && !rows.length && !error" description="暂无工人" />
      <article v-for="worker in rows" :key="worker.worker_id" class="worker-card">
        <header><div><strong>{{ worker.worker_name }}</strong><ElTag v-if="!worker.enabled" type="info">停用</ElTag></div><ElButton type="primary" link @click="open(worker)">派工明细</ElButton></header>
        <div class="metrics">
          <span>派工<b>{{ worker.assigned_quantity }}</b></span><span>已检<b>{{ worker.inspected_quantity }}</b></span><span class="pending">待检<b>{{ worker.pending_quantity }}</b></span>
          <span class="good">合格<b>{{ worker.good_quantity }}</b></span><span class="danger">报废<b>{{ worker.scrap_quantity }}</b></span><span class="pending">返修<b>{{ worker.rework_quantity }}</b></span><span class="danger">遗失<b>{{ worker.lost_quantity }}</b></span>
        </div>
      </article>
    </div>
    <ElPagination v-model:current-page="page" :page-size="20" :total="total" layout="prev, pager, next, total" @current-change="load" />
    <ElDialog :model-value="!!selected" :title="`${selected?.worker_name || ''} · 派工明细`" width="min(1100px, 96vw)" align-center @close="close">
<DataTableCard embedded>
<template #title>派工明细</template>
<template #actions><ElButton :loading="detailLoading" @click="loadDetails">刷新</ElButton></template>

<template #before-filters>

      <ElAlert v-if="detailError" :title="detailError" type="error" :closable="false" />
      </template>
<template #filters><SearchFilters @submit.prevent="searchDetails">
        <ElFormItem><ElInput v-model="detailOrder" aria-label="计划号" placeholder="计划号" clearable /></ElFormItem>
        <ElFormItem><ElInput v-model="detailProduct" aria-label="产品 / 配件" placeholder="产品 / 配件" clearable /></ElFormItem>
        <ElFormItem><ElDatePicker v-model="detailDates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至" clearable /></ElFormItem>
        <ElFormItem class="search-actions"><ElButton type="primary" native-type="submit">查询</ElButton><ElButton @click="resetDetails">重置</ElButton></ElFormItem>
      </SearchFilters></template>

      <ElTable :data="details" v-loading="detailLoading" row-key="id">
        <ElTableColumn prop="product" label="产品" min-width="160" />
        <ElTableColumn label="配件" min-width="140"><template #default="{ row }">{{ labelName(row.material) }}</template></ElTableColumn>
        <ElTableColumn prop="plan_no" label="计划号" min-width="130" />
        <ElTableColumn prop="quantity" label="派工数" width="95" align="right" />
        <ElTableColumn label="合格/报废/返修/遗失" min-width="210"><template #default="{ row }"><template v-if="row.inspected_at"><b class="good">{{ row.good_quantity }}</b> / <b class="danger">{{ row.scrap_quantity }}</b> / <b class="pending">{{ row.rework_quantity }}</b> / <b class="danger">{{ row.lost_quantity }}</b></template><ElTag v-else type="warning">待质检</ElTag></template></ElTableColumn>
        <ElTableColumn label="派工时间" min-width="155"><template #default="{ row }">{{ formatBusinessDateTime(row.created_at) }}</template></ElTableColumn>
        <ElTableColumn label="质检时间" min-width="155"><template #default="{ row }">{{ row.inspected_at ? formatBusinessDateTime(row.inspected_at) : '—' }}</template></ElTableColumn>
      </ElTable>
      <ElPagination v-model:current-page="detailPage" :page-size="20" :total="detailTotal" layout="prev, pager, next, total" @current-change="loadDetails" />

</DataTableCard>

</ElDialog>

</DataTableCard>
</template>

<style scoped>

.scope { color: var(--erp-text-secondary); font-size: 13px; }
.workers { display: grid; gap: 16px; margin: 20px 0; }
.worker-card { padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
header, header > div { display: flex; align-items: center; gap: 12px; } header { justify-content: space-between; margin-bottom: 20px; } header strong { font-size: 20px; overflow-wrap: anywhere; }
.metrics { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 20px; }
.metrics span { color: var(--erp-text-secondary); font-size: 13px; }
.metrics b { display: block; margin-top: 8px; color: var(--erp-text); font-size: 22px; font-weight: 650; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.good, .metrics .good b { color: var(--erp-success-strong); }.danger, .metrics .danger b { color: var(--erp-danger-strong); }.pending, .metrics .pending b { color: var(--erp-warning-strong); }
.el-pagination { margin-top: 20px; max-width: 100%; overflow-x: auto; }
@media (max-width: 900px) { .metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
@media (max-width: 550px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }.worker-card { padding: 16px; } }

</style>
