<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('cnc')
</script>

<template>
  <ProductionDepartmentWorkspace code="cnc" :query-orders="queryOrders" />
</template>
