<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('assembly')
</script>

<template>
  <ProductionDepartmentWorkspace code="assembly" :query-orders="queryOrders" />
</template>
