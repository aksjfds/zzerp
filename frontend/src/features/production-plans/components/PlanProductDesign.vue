<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { BomEditor, ProcessFlowCanvas } from '@/features/process-designer'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { getApiErrorDetail } from '@/api/request'
import { queryPlanProductDesign } from '../api/plans'
import type { PlanProductDesign } from '../domain/types'

const props = defineProps<{ planId: number; planItemId: number }>()
const design = ref<PlanProductDesign>()
const loading = ref(false)
const error = ref('')
let active = true
let revision = 0
async function load() {
  const current = ++revision
  loading.value = true
  error.value = ''
  try {
    const result = await queryPlanProductDesign(props.planId, props.planItemId)
    if (active && current === revision) design.value = result
  } catch (cause) {
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '计划产品设计加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>
<template>
  <section v-loading="loading" class="design-view">
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <template v-if="design">
      <header><div><h2>{{ design.factory_code }} · {{ design.product_name }}</h2><span class="design-version">{{ design.version_value }}</span></div><ElTag type="info">只读</ElTag></header>
      <BomEditor :model-value="design.bom_items" :factory-code="design.factory_code" :product-name="design.product_name" :version-value="design.version_value" readonly />
      <h3>计划工艺路线</h3><ProcessFlowCanvas :model-value="design.process_flow" :bom-items="design.bom_items" readonly />
    </template>
  </section>
</template>
<style scoped>
.design-view { min-height: 180px; } header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 24px; } h2 { margin: 0; font-size: 20px; } .design-version { color: var(--erp-text-muted); font-size: 13px; } h3 { margin: 32px 0 16px; font-size: 18px; }
</style>
