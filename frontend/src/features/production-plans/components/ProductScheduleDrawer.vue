<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { queryProductionProgress, type ProgressProduct, type WorkOrderSchedule } from '../api/plans'
import WorkOrderProgressCard from './WorkOrderProgressCard.vue'

const props = defineProps<{ planId: number; planNo: string; productId: number; productName: string }>()
const emit = defineEmits<{ close: [] }>()
const product = ref<ProgressProduct>()
const loading = ref(false), error = ref('')
let active = true, revision = 0
async function load() {
  const current = ++revision
  loading.value = true; error.value = ''
  try {
    const result = await queryProductionProgress({ page: 1, plan_id: props.planId })
    if (!active || current !== revision) return
    product.value = result.data.find(plan => plan.production_plan_id === props.planId)?.products.find(item => item.product_id === props.productId)
    if (!product.value) error.value = '未找到该产品的已发布生产安排，请刷新计划后重试'
  } catch (cause) { if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '排产加载失败' }
  finally { if (active && current === revision) loading.value = false }
}
function applySchedule(updates: WorkOrderSchedule[]) {
  const byId = new Map(updates.map(update => [update.id, update]))
  for (const order of product.value?.materials.flatMap(material => material.work_orders) || []) {
    const update = byId.get(order.id)
    if (update) Object.assign(order, update)
  }
}
onMounted(load)
onBeforeUnmount(() => { active = false; revision++ })
</script>

<template>
  <ElDrawer :model-value="true" :title="`排产 · ${planNo} · ${productName}`" size="min(1120px, 96vw)" destroy-on-close @close="emit('close')">
    <LoadErrorAlert :message="error" :loading="loading" @retry="load" />
    <div v-loading="loading">
      <template v-if="!error && product">
        <ElEmpty v-if="!product.materials.length" description="该产品暂无需要排产的工单" />
        <section v-for="material in product.materials" :key="material.material_node_id" class="material-section">
          <h3>{{ material.part_name }}</h3><p>计划数 {{ material.plan_quantity }}</p>
          <div class="route-list"><WorkOrderProgressCard v-for="order in material.work_orders" :key="order.id" :order="order" :scheduling-orders="material.work_orders" compact hide-ledger tree-style @scheduled="applySchedule" /></div>
        </section>
      </template>
    </div>
  </ElDrawer>
</template>

<style scoped>
.route-list { display: grid; gap: 12px; }
.material-section { margin-bottom: 28px; min-width: 0; }
.material-section h3 { margin: 0 0 6px; font-size: 17px; }
.material-section p { margin: 0 0 12px; color: var(--erp-text-secondary); font-size: 13px; }
</style>
