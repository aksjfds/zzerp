<script setup lang="ts">
import { ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import PageHeader from '@/shared/layout/PageHeader.vue'
import { DepartmentTodoPanel, DepartmentLedgerPanel, DepartmentMaterialsPanel, HandoffTicketsPanel, PurchasingPanel, WarehousePanel, queryDepartmentLedger } from '@/features/production-plans'

function navigateTodo(name: string) { if (canView(name)) warehouseTab.value = name }
const code = 'warehouse'
const queryWarehouseLedger: typeof queryDepartmentLedger = (page, _department, _path, workOrderId, filters) =>
  queryDepartmentLedger(page, undefined, '/departments/warehouse/ledger', workOrderId, filters)
const auth = useAuthStore()
const warehousePanel = ref<InstanceType<typeof WarehousePanel>>()
const warehouseTickets = ref<InstanceType<typeof HandoffTicketsPanel>>()
const purchasingPanel = ref<InstanceType<typeof PurchasingPanel>>()
const purchaseMaterials = ref<InstanceType<typeof DepartmentMaterialsPanel>>()
const tabPermissions: Record<string, string | string[]> = {
  handoffs: ["handoff:view","handoff:history"],
  todos: ["todo:view","material-request:view"],
  stock: "stock:view",
  purchasing: "purchase:view",
  ledger: "ledger:view",
}
function canView(name: string) {
  const required = tabPermissions[name]
  return !!required && auth.hasPermission(required)
}
const warehouseTab = ref(Object.keys(tabPermissions).find(name => canView(name)) ?? '')
watch(warehouseTab, name => {
  if (name === 'handoffs') void warehouseTickets.value?.refresh()
  else if (name === 'stock') void warehousePanel.value?.refresh()
  else if (name === 'purchasing') {
    void purchasingPanel.value?.refresh()
    void purchaseMaterials.value?.refresh()
  }
})
</script>

<template>
  <main class="department-page">
    <PageHeader section-name="仓库管理" page-title="仓库工作台" />
    <div class="warehouse-workspace">
      <ElTabs v-model="warehouseTab" class="workspace-tabs warehouse-tabs">
        <ElTabPane v-if="canView('handoffs')" label="物料交接" name="handoffs" lazy>
          <div class="warehouse-tab-content">
            <HandoffTicketsPanel ref="warehouseTickets" :department-code="code" />
          </div>
        </ElTabPane>
        <ElTabPane v-if="canView('todos')" label="待办处理" name="todos" lazy>
          <DepartmentTodoPanel warehouse :visible="warehouseTab === 'todos'" @navigate="navigateTodo" />
        </ElTabPane>
        <ElTabPane v-if="canView('stock')" label="库存" name="stock" lazy>
          <WarehousePanel ref="warehousePanel" :can-dispatch="auth.user?.department_code === code && auth.hasPermission('warehouse:issue')" :can-manual-stock="auth.hasPermission('warehouse:manual-stock')" />
        </ElTabPane>
        <ElTabPane v-if="canView('purchasing')" label="采购" name="purchasing" lazy>
          <div class="warehouse-tab-content">
            <PurchasingPanel ref="purchasingPanel" @changed="purchaseMaterials?.refresh()" />
            <DepartmentMaterialsPanel ref="purchaseMaterials" department-code="purchase" @changed="purchasingPanel?.refresh()" />
          </div>
        </ElTabPane>
        <ElTabPane v-if="canView('ledger')" label="部门流水" name="ledger" lazy>
          <div class="warehouse-tab-content">
            <DepartmentLedgerPanel :department-code="code" :query-ledger="queryWarehouseLedger" :active="warehouseTab === 'ledger'" />
          </div>
        </ElTabPane>
      </ElTabs>
    </div>
  </main>
</template>

<style scoped>
.department-page { min-width: 0; max-width: 100%; padding: 32px; box-sizing: border-box; }
.warehouse-workspace { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; min-width: 0; width: 100%; }
.warehouse-workspace :deep(.el-pagination) { max-width: 100%; overflow-x: auto; }
.warehouse-tabs { min-width: 0; }.warehouse-tab-content { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; min-width: 0; }
.warehouse-tabs :deep(.el-tabs__header) { padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.warehouse-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }

.workspace-tabs :deep(.el-tabs__item) { height: 56px; }
@media (max-width: 760px) { .department-page { padding: 24px 16px; } }
</style>
