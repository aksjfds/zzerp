<script setup lang="ts">
import { ref } from 'vue'
import PageHeader from '@/shared/layout/PageHeader.vue'
import DepartmentLedgerPanel from '../components/DepartmentLedgerPanel.vue'
import ProductionBoard from '../components/ProductionBoard.vue'
import QualityPanel from '../components/QualityPanel.vue'
import HandoffTicketsPanel from '../components/HandoffTicketsPanel.vue'
import WarehousePanel from '../components/WarehousePanel.vue'
import OutsourcingPanel from '../components/OutsourcingPanel.vue'

const tab = ref('orders')
</script>

<template>
  <main class="department-page">
    <PageHeader section-name="生产协同" page-title="生产进度" />
    <section class="department-card">
      <ElTabs v-model="tab" class="workspace-tabs">
        <ElTabPane label="生产进度" name="orders"><ProductionBoard /></ElTabPane>
        <ElTabPane label="物料交接" name="handoffs" lazy><HandoffTicketsPanel /></ElTabPane>
        <ElTabPane label="委外加工" name="outsourcing" lazy><OutsourcingPanel :active="tab === 'outsourcing'" /></ElTabPane>
        <ElTabPane label="质检记录" name="quality" lazy><QualityPanel /></ElTabPane>
        <ElTabPane label="仓库库存" name="warehouse" lazy><WarehousePanel /></ElTabPane>
        <ElTabPane label="部门流水" name="ledger" lazy><DepartmentLedgerPanel :active="tab === 'ledger'" /></ElTabPane>
      </ElTabs>
    </section>
  </main>
</template>

<style scoped>
.department-page { min-width: 0; max-width: 100%; padding: 32px; box-sizing: border-box; }
.department-card { min-width: 0; border: 1px solid var(--erp-border); border-radius: 12px; padding: 8px 24px 24px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
.workspace-tabs :deep(.el-tabs__item) { height: 56px; }
@media (max-width: 760px) { .department-page { padding: 24px 16px; }.department-card { padding: 4px 16px 16px; } }
</style>
