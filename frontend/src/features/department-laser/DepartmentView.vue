<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('laser')
</script>

<template>
  <ProductionDepartmentWorkspace code="laser" :query-orders="queryOrders" />
</template>
