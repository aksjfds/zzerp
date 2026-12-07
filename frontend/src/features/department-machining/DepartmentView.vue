<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { WorkshopCatalogPanel } from '@/features/workshop-catalog'
import { useAuthStore } from '@/stores/auth'
import { ProductionDepartmentWorkspace, departmentWorkOrderQuery } from '@/features/production-plans'

const route = useRoute(), auth = useAuthStore()
const catalog = computed(() => route.query.view === 'catalog' && auth.hasPermission(['grinding:workers:manage', 'grinding:processes:manage']))
const queryOrders = departmentWorkOrderQuery('machining')
</script>

<template>
  <ProductionDepartmentWorkspace code="machining" :query-orders="queryOrders" :standalone="catalog" :page-title="catalog ? '工艺与工人' : undefined">
    <WorkshopCatalogPanel v-if="catalog" />
  </ProductionDepartmentWorkspace>
</template>
