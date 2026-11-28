<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import {
  DepartmentTodoPanel, DepartmentStockPanel, DepartmentLedgerPanel, DepartmentWorkOrdersPanel, HandoffTicketsPanel, ProductionDepartmentWorkspace,
  QualityPanel, departmentWorkOrderQuery,
} from '@/features/production-plans'
import QcMaterialsPanel from './QcMaterialsPanel.vue'
import { useRoute } from 'vue-router'
import QcWorkerWorkloadPanel from './QcWorkerWorkloadPanel.vue'
import QcWorkersPanel from './QcWorkersPanel.vue'

const todos = ref<InstanceType<typeof DepartmentTodoPanel>>()
const stock = ref<InstanceType<typeof DepartmentStockPanel>>()
async function navigateTodo(name: string) { tab.value = name; await nextTick(); changed('handoffs') }
const route = useRoute()
const catalog = computed(() => route.query.view === 'catalog')
const workers = computed(() => route.query.view === 'workers')
const queryOrders = departmentWorkOrderQuery('qc')
const tab = ref('orders')
const historyRevision = ref(0)
const handoffs = ref<InstanceType<typeof HandoffTicketsPanel>>()
const materials = ref<InstanceType<typeof QcMaterialsPanel>>()
const scrapMaterials = ref<InstanceType<typeof QcMaterialsPanel>>()
const orders = ref<InstanceType<typeof DepartmentWorkOrdersPanel>>()
const ledger = ref<InstanceType<typeof DepartmentLedgerPanel>>()

function changed(origin: 'handoffs' | 'materials' | 'ledger' | 'scrap') {
  historyRevision.value += 1
  todos.value?.refresh()
  if (origin !== 'handoffs') void handoffs.value?.refresh()
  if (origin !== 'materials') materials.value?.refresh()
  if (origin !== 'scrap') scrapMaterials.value?.refresh()
  if (origin !== 'ledger') void ledger.value?.refresh()
  void orders.value?.refresh()
}
</script>

<template>
  <ProductionDepartmentWorkspace code="qc" :query-orders="queryOrders" standalone :page-title="catalog ? '工人管理' : workers ? '工人工作情况' : undefined">
    <QcWorkersPanel v-if="catalog" />
    <QcWorkerWorkloadPanel v-else-if="workers" />
    <template v-else>
    <ElTabs v-model="tab" class="qc-tabs" @tab-change="todos?.refresh(); tab === 'stock' && stock?.refresh()">
      <ElTabPane label="生产安排" name="orders">
        <DepartmentWorkOrdersPanel ref="orders" department-code="qc" :query-orders="queryOrders"
          requires-inspection hide-handoffs readonly-operations />
      </ElTabPane>
      <ElTabPane label="物料交接" name="handoffs">
        <div class="qc-handoffs">
          <HandoffTicketsPanel ref="handoffs" department-code="qc" @changed="changed('handoffs')" />
        </div>
      </ElTabPane>
      <ElTabPane label="在部物料" name="materials" lazy>
        <div class="qc-materials">
          <QcMaterialsPanel ref="materials" @changed="changed('materials')" />
          <QcMaterialsPanel ref="scrapMaterials" scrap @changed="changed('scrap')" />
        </div>
      </ElTabPane>
      <ElTabPane label="待办处理" name="todos">
        <DepartmentTodoPanel ref="todos" @navigate="navigateTodo" />
      </ElTabPane>
      <ElTabPane label="仓库库存" name="stock" lazy><DepartmentStockPanel ref="stock" @changed="todos?.refresh()" /></ElTabPane>
      <ElTabPane label="质检记录" name="quality" lazy><QualityPanel v-if="tab === 'quality'" :key="historyRevision" /></ElTabPane>
      <ElTabPane label="部门流水" name="ledger" lazy>
        <DepartmentLedgerPanel ref="ledger" department-code="qc" :active="tab === 'ledger'" @changed="changed('ledger')" />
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
