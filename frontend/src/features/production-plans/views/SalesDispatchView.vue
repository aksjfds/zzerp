<script setup lang="ts">
import { ref } from 'vue'
import { CustomerOrdersCard } from '@/features/customer-orders'
import { useAuthStore } from '@/stores/auth'
import PageHeader from '@/shared/layout/PageHeader.vue'
import FinishedStocksCard from '../components/FinishedStocksCard.vue'
import SalesDispatchRecordsCard from '../components/SalesDispatchRecordsCard.vue'

const auth = useAuthStore()
const tab = ref('stocks')
</script>
<template>
  <main class="sales-page">
    <PageHeader section-name="业务部" page-title="销售出库" />
    <ElTabs v-model="tab" class="sales-tabs">
      <ElTabPane label="库存" name="stocks"><FinishedStocksCard :refresh-version="0" /></ElTabPane>
      <ElTabPane v-if="auth.hasPermission('order:view')" label="客户订单" name="orders" lazy>
        <CustomerOrdersCard>
          <template v-if="auth.hasPermission('sales:add')" #feedback>
            <ElAlert title="销售出库暂未接入新版订单明细" type="info" :closable="false" />
          </template>
          <template v-if="auth.hasPermission('sales:add')" #order-actions>
            <ElButton link type="primary" disabled title="销售出库暂未接入新版订单明细">销售出库</ElButton>
          </template>
        </CustomerOrdersCard>
        <SalesDispatchRecordsCard :refresh-version="0" />
      </ElTabPane>
    </ElTabs>
  </main>
</template>
<style scoped>
.sales-page { padding: 32px; background: var(--erp-bg); min-width: 0; }
.sales-tabs :deep(.el-tabs__header) { margin: 0 0 24px; padding: 0 16px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
.sales-tabs :deep(.el-tabs__item) { height: 56px; }
.sales-tabs :deep(.el-tabs__nav-wrap::after) { display: none; }
@media (max-width: 760px) { .sales-page { padding: 24px 16px; } }
</style>
