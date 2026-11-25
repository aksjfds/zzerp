<script setup lang="ts">
import PageHeader from '@/shared/layout/PageHeader.vue'
import ShipmentsPanel from './ShipmentsPanel.vue'
</script>
<template>
  <main class="shipments-page">
    <PageHeader section-name="生产协同" page-title="销售出库" />
    <ShipmentsPanel />
  </main>
</template>
<style scoped>
.shipments-page { padding: 32px; min-width: 0; }
@media (max-width: 760px) { .shipments-page { padding: 24px 16px; } }
</style>
