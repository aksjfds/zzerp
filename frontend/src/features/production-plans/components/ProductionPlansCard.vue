<script setup lang="ts">
import { materialIdentity, materialIdentityColumns } from '@/shared/format/materialIdentity'
import { computed as localComputed } from 'vue'
import { localFilter } from '@/shared/table/localFilter'
import { useTableTimeSort } from '@/shared/table/useTableTimeSort'
const { timeQuery, onTimeSort } = useTableTimeSort(() => { page.value = 1; void load() })
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { PLAN_PERMISSIONS } from '@/permission/constants'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { getApiErrorDetail } from '@/api/request'
import { queryPlans, changePlanStatus, deletePlan, changeProductFreeze, type PlanListFilters } from '../api/plans'
import type { PlanStatus, ProductionPlan } from '../domain/types'
import PlanEditor from './PlanEditor.vue'
import { useRouter } from 'vue-router'

const props = withDefaults(defineProps<{ refreshVersion: number; focus?: { planId: number; productId: number }; kind?: 'order' | 'stock' }>(), { kind: 'order' })
const title = computed(() => props.kind === 'stock' ? '备料计划' : '生产计划')
const emit = defineEmits<{ changed: []; showOrder: [orderId: number] }>()
const auth = useAuthStore()
const statusLabels: Record<PlanStatus, string> = { draft: '草稿', confirmed: '已确认', cancelled: '已取消', completed: '已完成' }
const busy = ref(false), editorBusy = ref(false)
const editing = ref<ProductionPlan>()
const router = useRouter()
let active = true
const focused = ref<{ planId: number; productId: number }>()
const card = ref<{ $el: HTMLElement }>()
const plans = ref<ProductionPlan[]>([])
const page = ref(1), total = ref(0), loading = ref(false), error = ref('')
const filters = reactive({ planNo: '', isCompleted: undefined as boolean | undefined })
let applied: PlanListFilters = {}
let request: AbortController | undefined
type PlanRow = { key: string; plan: ProductionPlan; product?: ProductionPlan['items'][number]; children?: PlanRow[] }
const rows = computed<PlanRow[]>(() => plans.value.map(plan => ({
  key: `plan:${plan.id}`, plan,
  children: plan.items.map(product => ({ key: `product:${plan.id}:${product.product_id}`, plan, product })),
})))

async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await queryPlans(page.value, { ...applied, ...timeQuery.value, kind: props.kind }, current.signal)
    if (current.signal.aborted) return
    const lastPage = Math.max(1, Math.ceil(result.total / 50))
    if (page.value > lastPage) { page.value = lastPage; await load(); return }
    plans.value = result.data
    total.value = result.total
    if (focused.value) {
      await nextTick()
      if (!current.signal.aborted) card.value?.$el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  } catch (cause) {
    if (!current.signal.aborted) error.value = getApiErrorDetail(cause)?.message || `${title.value}加载失败`
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}

function search() {
  focused.value = undefined
  applied = {
    is_completed: filters.isCompleted, search: filters.planNo.trim() || undefined,
  }
  page.value = 1
  void load()
}

function reset() {
  Object.assign(filters, { planNo: '', isCompleted: undefined as boolean | undefined })
  search()
}

function saved() {
  editing.value = undefined
  emit('changed')
}

async function act(plan: ProductionPlan, action: 'confirm' | 'unconfirm' | 'delete' | 'complete') {
  if (busy.value) return
  const labels = { confirm: '确认', unconfirm: '取消', delete: '删除', complete: '完成' }
  const label = labels[action]
  busy.value = true
  try {
    await ElMessageBox.confirm(action === 'unconfirm'
      ? `撤回计划“${plan.plan_no}”的确认并恢复为草稿？`
      : action === 'complete' ? `完成计划“${plan.plan_no}”？已有到料、质检和返修可继续收尾，但后续出料只能转入仓库。`
      : `确定${label}计划“${plan.plan_no}”？`, `${label}计划`, { type: 'warning' })
    if (action === 'delete') await deletePlan(plan)
    else await changePlanStatus(plan, action)
    if (!active) return
    ElMessage.success(action === 'unconfirm' ? '计划已撤回确认' : `计划已${label}`)
    emit('changed')
  } catch (cause) {
    if (active && cause !== 'cancel' && cause !== 'close') ElMessage.error(getApiErrorDetail(cause)?.message || '操作失败')
  } finally { if (active) busy.value = false }
}

async function openSchedule(plan: ProductionPlan, product: ProductionPlan['items'][number]) {
  if (busy.value || loading.value || plan.status !== 'confirmed' || product.freeze_note || !auth.hasPermission(PLAN_PERMISSIONS.edit)) return
  await router.push({ name: 'department-work-orders', query: {
    planId: String(plan.id), productId: String(product.product_id), schedule: crypto.randomUUID(),
  } })
}

async function toggleFreeze(plan: ProductionPlan, product: ProductionPlan['items'][number]) {
  if (busy.value) return
  busy.value = true
  try {
    let note: string | null = null
    if (product.freeze_note) await ElMessageBox.confirm(`解冻“${product.product_name}”并恢复按流程出料？`, '解冻产品')
    else {
      const result = await ElMessageBox.prompt(`填写“${product.product_name}”的冻结备注`, '冻结产品', {
        inputType: 'textarea', inputValidator: value => !!value?.trim() && value.trim().length <= 1000 || '请输入1–1000字的冻结备注',
        confirmButtonText: '冻结',
      })
      note = result.value.trim()
    }
    await changeProductFreeze(plan, product.product_id, note)
    if (!active) return
    ElMessage.success(note ? '产品已冻结' : '产品已解冻')
    emit('changed')
  } catch (cause) {
    if (active && cause !== 'cancel' && cause !== 'close') ElMessage.error(getApiErrorDetail(cause)?.message || '操作失败')
  } finally { if (active) busy.value = false }
}

watch(() => props.refreshVersion, load)
function locatePlan() {
  if (!props.focus) return
  focused.value = props.focus
  Object.assign(filters, { planNo: '', isCompleted: undefined as boolean | undefined })
  applied = { plan_id: props.focus.planId }
  page.value = 1
  void load()
}
watch(() => props.focus, locatePlan)
onMounted(() => { if (props.focus) locatePlan(); else void load() })
onBeforeUnmount(() => { active = false; request?.abort() })

const localRows = localComputed(() => localFilter(rows.value, filters.planNo, ['plan_no', 'product_name', 'factory_code', 'part_name', 'part_no'], row => filters.isCompleted === undefined || (row.plan.status === 'completed') === filters.isCompleted))
function planProductIdentity(row: PlanRow) { return row.product }
</script>

<template>
  <DataTableCard ref="card" v-model:search="filters.planNo" search-placeholder="计划号 / 产品 / 配件" @search="search" @reset-search="reset" :search-loading="loading">
    <template #title>{{ title }}</template>
    <template #actions><ElButton :loading="loading" @click="load">刷新</ElButton><slot name="actions" /></template>
    <template #before-filters><LoadErrorAlert :message="error" :loading="loading" @retry="load" /></template>
    <template #filters><ElFormItem><ElSelect v-model="filters.isCompleted" placeholder="完成状态" clearable><ElOption label="未完成" :value="false" /><ElOption label="已完成" :value="true" /></ElSelect></ElFormItem></template>
    <ElTable @sort-change="onTimeSort" :data="localRows" row-key="key" v-loading="loading" :empty-text="`暂无${title}`" highlight-current-row
      :expand-row-keys="focused ? [`plan:${focused.planId}`] : undefined"
      :current-row-key="focused ? `product:${focused.planId}:${focused.productId}` : undefined">
      <ElTableColumn label="计划号" width="180"><template #default="{ row }"><span v-if="!row.product" class="plan-number">{{ row.plan.plan_no }}<ElTag :type="row.plan.status === 'completed' ? 'success' : row.plan.status === 'cancelled' ? 'info' : row.plan.status === 'confirmed' ? 'primary' : 'warning'">{{ statusLabels[row.plan.status as PlanStatus] }}</ElTag></span></template></ElTableColumn>
      <ElTableColumn v-for="field in materialIdentityColumns" :key="field.key" :label="field.label" :width="field.width" :min-width="field.minWidth" :class-name="field.className" show-overflow-tooltip>
        <template #default="{ row: materialRow }">
          <template v-if="field.key === 'name'">{{ materialIdentity(planProductIdentity(materialRow)).name }}<ElTag v-if="materialRow.product?.freeze_note" size="small" type="warning" class="product-freeze">已冻结</ElTag></template>
          <template v-else>{{ materialIdentity(planProductIdentity(materialRow))[field.key] }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="kind === 'order'" label="订单号" width="160"><template #default="{ row }"><ElButton v-if="!row.product && row.plan.customer_order_id" link type="primary" @click="emit('showOrder', row.plan.customer_order_id)">{{ row.plan.order_no }}</ElButton></template></ElTableColumn>
      <ElTableColumn v-if="kind === 'stock'" label="备料类型" width="120"><template #default="{ row }">{{ row.product ? '' : row.plan.preparation_type === 'parts' ? '生产配件' : '生产成品' }}</template></ElTableColumn>
      <ElTableColumn v-if="kind === 'stock'" label="备料明细" min-width="240"><template #default="{ row }">
        <div v-for="part in row.product?.preparation_parts || []" :key="part.part_node_id" class="preparation-detail">
          <strong>{{ part.part_no }} · {{ row.product.product_name }}-{{ part.part_name }} · {{ row.product.version_value }} · 目标 {{ part.plan_quantity }} / 完成 {{ part.completed_quantity }}</strong>
          <span>{{ part.first_department_name }} → {{ part.first_department_code === 'qc' ? '' : 'QC → ' }}半成品仓</span>
        </div>
      </template></ElTableColumn>
      <ElTableColumn label="完成数/计划数" width="154" align="right"><template #default="{ row }">{{ row.product ? `${row.product.completed_quantity} / ${row.product.plan_quantity}` : '' }}<span v-if="row.product && row.plan.preparation_type === 'parts'">（配件合计）</span></template></ElTableColumn>
      <ElTableColumn sortable prop="plan.order_date" v-if="kind === 'order'" label="下单日期" width="120"><template #default="{ row }">{{ row.product ? '' : row.plan.order_date }}</template></ElTableColumn>
      <ElTableColumn sortable prop="plan.delivery_date" v-if="kind === 'order'" label="交货日期" width="120"><template #default="{ row }">{{ row.product ? '' : row.plan.delivery_date }}</template></ElTableColumn>
      <ElTableColumn label="操作" width="220">
        <template #default="{ row }">
          <div class="row-actions">
            <template v-if="!row.product">
              <ElButton v-if="row.plan.can_edit && auth.hasPermission(PLAN_PERMISSIONS.edit)" link type="primary" :disabled="busy || loading" @click="editing = row.plan">编辑</ElButton>
              <ElButton v-if="row.plan.status === 'draft' && auth.hasPermission(PLAN_PERMISSIONS.confirm)" link type="primary" :disabled="busy || loading" @click="act(row.plan, 'confirm')">确认</ElButton>
              <ElButton v-if="row.plan.status === 'confirmed' && auth.hasPermission(PLAN_PERMISSIONS.confirm)" link type="success" :disabled="busy || loading" @click="act(row.plan, 'complete')">完成</ElButton>
              <ElButton v-if="row.plan.can_delete && auth.hasPermission(PLAN_PERMISSIONS.edit)" link type="danger" :disabled="busy || loading" @click="act(row.plan, 'delete')">删除</ElButton>
              <ElButton v-if="row.plan.can_unconfirm && auth.hasPermission(PLAN_PERMISSIONS.confirm)" link type="warning" :disabled="busy || loading" @click="act(row.plan, 'unconfirm')">取消</ElButton>
            </template>
            <template v-else-if="row.plan.status === 'confirmed' && auth.hasPermission(PLAN_PERMISSIONS.edit)">
              <ElButton link type="primary" :disabled="busy || loading || !!row.product.freeze_note" @click="openSchedule(row.plan, row.product)">排产</ElButton>
              <ElButton v-if="kind === 'order'" link :type="row.product.freeze_note ? 'primary' : 'warning'" :disabled="busy || loading" @click="toggleFreeze(row.plan, row.product)">{{ row.product.freeze_note ? '解冻' : '冻结' }}</ElButton>
            </template>
          </div>
        </template>
      </ElTableColumn>
    </ElTable>
    <ElPagination v-model:current-page="page" :page-size="50" :total="localRows.length" layout="prev, pager, next, total"  />
  </DataTableCard>
  <ElDialog :model-value="!!editing" :title="`编辑${title}`" width="min(640px, 94vw)" align-center destroy-on-close
    :show-close="!editorBusy" :close-on-click-modal="!editorBusy" :close-on-press-escape="!editorBusy" @close="editing = undefined">
    <PlanEditor v-if="editing" :key="editing.id" :plan="editing" fixed-kind @busy="editorBusy = $event" @saved="saved" />
  </ElDialog>

</template>

<style scoped>
.plan-number, .row-actions { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.row-actions :deep(.el-button) { margin: 0; }
.product-freeze { margin-left: 8px; }
.preparation-detail { display: grid; gap: 3px; margin: 6px 0; }
.preparation-detail strong { font-size: 13px; }
.preparation-detail span { color: var(--erp-text-secondary); font-size: 12px; }
</style>
