<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('outsource')
</script>

<template>
  <ProductionDepartmentWorkspace code="outsource" :query-orders="queryOrders" />
</template>
