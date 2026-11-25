<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from '@/shared/icons/AppIcon.vue'
import type { ProgressProduct } from '../api/plans'
import { quantityPercentage } from '../domain/progressPresentation'
import MaterialRouteProgress from './MaterialRouteProgress.vue'

const props = defineProps<{ product: ProgressProduct; planId: number; expanded: boolean }>()
defineEmits<{ toggle: []; schedule: [] }>()
const orders = computed(() => props.product.materials.flatMap(material => material.work_orders))
const percentage = computed(() => quantityPercentage(props.product.completed_quantity, props.product.task_quantity))
const regionId = computed(() => `product-route-${props.planId}-${props.product.product_id}`)
const statuses = { draft: '草稿', confirmed: '已确认', cancelled: '已取消', completed: '已完成' }
const status = computed(() => orders.value[0] ? statuses[orders.value[0].plan_status] : '—')
</script>

<template>
  <article class="product-tree" :class="{ 'is-expanded': expanded }">
    <header class="product-heading">
      <ElProgress class="product-fill" :percentage="percentage" :stroke-width="80" :show-text="false" color="var(--erp-success-soft)" aria-hidden="true" />
      <h3><button type="button" class="product-toggle" :aria-expanded="expanded" :aria-controls="regionId" :aria-label="`${product.factory_code} ${product.product_name}，成品入仓${product.completed_quantity}件，目标${product.task_quantity}件，进度${percentage}%`" @click="$emit('toggle')"><AppIcon name="arrow" class="toggle-icon" /><span class="product-identity"><strong>{{ product.factory_code }} · {{ product.product_name }}</strong><span>订单 {{ product.order_quantity }}<span class="meta-divider">/</span>生产 {{ product.task_quantity }}<span class="meta-divider">·</span>{{ product.materials.length }} 项物料<span class="meta-divider">·</span><span class="completed-quantity">成品入仓 {{ product.completed_quantity }} / {{ product.task_quantity }}</span></span></span></button></h3>
      <ElButton type="primary" plain :disabled="!orders.length" @click="$emit('schedule')">排产</ElButton>
      <ElTag class="plan-status" type="info" effect="plain">{{ status }}</ElTag>
    </header>
    <div v-if="expanded" :id="regionId" class="product-routes" role="region" :aria-label="`${product.factory_code} ${product.product_name}生产路线`">
      <MaterialRouteProgress v-for="material in product.materials" :key="material.material_node_id" :material="material" />
      <ElEmpty v-if="!product.materials.length" :description="product.task_quantity ? '暂无路线节点' : '无需生产，订单使用成品库存抵扣'" :image-size="56" />
    </div>
  </article>
</template>

<style scoped>
.product-tree { min-width: 0; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); box-shadow: var(--erp-shadow-sm); }
.product-tree.is-expanded { border-color: var(--erp-border-strong); }
.product-heading { position: relative; isolation: isolate; overflow: hidden; border-radius: 11px; display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 24px; padding: 16px 20px; min-width: 0; }
.is-expanded .product-heading { border-radius: 11px 11px 0 0; }
h3 { min-width: 0; margin: 0; }
.product-toggle { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 48px; padding: 4px; border: 0; border-radius: 8px; color: var(--erp-text); background: transparent; text-align: left; font: inherit; cursor: pointer; transition: transform 150ms ease-out; }
.product-toggle:hover { transform: translateY(-1px); }.product-toggle:active { transform: scale(.98); }
.product-toggle:focus-visible { outline: 2px solid var(--erp-focus); outline-offset: 2px; }
.toggle-icon { color: var(--erp-primary); transition: transform 150ms ease-out; }.is-expanded .toggle-icon { transform: rotate(90deg); }
.product-identity { display: grid; gap: 6px; min-width: 0; }.product-identity > strong { font-size: 16px; line-height: 1.5; font-weight: 600; overflow-wrap: anywhere; }.product-identity > span { font-size: 12px; line-height: 1.5; color: var(--erp-text-secondary); font-weight: 400; font-variant-numeric: tabular-nums; }.meta-divider { margin: 0 8px; color: var(--erp-text-muted); }
.completed-quantity { color: var(--erp-success-strong); font-weight: 600; overflow-wrap: anywhere; }
.product-fill { position: absolute; inset: 0; z-index: -1; pointer-events: none; }
.product-fill :deep(.el-progress-bar), .product-fill :deep(.el-progress-bar__outer) { height: 100% !important; }
.product-fill :deep(.el-progress-bar__outer) { background: transparent; border-radius: 0; }
.product-fill :deep(.el-progress-bar__inner) { border-radius: 0; }
.product-routes { min-width: 0; border-top: 1px solid var(--erp-border); padding: 4px 0; background: var(--erp-surface-muted); border-radius: 0 0 12px 12px; }
:deep(.el-progress-bar__inner) { transition: width 150ms ease-out; }
@media (max-width: 900px) { .product-heading { gap: 12px; padding: 12px 16px; } }
@media (max-width: 520px) { .product-heading { grid-template-columns: minmax(0, 1fr) auto; padding: 12px; }.plan-status { grid-column: 1 / -1; justify-self: start; margin-left: 28px; }.product-toggle { gap: 8px; }.meta-divider { margin: 0 4px; } }
@media (prefers-reduced-motion: reduce) { .product-toggle, .toggle-icon, :deep(.el-progress-bar__inner) { transition: none; }.product-toggle:hover, .product-toggle:active { transform: none; } }
</style>
