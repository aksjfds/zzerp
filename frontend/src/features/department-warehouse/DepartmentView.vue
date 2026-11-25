<script setup lang="ts">
import { ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
import { ShipmentsPanel } from '@/features/sales-shipments'
import PageHeader from '@/shared/layout/PageHeader.vue'
import { DepartmentLedgerPanel, HandoffTicketsPanel, PurchasingPanel, WarehousePanel, queryDepartmentLedger } from '@/features/production-plans'

const code = 'warehouse'
const queryWarehouseLedger = (page: number) => queryDepartmentLedger(page, undefined, '/departments/warehouse/ledger')
const auth = useAuthStore()
const warehousePanel = ref<InstanceType<typeof WarehousePanel>>()
const shipments = ref<InstanceType<typeof ShipmentsPanel>>()
const finishedTickets = ref<InstanceType<typeof HandoffTicketsPanel>>()
const warehouseTickets = ref<InstanceType<typeof HandoffTicketsPanel>>()
const purchasingPanel = ref<InstanceType<typeof PurchasingPanel>>()
const warehouseLedger = ref<InstanceType<typeof DepartmentLedgerPanel>>()
const warehouseTab = ref('handoffs')
const operationRevision = ref(0)
function warehouseTabChanged(name: string | number) {
  if (name === 'handoffs') { void warehouseTickets.value?.refresh(); void shipments.value?.refresh() }
  else if (name === 'finished') void finishedTickets.value?.refresh()
  else if (name === 'stock') void warehousePanel.value?.refresh()
  else if (name === 'purchasing') void purchasingPanel.value?.refresh()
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
            <HandoffTicketsPanel ref="warehouseTickets" :key="`warehouse-tickets:${code}:${operationRevision}`" :department-code="code" @changed="warehousePanel?.refresh(); warehouseLedger?.refresh()" />
            <ShipmentsPanel ref="shipments" warehouse @shipped="warehousePanel?.refresh()" />
          </div>
        </ElTabPane>
        <ElTabPane label="成品入仓" name="finished" lazy>
          <HandoffTicketsPanel ref="finishedTickets" :key="`finished-tickets:${operationRevision}`" department-code="finished" @changed="warehousePanel?.refresh(); warehouseLedger?.refresh()" />
        </ElTabPane>
        <ElTabPane label="库存" name="stock" lazy>
          <WarehousePanel ref="warehousePanel" :key="`${code}:${operationRevision}`" :can-dispatch="auth.user?.department_code === code && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE)" @dispatched="warehouseLedger?.refresh()" />
        </ElTabPane>
        <ElTabPane label="采购" name="purchasing" lazy>
          <PurchasingPanel ref="purchasingPanel" :key="`purchase:${code}:${operationRevision}`" @changed="warehousePanel?.refresh(); warehouseLedger?.refresh()" />
        </ElTabPane>
        <ElTabPane label="部门流水" name="ledger" lazy>
          <div class="warehouse-tab-content">
            <div class="department-card"><DepartmentLedgerPanel ref="warehouseLedger" :key="code" :department-code="code" :query-ledger="queryWarehouseLedger" @changed="operationRevision++" /></div>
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
.department-card { min-width: 0; border: 1px solid var(--erp-border); border-radius: 12px; padding: 8px 24px 24px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
.workspace-tabs :deep(.el-tabs__item) { height: 56px; }
@media (max-width: 760px) { .department-page { padding: 24px 16px; }.department-card { padding: 4px 16px 16px; } }
</style>
