<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { DepartmentMovementDialog } from '@/features/production-plans'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'
import { queryQcMaterials, type QcMaterial } from './api'
import ScrapBatchDialog from './ScrapBatchDialog.vue'

const emit = defineEmits<{ changed: [] }>()
const auth = useAuthStore()
const canOperate = computed(() => auth.user?.department_code === 'qc' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE))
const table = ref<{ clearSelection: () => void }>()
const rows = ref<QcMaterial[]>([])
const selected = ref<QcMaterial[]>([])
const issuing = ref<QcMaterial>()
const batch = ref<QcMaterial[]>()
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
let request: AbortController | undefined
const rowKey = (row: QcMaterial) => row.order.id
const canIssue = (row: QcMaterial) => canOperate.value && row.order.can_issue && row.order.plan_status === 'confirmed'
const canSelect = (row: QcMaterial) => canIssue(row) && BigInt(row.available_scrap) > 0n

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await queryQcMaterials(page.value, current.signal)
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
</script>

<template>
  <section class="qc-materials">
    <header class="materials-heading">
      <h2>在部物料</h2>
      <div class="materials-actions">
        <ElButton :loading="loading" @click="refresh">刷新</ElButton>
        <ElButton v-if="canOperate" type="primary" :disabled="loading || !!error || !selected.length" @click="openBatch">
          统一出料<span v-if="selected.length">（{{ selected.length }}）</span>
        </ElButton>
      </div>
    </header>
    <LoadErrorAlert :message="error" :loading="loading" @retry="refresh" />
    <ElTable v-if="!error" ref="table" v-loading="loading" :data="rows" :row-key="rowKey"
      empty-text="暂无在部物料" @selection-change="selected = $event">
      <ElTableColumn v-if="canOperate" type="selection" width="48" :selectable="canSelect" reserve-selection />
      <ElTableColumn label="产品" min-width="180"><template #default="{ row }">{{ row.order.factory_code }} · {{ row.order.product_name }}</template></ElTableColumn>
      <ElTableColumn label="配件/装配体" min-width="170">
        <template #default="{ row }">{{ row.order.part_name }}<span v-if="row.order.department_occurrence > 1"> · 第{{ row.order.department_occurrence }}次</span></template>
      </ElTableColumn>
      <ElTableColumn label="订单号" prop="order.order_no" min-width="130" />
      <ElTableColumn label="上下游" min-width="175"><template #default="{ row }">{{ row.order.upstream_departments.join('、') || '—' }} / {{ row.order.downstream_departments.join('、') || '—' }}</template></ElTableColumn>
      <ElTableColumn label="在部数量" min-width="180" align="right">
        <template #default="{ row }">合格 <strong class="good">{{ row.available_good }}</strong> / 报废 <strong class="scrap">{{ row.available_scrap }}</strong></template>
      </ElTableColumn>
      <ElTableColumn v-if="canOperate" label="操作" width="90">
        <template #default="{ row }"><ElButton type="primary" link :disabled="!canIssue(row)" @click="issuing = row">出料</ElButton></template>
      </ElTableColumn>
    </ElTable>
    <ElPagination v-if="!error" v-model:current-page="page" :total="total" :page-size="50" layout="prev, pager, next, total" @current-change="load" />
    <DepartmentMovementDialog v-if="issuing" :order="issuing.order" direction="issue"
      :initial-quality-status="BigInt(issuing.available_good) === 0n ? 'scrap' : 'good'" @changed="changed" @close="issuing = undefined" />
    <ScrapBatchDialog v-if="batch" :materials="batch" @saved="changed" @close="batch = undefined" />
  </section>
</template>

<style scoped>
.qc-materials { min-width: 0; padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.materials-heading, .materials-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.materials-heading { justify-content: space-between; margin-bottom: 16px; }
h2 { margin: 0; font-size: 20px; }
.materials-actions .el-button { margin: 0; }
.good { color: var(--erp-success-strong); }.scrap { color: var(--erp-danger-strong); }
.el-pagination { margin-top: 16px; }
@media (max-width: 760px) { .qc-materials { padding: 16px; } }
</style>
