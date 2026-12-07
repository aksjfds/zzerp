<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  DepartmentTodoPanel, DepartmentStockPanel, DepartmentLedgerPanel, DepartmentWorkOrdersPanel, HandoffTicketsPanel, ProductionDepartmentWorkspace,
  QualityPanel, departmentWorkOrderQuery,
} from '@/features/production-plans'
import QcMaterialsPanel from './QcMaterialsPanel.vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import QcWorkerWorkloadPanel from './QcWorkerWorkloadPanel.vue'
import { WorkshopCatalogPanel } from '@/features/workshop-catalog'

const stock = ref<InstanceType<typeof DepartmentStockPanel>>()
function navigateTodo(name: string) { if (canView(name)) tab.value = name }
const route = useRoute()
const catalog = computed(() => route.query.view === 'catalog' && auth.hasPermission(['grinding:workers:manage', 'grinding:processes:manage']))
const workers = computed(() => route.query.view === 'workers' && auth.hasPermission('qc:workers:statistics'))
const queryOrders = departmentWorkOrderQuery('qc')
const auth = useAuthStore()
const tabPermissions: Record<string, string | string[]> = {
  orders: "department:work-order:view",
  handoffs: ["handoff:view","handoff:history"],
  materials: "material:view",
  todos: ["todo:view","material-request:view"],
  stock: "stock:view",
  quality: "qc:history",
  ledger: "ledger:view",
}
function canView(name: string) {
  const required = tabPermissions[name]
  return !!required && auth.hasPermission(required)
}
const tab = ref(Object.keys(tabPermissions).find(name => canView(name)) ?? '')
const handoffs = ref<InstanceType<typeof HandoffTicketsPanel>>()
const materials = ref<InstanceType<typeof QcMaterialsPanel>>()
const scrapMaterials = ref<InstanceType<typeof QcMaterialsPanel>>()
const orders = ref<InstanceType<typeof DepartmentWorkOrdersPanel>>()
const history = ref<InstanceType<typeof QualityPanel>>()

watch(tab, name => {
  if (name === 'orders') void orders.value?.refresh()
  else if (name === 'handoffs') void handoffs.value?.refresh()
  else if (name === 'materials') { void materials.value?.refresh(); void scrapMaterials.value?.refresh() }
  else if (name === 'quality') void history.value?.refresh()
  else if (name === 'stock') void stock.value?.refresh()
})
</script>

<template>
  <ProductionDepartmentWorkspace code="qc" :query-orders="queryOrders" standalone :page-title="catalog ? '工艺与工人' : workers ? '工人工作情况' : undefined">
    <WorkshopCatalogPanel v-if="catalog" />
    <QcWorkerWorkloadPanel v-else-if="workers" />
    <template v-else>
    <ElTabs v-model="tab" class="qc-tabs">
      <ElTabPane v-if="canView('orders')" label="生产安排" name="orders" lazy>
        <DepartmentWorkOrdersPanel ref="orders" department-code="qc" :query-orders="queryOrders"
          requires-inspection hide-handoffs readonly-operations />
      </ElTabPane>
      <ElTabPane v-if="canView('handoffs')" label="物料交接" name="handoffs" lazy>
        <div class="qc-handoffs">
          <HandoffTicketsPanel ref="handoffs" department-code="qc" />
        </div>
      </ElTabPane>
      <ElTabPane v-if="canView('materials')" label="在部物料" name="materials" lazy>
        <div class="qc-materials">
          <QcMaterialsPanel ref="materials" @changed="scrapMaterials?.refresh()" />
          <QcMaterialsPanel ref="scrapMaterials" scrap @changed="materials?.refresh()" />
        </div>
      </ElTabPane>
      <ElTabPane v-if="canView('todos')" label="待办处理" name="todos" lazy>
        <DepartmentTodoPanel :visible="tab === 'todos'" @navigate="navigateTodo" />
      </ElTabPane>
      <ElTabPane v-if="canView('stock')" label="库存" name="stock" lazy><DepartmentStockPanel ref="stock" /></ElTabPane>
      <ElTabPane v-if="canView('quality')" label="质检记录" name="quality" lazy><QualityPanel ref="history" /></ElTabPane>
      <ElTabPane v-if="canView('ledger')" label="部门流水" name="ledger" lazy>
        <DepartmentLedgerPanel department-code="qc" :active="tab === 'ledger'" />
      </ElTabPane>
    </ElTabs>
    </template>
  </ProductionDepartmentWorkspace>
</template>

<style scoped>
.qc-tabs { min-width: 0; }
.qc-tabs :deep(.el-tabs__header) { padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.qc-tabs :deep(.el-tabs__item) { height: 56px; }
.qc-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.qc-handoffs { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; }
.qc-materials { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; }
</style>
