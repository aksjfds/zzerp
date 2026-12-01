<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import PageHeader from '@/shared/layout/PageHeader.vue'
import { DepartmentTodoPanel, DepartmentLedgerPanel, DepartmentMaterialsPanel, HandoffTicketsPanel, PurchasingPanel, WarehousePanel, queryDepartmentLedger } from '@/features/production-plans'

const todos = ref<InstanceType<typeof DepartmentTodoPanel>>()
async function navigateTodo(name: string) { warehouseTab.value = name; await nextTick(); warehouseTabChanged(name) }
const code = 'warehouse'
const queryWarehouseLedger: typeof queryDepartmentLedger = (page, _department, _path, workOrderId, filters) =>
  queryDepartmentLedger(page, undefined, '/departments/warehouse/ledger', workOrderId, filters)
const auth = useAuthStore()
const warehousePanel = ref<InstanceType<typeof WarehousePanel>>()
const warehouseTickets = ref<InstanceType<typeof HandoffTicketsPanel>>()
const purchasingPanel = ref<InstanceType<typeof PurchasingPanel>>()
const purchaseMaterials = ref<InstanceType<typeof DepartmentMaterialsPanel>>()
const warehouseLedger = ref<InstanceType<typeof DepartmentLedgerPanel>>()
const warehouseTab = ref('handoffs')
const operationRevision = ref(0)
function warehouseTabChanged(name: string | number) {
  todos.value?.refresh()
  if (name === 'handoffs') { void warehouseTickets.value?.refresh(); }
  else if (name === 'stock') void warehousePanel.value?.refresh()
  else if (name === 'purchasing') {
    void purchasingPanel.value?.refresh()
    void purchaseMaterials.value?.refresh()
  }
  else if (name === 'ledger') void warehouseLedger.value?.refresh()
}
</script>

<template>
  <main class="department-page">
    <PageHeader section-name="仓库管理" page-title="仓库工作台" />
    <div class="warehouse-workspace">
      <ElTabs v-model="warehouseTab" class="workspace-tabs warehouse-tabs" @tab-change="warehouseTabChanged">
        <ElTabPane label="物料交接" name="handoffs" lazy>
          <div class="warehouse-tab-content">
            <HandoffTicketsPanel ref="warehouseTickets" :key="`warehouse-tickets:${code}:${operationRevision}`" :department-code="code" @changed="warehousePanel?.refresh(); purchaseMaterials?.refresh(); warehouseLedger?.refresh(); todos?.refresh()" />
          </div>
        </ElTabPane>
        <ElTabPane label="待办处理" name="todos">
          <DepartmentTodoPanel ref="todos" warehouse @navigate="navigateTodo" @changed="warehousePanel?.refresh(); warehouseTickets?.refresh(); warehouseLedger?.refresh()" />
        </ElTabPane>
        <ElTabPane label="库存" name="stock" lazy>
          <WarehousePanel ref="warehousePanel" :key="`${code}:${operationRevision}`" :can-dispatch="auth.user?.department_code === code && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)" @dispatched="purchaseMaterials?.refresh(); warehouseLedger?.refresh(); todos?.refresh()" />
        </ElTabPane>
        <ElTabPane label="采购" name="purchasing" lazy>
          <div class="warehouse-tab-content">
            <PurchasingPanel ref="purchasingPanel" :key="`purchase:${code}:${operationRevision}`" @changed="purchaseMaterials?.refresh(); warehousePanel?.refresh(); warehouseLedger?.refresh(); todos?.refresh()" />
            <DepartmentMaterialsPanel ref="purchaseMaterials" :key="`purchase-materials:${operationRevision}`" department-code="purchase"
              @changed="warehouseTickets?.refresh(); warehousePanel?.refresh(); todos?.refresh()" />
          </div>
        </ElTabPane>
        <ElTabPane label="部门流水" name="ledger" lazy>
          <div class="warehouse-tab-content">
            <DepartmentLedgerPanel ref="warehouseLedger" :key="code" :department-code="code" :query-ledger="queryWarehouseLedger" @changed="operationRevision++; todos?.refresh()" />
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
