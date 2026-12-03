<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { queryProductionDepartments, type ProductionDepartment } from '@/features/production-departments'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import PageHeader from '@/shared/layout/PageHeader.vue'
import DepartmentWorkOrdersPanel from './DepartmentWorkOrdersPanel.vue'
import DepartmentLedgerPanel from './DepartmentLedgerPanel.vue'
import HandoffTicketsPanel from './HandoffTicketsPanel.vue'
import DepartmentMaterialsPanel from './DepartmentMaterialsPanel.vue'
import { useAuthStore } from '@/stores/auth'
import DepartmentTodoPanel from './DepartmentTodoPanel.vue'
import DepartmentStockPanel from './DepartmentStockPanel.vue'
import type { queryDepartmentWorkOrders } from '../api/plans'

const props = defineProps<{
  code: string
  queryOrders: typeof queryDepartmentWorkOrders
  pageTitle?: string
  standalone?: boolean
  separateHandoffs?: boolean
}>()
const auth = useAuthStore()
const stock = ref<InstanceType<typeof DepartmentStockPanel>>()
const department = ref<ProductionDepartment>()
const orders = ref<InstanceType<typeof DepartmentWorkOrdersPanel>>()
const handoffs = ref<InstanceType<typeof HandoffTicketsPanel>>()
const materials = ref<InstanceType<typeof DepartmentMaterialsPanel>>()
const splitMaterials = computed(() => !['stamp', 'purchase'].includes(props.code))
const separate = computed(() => splitMaterials.value || props.separateHandoffs)
const loading = ref(false)
const error = ref('')
const tabPermissions: Record<string, string | string[]> = {
  orders: "department:work-order:view",
  handoffs: ["handoff:view","handoff:history"],
  materials: "material:view",
  todos: ["todo:view","material-request:view"],
  stock: "stock:view",
  ledger: "ledger:view",
}
function canView(name: string) {
  const required = tabPermissions[name]
  return !!required && auth.hasPermission(required)
}
const tab = ref(Object.keys(tabPermissions).find(name => canView(name) && (name !== 'materials' || splitMaterials.value) && (name !== 'handoffs' || separate.value)) ?? '')
const title = computed(() => props.pageTitle || (department.value ? department.value.name + '工作台' : '部门工作台'))
let active = true
let revision = 0

async function load() {
  const current = ++revision
  loading.value = true
  error.value = ''
  try {
    const result = await queryProductionDepartments()
    if (active && current === revision) department.value = result.find(item => item.code === props.code)
  } catch (cause) {
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '部门加载失败'
  } finally {
    if (active && current === revision) loading.value = false
  }
}
function refreshOrders() { void orders.value?.refresh() }
function navigateTodo(name: string) { if (canView(name)) tab.value = name }
function refreshSelectedTab(name: string | number) {
  if (name === 'stock') void stock.value?.refresh()
  if (name === 'handoffs') void handoffs.value?.refresh()
  else if (name === 'materials') void materials.value?.refresh()
  else if (name === 'orders') void orders.value?.refresh()
}
watch(tab, refreshSelectedTab)
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>

<template>
  <main class="department-page">
    <PageHeader section-name="生产执行" :page-title="title" />
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <ElAlert v-if="!department && !loading && !error" type="error" title="生产部门不存在" :closable="false" show-icon />
    <template v-if="department">
      <slot v-if="standalone" />
      <section v-else class="department-execution" v-loading="loading">
        <ElTabs v-model="tab" class="workspace-tabs">
          <ElTabPane v-if="canView('orders')" :label="separate ? '生产安排' : '部门工单与交接'" name="orders" lazy>
            <DepartmentWorkOrdersPanel ref="orders" :department-code="code"
              :requires-inspection="department.requires_inspection" :query-orders="queryOrders" :hide-handoffs="separate" :readonly-operations="splitMaterials" />
          </ElTabPane>
          <ElTabPane v-if="separate && canView('handoffs')" label="物料交接" name="handoffs" lazy>
            <HandoffTicketsPanel ref="handoffs" :department-code="code" />
            <slot name="handoffs" :refresh-orders="refreshOrders" />
          </ElTabPane>
          <ElTabPane v-if="splitMaterials && canView('materials')" label="在部物料" name="materials" lazy>
            <DepartmentMaterialsPanel ref="materials" :department-code="code" />
          </ElTabPane>
          <ElTabPane v-if="canView('todos')" label="待办处理" name="todos" lazy>
            <DepartmentTodoPanel :visible="tab === 'todos'" @navigate="navigateTodo" />
          </ElTabPane>
          <ElTabPane v-if="canView('stock')" label="库存" name="stock" lazy><DepartmentStockPanel ref="stock" /></ElTabPane>
          <slot name="tabs" :tab="tab" :refresh-orders="refreshOrders" />
          <ElTabPane v-if="canView('ledger')" label="部门流水" name="ledger" lazy :disabled="loading || !!error">
            <DepartmentLedgerPanel :department-code="code" :active="tab === 'ledger'" />
          </ElTabPane>
        </ElTabs>
      </section>
    </template>
  </main>
</template>

<style scoped>
.department-page { min-width: 0; max-width: 100%; padding: 32px; box-sizing: border-box; }
.workspace-tabs :deep(.el-tabs__item) { height: 56px; }
.department-execution :deep(.el-tabs__header) { padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.department-execution :deep(.el-tabs__nav-wrap::after) { display: none; }
@media (max-width: 760px) { .department-page { padding: 24px 16px; } }
</style>
