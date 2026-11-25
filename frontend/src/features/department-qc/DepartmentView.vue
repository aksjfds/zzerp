<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  DepartmentLedgerPanel, DepartmentWorkOrdersPanel, HandoffTicketsPanel, ProductionDepartmentWorkspace,
  QualityPanel, departmentWorkOrderQuery,
} from '@/features/production-plans'
import QcMaterialsPanel from './QcMaterialsPanel.vue'
import { useRoute } from 'vue-router'
import QcWorkerWorkloadPanel from './QcWorkerWorkloadPanel.vue'
import QcWorkersPanel from './QcWorkersPanel.vue'
import QcAssignmentsPanel from './QcAssignmentsPanel.vue'

const route = useRoute()
const catalog = computed(() => route.query.view === 'catalog')
const workers = computed(() => route.query.view === 'workers')
const queryOrders = departmentWorkOrderQuery('qc')
const tab = ref('orders')
const qualityVisible = ref(false)
const historyRevision = ref(0)
const handoffs = ref<InstanceType<typeof HandoffTicketsPanel>>()
const materials = ref<InstanceType<typeof QcMaterialsPanel>>()
const orders = ref<InstanceType<typeof DepartmentWorkOrdersPanel>>()
const ledger = ref<InstanceType<typeof DepartmentLedgerPanel>>()
const assignments = ref<InstanceType<typeof QcAssignmentsPanel>>()

function changed(origin: 'handoffs' | 'materials' | 'ledger' | 'assignments') {
  historyRevision.value += 1
  if (origin !== 'handoffs') void handoffs.value?.refresh()
  if (origin !== 'materials') materials.value?.refresh()
  if (origin !== 'ledger') void ledger.value?.refresh()
  void orders.value?.refresh()
  if (origin !== 'assignments') void assignments.value?.refresh()
}
</script>

<template>
  <ProductionDepartmentWorkspace code="qc" :query-orders="queryOrders" standalone :page-title="catalog ? '工人管理' : workers ? '工人工作情况' : undefined">
    <QcWorkersPanel v-if="catalog" />
    <QcWorkerWorkloadPanel v-else-if="workers" />
    <ElTabs v-else v-model="tab" class="qc-tabs">
      <ElTabPane label="生产安排" name="orders">
        <DepartmentWorkOrdersPanel ref="orders" department-code="qc" :query-orders="queryOrders"
          requires-inspection hide-handoffs readonly-operations />
      </ElTabPane>
      <ElTabPane label="物料交接" name="handoffs">
        <div class="qc-handoffs">
          <div class="quality-actions"><ElButton @click="qualityVisible = true">质检记录</ElButton></div>
          <HandoffTicketsPanel ref="handoffs" department-code="qc" @changed="changed('handoffs')" />
        </div>
      </ElTabPane>
      <ElTabPane label="在部物料" name="materials" lazy>
        <div class="qc-materials">
          <QcAssignmentsPanel ref="assignments" @changed="changed('assignments')" />
          <QcMaterialsPanel ref="materials" @changed="changed('materials')" />
        </div>
      </ElTabPane>
      <ElTabPane label="部门流水" name="ledger" lazy>
        <DepartmentLedgerPanel ref="ledger" department-code="qc" :active="tab === 'ledger'" @changed="changed('ledger')" />
      </ElTabPane>
    </ElTabs>
    <ElDialog v-model="qualityVisible" title="质检记录" width="min(1100px, 96vw)" align-center destroy-on-close>
      <QualityPanel v-if="qualityVisible" :key="historyRevision" />
    </ElDialog>
  </ProductionDepartmentWorkspace>
</template>

<style scoped>
.qc-tabs { min-width: 0; }
.qc-tabs :deep(.el-tabs__header) { padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.qc-tabs :deep(.el-tabs__item) { height: 56px; }
.qc-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
.qc-handoffs { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; }
.quality-actions { display: flex; justify-content: flex-end; }
.qc-materials { display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; }
</style>
