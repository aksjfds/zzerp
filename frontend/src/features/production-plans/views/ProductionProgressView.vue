<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import PageHeader from '@/shared/layout/PageHeader.vue'
import DepartmentLedgerPanel from '../components/DepartmentLedgerPanel.vue'
import ProductionBoard from '../components/ProductionBoard.vue'
import QualityPanel from '../components/QualityPanel.vue'
import HandoffTicketCard from '../components/HandoffTicketCard.vue'
import WarehousePanel from '../components/WarehousePanel.vue'
import OutsourcingPanel from '../components/OutsourcingPanel.vue'

const auth = useAuthStore()
const tabPermissions: Record<string, string | string[]> = {
  orders: "plan:progress",
  handoffs: "handoff:history",
  outsourcing: "outsource:view",
  quality: "qc:history",
  warehouse: "stock:view",
  ledger: "ledger:view",
}
function canView(name: string) {
  const required = tabPermissions[name]
  return !!required && auth.hasPermission(required)
}
const tab = ref(Object.keys(tabPermissions).find(name => canView(name)) ?? '')
const route = useRoute()
watch(() => [route.query.planId, route.query.planItemId, route.query.schedule], () => {
  if (canView('orders') && route.query.planId && route.query.planItemId) tab.value = 'orders'
})
</script>

<template>
  <main class="department-page">
    <PageHeader section-name="生产协同" page-title="生产进度" />
      <ElTabs v-model="tab" class="workspace-tabs">
        <ElTabPane v-if="canView('orders')" label="生产计划" name="orders"><ProductionBoard /></ElTabPane>
        <ElTabPane v-if="canView('handoffs')" label="物料交接" name="handoffs" lazy><HandoffTicketCard history /></ElTabPane>
        <ElTabPane v-if="canView('outsourcing')" label="委外加工" name="outsourcing" lazy><OutsourcingPanel :active="tab === 'outsourcing'" /></ElTabPane>
        <ElTabPane v-if="canView('quality')" label="质检记录" name="quality" lazy><QualityPanel /></ElTabPane>
        <ElTabPane v-if="canView('warehouse')" label="仓库库存" name="warehouse" lazy><WarehousePanel /></ElTabPane>
        <ElTabPane v-if="canView('ledger')" label="部门流水" name="ledger" lazy><DepartmentLedgerPanel :active="tab === 'ledger'" /></ElTabPane>
      </ElTabs>
  </main>
</template>

<style scoped>
.department-page { min-width: 0; max-width: 100%; padding: 32px; box-sizing: border-box; }
.workspace-tabs :deep(.el-tabs__header) { margin: 0 0 24px; padding: 0 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.workspace-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.workspace-tabs :deep(.el-tabs__item) { height: 56px; }
@media (max-width: 760px) { .department-page { padding: 24px 16px; }.workspace-tabs :deep(.el-tabs__header) { padding-inline: 16px; } }
</style>
