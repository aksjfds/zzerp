<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery, OutsourcingPanel } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('outsource')
</script>

<template>
  <ProductionDepartmentWorkspace code="outsource" :query-orders="queryOrders">
    <template #handoffs="{ revision, refreshOrders }">
      <OutsourcingPanel :key="revision" active @changed="refreshOrders" />
    </template>
  </ProductionDepartmentWorkspace>
</template>
