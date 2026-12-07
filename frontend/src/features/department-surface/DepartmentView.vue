<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { WorkshopCatalogPanel } from '@/features/workshop-catalog'
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery, WorkerPieceworkPanel } from '@/features/production-plans'

const queryOrders = departmentWorkOrderQuery('surface')
const route = useRoute()
const auth = useAuthStore()
const catalog = computed(() => route.query.view === 'catalog' && auth.hasPermission(['grinding:workers:manage', 'grinding:processes:manage']))
const workers = computed(() => route.query.view === 'workers' && auth.hasPermission('grinding:statistics'))
</script>

<template>
  <ProductionDepartmentWorkspace code="surface" :query-orders="queryOrders" :standalone="catalog || workers" :page-title="catalog ? '工艺与工人' : workers ? '工人计件质检' : undefined">
    <WorkshopCatalogPanel v-if="catalog" />
    <WorkerPieceworkPanel v-else-if="workers" />
  </ProductionDepartmentWorkspace>
</template>
