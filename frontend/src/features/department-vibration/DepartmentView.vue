<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('vibration')
</script>

<template>
  <ProductionDepartmentWorkspace code="vibration" :query-orders="queryOrders" />
</template>
