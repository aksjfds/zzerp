<script setup lang="ts">
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('stamp')
</script>

<template>
  <ProductionDepartmentWorkspace code="stamp" :query-orders="queryOrders" separate-handoffs />
</template>
