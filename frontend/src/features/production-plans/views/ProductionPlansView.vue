<script setup lang="ts">
import { formatBusinessDateTime } from '@/shared/format/dateTime'
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { PLAN_PERMISSIONS } from '@/permission/constants'
import { useAuthStore } from '@/stores/auth'
import PageHeader from '@/shared/layout/PageHeader.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryPlans, changePlanStatus, changeProductFreeze, deletePlan, type PlanListFilters, type PlanSort } from '../api/plans'
import PlanEditor from '../components/PlanEditor.vue'
import PlanStockDetailsDialog from '../components/PlanStockDetailsDialog.vue'
import StockAssignmentsDialog from '../components/StockAssignmentsDialog.vue'
import { quantityPercentage } from '../domain/progressPresentation'
import type { PlanAction, PlanStatus, ProductionPlan } from '../domain/types'

const auth = useAuthStore()
const plans = ref<ProductionPlan[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const dialog = ref(false)
const stockPlan = ref<ProductionPlan>()
const assigningPlan = ref<ProductionPlan>()
const selected = ref<ProductionPlan>()
const editorBusy = ref(false)
const commandBusy = ref(false)
const readonly = ref(false)
const pageSize = 50
type DateRange = [string, string] | null
const filters = reactive({
  orderNo: '', product: '', orderDates: null as DateRange, deliveryDates: null as DateRange,
  sortBy: '' as PlanSort | '', sortDirection: 'asc' as 'asc' | 'desc',
})
let appliedFilters: PlanListFilters = {}
let request: AbortController | undefined
const labels: Record<PlanStatus, string> = { draft: '草稿', confirmed: '已确认', cancelled: '已取消', completed: '已完成' }
const actions: { action: PlanAction; label: string; statuses: PlanStatus[]; permission: string }[] = [
  { action: 'unconfirm', label: '撤回确认', statuses: ['confirmed'], permission: PLAN_PERMISSIONS.confirm },
  { action: 'complete', label: '完成', statuses: ['confirmed'], permission: PLAN_PERMISSIONS.confirm },
  { action: 'reopen', label: '恢复', statuses: ['completed'], permission: PLAN_PERMISSIONS.confirm },
  { action: 'cancel', label: '取消', statuses: ['draft', 'confirmed'], permission: PLAN_PERMISSIONS.cancel },
]

function canEdit(plan: ProductionPlan) {
  return (plan.status === 'draft' || plan.status === 'cancelled') && auth.hasPermission(PLAN_PERMISSIONS.edit)
}

function availableActions(plan: ProductionPlan) {
  const items: { action: PlanAction | 'delete'; label: string }[] = actions
    .filter(item => item.statuses.includes(plan.status) && auth.hasPermission(item.permission))
  if (canEdit(plan)) items.push({ action: 'delete', label: '删除' })
  return items
}

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await queryPlans(page.value, appliedFilters, current.signal)
    if (current.signal.aborted) return
    const lastPage = Math.max(1, Math.ceil(result.total / pageSize))
    if (page.value > lastPage) {
      page.value = lastPage
      await load()
      return
    }
    plans.value = result.data
    total.value = result.total
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || '生产计划加载失败'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}

function search() {
  appliedFilters = {
    sort_by: filters.sortBy || undefined,
    sort_direction: filters.sortBy ? filters.sortDirection : undefined,
    order_no: filters.orderNo.trim() || undefined,
    product_keyword: filters.product.trim() || undefined,
    order_from: filters.orderDates?.[0],
    order_to: filters.orderDates?.[1],
    delivery_from: filters.deliveryDates?.[0],
    delivery_to: filters.deliveryDates?.[1],
  }
  page.value = 1
  void load()
}

function reset() {
  Object.assign(filters, { orderNo: '', product: '', orderDates: null, deliveryDates: null, sortBy: '', sortDirection: 'asc' })
  search()
}

function open(plan?: ProductionPlan, viewOnly = false) {
  selected.value = plan
  readonly.value = viewOnly
  dialog.value = true
}

async function saved() {
  dialog.value = false
  await load()
}

async function act(plan: ProductionPlan, action: PlanAction | 'delete', label: string) {
  if (commandBusy.value) return
  commandBusy.value = true
  try {
    await ElMessageBox.confirm(`确定${label}订单号为“${plan.order_no}”的生产计划吗？`, `${label}生产计划`, { type: 'warning' })
    if (action === 'delete') await deletePlan(plan)
    else await changePlanStatus(plan, action)
    ElMessage.success(`生产计划已${label}`)
    await load()
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') ElMessage.error(getApiErrorDetail(cause)?.message || '操作失败')
  } finally {
    commandBusy.value = false
  }
}

async function toggleProductFreeze(plan: ProductionPlan, product: ProductionPlan['items'][number]) {
  if (commandBusy.value) return
  commandBusy.value = true
  try {
    let note: string | null = null
    if (product.freeze_note) {
      await ElMessageBox.confirm(`解冻「${product.product_name}」并恢复按流程出料？`, '解冻产品')
    } else {
      const result = await ElMessageBox.prompt(`填写「${product.product_name}」的冻结备注`, '冻结产品', {
        inputType: 'textarea',
        inputValidator: (value) => /^\s*\S[\s\S]*$/.test(value ?? '') && value.trim().length <= 1000
          || '请输入 1–1000 字的冻结备注',
        confirmButtonText: '冻结',
      })
      note = result.value.trim()
    }
    await changeProductFreeze(plan, product.product_id, note)
    ElMessage.success(note ? '产品已冻结' : '产品已解冻')
    await load()
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') ElMessage.error(getApiErrorDetail(cause)?.message || '操作失败')
  } finally {
    commandBusy.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <main class="plans-page">
    <PageHeader section-name="计划管理" page-title="生产计划">
      <template #actions>
        <ElButton v-permission="PLAN_PERMISSIONS.add" type="primary" @click="open()">＋ 新建计划</ElButton>
      </template>
    </PageHeader>
    <section class="plan-filters" aria-label="订单筛选">
      <ElForm class="filter-form" label-position="top" @submit.prevent="search">
        <ElFormItem label="订单号">
          <ElInput v-model="filters.orderNo" placeholder="输入订单号" maxlength="200" clearable />
        </ElFormItem>
        <ElFormItem label="包含产品">
          <ElInput v-model="filters.product" placeholder="输入厂编或产品名称" maxlength="200" clearable />
        </ElFormItem>
        <ElFormItem label="下单日期">
          <ElDatePicker v-model="filters.orderDates" type="daterange" value-format="YYYY-MM-DD"
            range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" clearable />
        </ElFormItem>
        <ElFormItem label="交货日期">
          <ElDatePicker v-model="filters.deliveryDates" type="daterange" value-format="YYYY-MM-DD"
            range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" clearable />
        </ElFormItem>
        <div class="filter-footer">
          <div class="sort-controls">
            <ElSelect v-model="filters.sortBy" aria-label="排序字段">
              <ElOption label="最近更新" value="" />
              <ElOption label="订单状态" value="status" />
              <ElOption label="下单日期" value="order_date" />
              <ElOption label="交货日期" value="delivery_date" />
            </ElSelect>
            <ElSelect v-model="filters.sortDirection" aria-label="排序方向" :disabled="!filters.sortBy">
              <ElOption label="升序" value="asc" />
              <ElOption label="降序" value="desc" />
            </ElSelect>
          </div>
          <div class="filter-actions">
            <ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton>
            <ElButton @click="reset">重置</ElButton>
            <ElButton :loading="loading" @click="load">刷新</ElButton>
          </div>
        </div>
      </ElForm>
    </section>
    <p v-if="!loading && !error" class="result-count" aria-live="polite">共 {{ total }} 单</p>
    <LoadErrorAlert v-if="error" :message="error" :loading="loading" @retry="load" />
    <div v-else v-loading="loading" class="order-plans">
      <ElEmpty v-if="!loading && !plans.length" description="没有匹配的订单计划" />
      <section v-for="plan in plans" :key="plan.id" class="order-plan" :aria-label="`订单 ${plan.order_no}`">
        <header class="order-heading">
          <div class="order-identity">
            <div class="order-title">
              <h3><ElButton link type="primary" @click="open(plan, true)">{{ plan.order_no }}</ElButton></h3>
              <ElTag :type="plan.status === 'completed' ? 'success' : plan.status === 'cancelled' ? 'info' : plan.status === 'confirmed' ? 'primary' : 'warning'">{{ labels[plan.status] }}</ElTag>
            </div>
            <div class="order-meta"><span>{{ plan.customer_name }}</span><span>更新于 {{ formatBusinessDateTime(plan.updated_at) }}</span></div>
          </div>
          <div class="row-actions">
            <ElButton v-if="canEdit(plan)" size="small" @click="open(plan)">编辑</ElButton>
            <ElButton v-if="plan.status === 'draft' && auth.hasPermission(PLAN_PERMISSIONS.confirm)" type="primary" plain
              size="small" :disabled="commandBusy" @click="act(plan, 'confirm', '确认')">确认</ElButton>
            <ElButton v-for="item in availableActions(plan)" :key="item.action" size="small"
              :type="item.action === 'delete' || item.action === 'cancel' ? 'danger' : 'default'" plain
              :disabled="commandBusy" @click="act(plan, item.action, item.label)">{{ item.label }}</ElButton>
            <ElButton size="small" type="primary" plain @click="stockPlan = plan">库存抵扣详情</ElButton>
            <ElButton v-if="plan.status === 'confirmed' && auth.hasPermission(PLAN_PERMISSIONS.edit)"
              size="small" type="primary" @click="assigningPlan = plan">库存划拨</ElButton>
          </div>
        </header>
        <ElTable v-table-column-widths="'planning.plan-products'" :data="plan.items" row-key="product_id" stripe table-layout="auto" empty-text="暂无产品">
          <ElTableColumn class-name="data-primary" label="产品" min-width="260">
            <template #default="{ row }">
              {{ row.factory_code }} · {{ row.product_name }}
              <ElTooltip v-if="row.freeze_note" :content="row.freeze_note" placement="top">
                <ElTag size="small" type="warning" tabindex="0">已冻结</ElTag>
              </ElTooltip>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="source_version_value" label="外观版本" min-width="140" show-overflow-tooltip />
          <ElTableColumn v-if="plan.status === 'confirmed'" label="完成状态" min-width="180">
            <template #default="{ row }">
              <RouterLink class="product-progress-link"
                :to="{ name: 'department-work-orders', query: { planId: String(plan.id), productId: String(row.product_id) } }"
                :aria-label="`查看 ${row.product_name} 生产进度，已入仓 ${row.completed_quantity} 件`">
                <span><strong>{{ row.completed_quantity }} 件</strong><span>{{ row.production_quantity ? `/ ${row.production_quantity}` : '无需生产' }}</span></span>
                <ElProgress :percentage="quantityPercentage(row.completed_quantity, row.production_quantity)"
                  :stroke-width="6" :show-text="false" color="var(--erp-success)" />
              </RouterLink>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="order_quantity" label="订单数量" min-width="120" align="right" />
          <ElTableColumn class-name="data-metric" prop="production_quantity" label="生产数量" min-width="120" align="right" />
          <ElTableColumn label="下单日期" min-width="140"><template #default>{{ plan.order_date }}</template></ElTableColumn>
          <ElTableColumn label="交货日期" min-width="140"><template #default>{{ plan.delivery_date }}</template></ElTableColumn>
          <ElTableColumn v-if="plan.status === 'confirmed' && auth.hasPermission(PLAN_PERMISSIONS.edit)" label="操作" width="100">
            <template #default="{ row }">
              <ElButton link :type="row.freeze_note ? 'primary' : 'warning'" :disabled="commandBusy"
                @click="toggleProductFreeze(plan, row)">{{ row.freeze_note ? '解冻' : '冻结' }}</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>
    </div>
    <ElPagination v-if="!error" v-model:current-page="page" class="pagination" :page-size="pageSize" :total="total" layout="prev, pager, next, total" @current-change="load" />
    <PlanStockDetailsDialog v-if="stockPlan" :key="stockPlan.id" :plan-id="stockPlan.id" :order-no="stockPlan.order_no"
      @close="stockPlan = undefined" />
    <StockAssignmentsDialog v-if="assigningPlan" :key="assigningPlan.id" :plan-id="assigningPlan.id" :order-no="assigningPlan.order_no"
      @close="assigningPlan = undefined" @saved="assigningPlan = undefined; load()" />
    <ElDialog v-model="dialog" :title="readonly ? '查看生产计划' : selected ? '编辑生产计划' : '创建生产计划'" width="min(640px, 94vw)" destroy-on-close :close-on-click-modal="!editorBusy" :close-on-press-escape="!editorBusy" :show-close="!editorBusy">
      <PlanEditor v-if="dialog" :plan="selected" :readonly="readonly" @saved="saved" @busy="editorBusy = $event" />
    </ElDialog>
  </main>
</template>

<style scoped>
.plans-page { padding: 32px; background: var(--erp-bg); min-width: 0; }
.plan-filters { min-width: 0; padding: 20px 24px; border: 1px solid var(--erp-border); border-radius: var(--erp-radius-lg); background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
.plan-filters { margin-bottom: 16px; }
.filter-form { display: grid; grid-template-columns: minmax(125px, 1fr) minmax(145px, 1.15fr) repeat(2, minmax(220px, 1.45fr)); gap: 12px 16px; align-items: end; }
.filter-form .el-form-item { margin-bottom: 0; min-width: 0; }
.filter-form :deep(.el-range-editor) { width: 100%; min-width: 0; }
.filter-actions, .row-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.filter-actions :deep(.el-button), .row-actions :deep(.el-button) { margin-left: 0; }
.filter-footer { grid-column: 1 / -1; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; }
.sort-controls { display: flex; flex-wrap: wrap; gap: 8px; }
.sort-controls .el-select { width: 126px; }
.sort-controls .el-select + .el-select { width: 86px; }
.result-count { margin: 0 0 12px; }
.product-progress-link { display: grid; gap: 5px; padding: 3px 8px; color: var(--erp-primary-strong); border-radius: 6px; text-decoration: none; }
.product-progress-link:hover { background: var(--erp-primary-soft); }
.product-progress-link:focus-visible { outline: 2px solid var(--erp-focus); }
.product-progress-link > span { display: flex; justify-content: space-between; gap: 8px; }
.product-progress-link > span > span { color: var(--erp-text-secondary); }
.result-count, .order-meta { color: var(--erp-text-secondary); font-size: 13px; }
.order-plans { display: grid; gap: 14px; min-height: 80px; }
.order-plan { background: var(--erp-surface); min-width: 0; padding: 14px 16px 10px; border: 1px solid var(--erp-border); border-radius: var(--erp-radius-lg); }
.order-heading { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px 20px; padding-bottom: 12px; }
.order-identity { min-width: 0; }
.order-title, .order-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 12px; }
.order-title h3 { margin: 0; min-width: 0; }
.order-title h3 :deep(.el-button) { height: auto; font-size: 20px; font-weight: 700; white-space: normal; overflow-wrap: anywhere; text-align: left; }
.order-meta { margin-top: 6px; }
.pagination { margin-top: 16px; justify-content: flex-end; max-width: 100%; overflow-x: auto; }
@media (max-width: 1320px) {
  .filter-form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 760px) {
  .plans-page { padding: 24px 16px; }
  .plan-filters { padding: 16px; }
}
@media (max-width: 520px) {
  .filter-form { grid-template-columns: minmax(0, 1fr); }
  .order-plan { padding-inline: 10px; }
}
</style>
