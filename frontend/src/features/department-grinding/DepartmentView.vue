<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { GrindingCatalogPanel } from '@/features/grinding'
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery, WorkerPieceworkPanel } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('grinding')
const route = useRoute()
const catalog = computed(() => route.query.view === 'catalog')
const workers = computed(() => route.query.view === 'workers')
</script>

<template>
  <ProductionDepartmentWorkspace code="grinding" :query-orders="queryOrders" :standalone="catalog || workers" :page-title="catalog ? '工艺与工人' : workers ? '工人计件质检' : undefined">
    <GrindingCatalogPanel v-if="catalog" />
    <WorkerPieceworkPanel v-else-if="workers" />
  </ProductionDepartmentWorkspace>
</template>
