<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { PLAN_PERMISSIONS } from '@/permission/constants'
import { getApiErrorDetail } from '@/api/request'
import AppIcon from '@/shared/icons/AppIcon.vue'
import { saveProductSchedule, type ProgressProduct, type WorkOrderSchedule, type ProductScheduleItem } from '../api/plans'
import { quantityPercentage } from '../domain/progressPresentation'
import MaterialRouteProgress from './MaterialRouteProgress.vue'

const props = defineProps<{ product: ProgressProduct; planId: number; expanded: boolean }>()
const emit = defineEmits<{ toggle: []; scheduled: [updates: WorkOrderSchedule[]] }>()
const orders = computed(() => props.product.materials.flatMap(material => material.work_orders))
const auth = useAuthStore()
const editing = ref(false), saving = ref(false), draftDates = ref<Record<number, string | null>>({})
let originals: ProductScheduleItem[] = [], active = true
const schedulable = computed(() => orders.value.filter(order => order.department_code !== 'warehouse'))
const canSchedule = computed(() => !auth.user?.department_code && auth.hasPermission(PLAN_PERMISSIONS.edit) && !!schedulable.value.length && schedulable.value.every(order => order.plan_status === 'confirmed'))
onBeforeUnmount(() => { active = false })
function startScheduling() {
  if (!canSchedule.value || saving.value) return
  originals = schedulable.value.map(order => ({ id: order.id, scheduled_date: order.scheduled_date, expected_revision: order.schedule_revision }))
  draftDates.value = Object.fromEntries(originals.map(order => [order.id, order.scheduled_date]))
  editing.value = true
  if (!props.expanded) emit('toggle')
}
function changeDate(id: number, date: string | null) {
  if (!editing.value || saving.value || !canSchedule.value) return
  const order = schedulable.value.find(item => item.id === id)
  if (!order) return
  const targets = date === null ? [id] : order.schedule_following_ids
  for (const target of targets) draftDates.value[target] = date
}
async function saveSchedule() {
  if (!editing.value || saving.value || !canSchedule.value) return
  saving.value = true
  try {
    const updates = await saveProductSchedule(props.planId, props.product.product_id, originals.map(order => ({ ...order, scheduled_date: draftDates.value[order.id] ?? null })))
    if (active) { emit('scheduled', updates); editing.value = false }
  } catch (cause) {
    if (active) ElMessage.error(getApiErrorDetail(cause)?.message || '排产保存失败')
  } finally { if (active) saving.value = false }
}
const percentage = computed(() => quantityPercentage(props.product.completed_quantity, props.product.plan_quantity))
const completedLabel = computed(() => props.product.preparation_type === 'parts' ? '配件完成' : '成品入仓')
const regionId = computed(() => `product-route-${props.planId}-${props.product.product_id}`)
const statuses = { draft: '草稿', confirmed: '已确认', cancelled: '已取消', completed: '已完成' }
const status = computed(() => orders.value[0] ? statuses[orders.value[0].plan_status] : '—')
</script>

<template>
  <article class="product-tree progress-tree-surface" :class="{ 'is-expanded': expanded }">
    <header class="product-heading">
      <ElProgress class="progress-tree-fill" :percentage="percentage" :stroke-width="80" :show-text="false" color="var(--erp-success-soft)" aria-hidden="true" />
      <h3><button type="button" class="product-toggle progress-tree-motion" :aria-expanded="expanded" :aria-controls="regionId" :aria-label="`${product.factory_code} ${product.product_name}，${completedLabel}${product.completed_quantity}件，目标${product.plan_quantity}件，进度${percentage}%`" @click="$emit('toggle')"><AppIcon name="arrow" class="toggle-icon" /><span class="product-identity"><strong>{{ product.factory_code }} · {{ product.product_name }}</strong><span><template v-if="!product.preparation_type">订单数 {{ product.order_quantity }}<span class="meta-divider">/</span></template>{{ product.preparation_type === 'parts' ? '计划数（配件合计）' : '计划数' }} {{ product.plan_quantity }}<span class="meta-divider">·</span>{{ product.materials.length }} 项物料<span class="meta-divider">·</span><span class="completed-quantity">{{ completedLabel }} {{ product.completed_quantity }} / {{ product.plan_quantity }}</span></span></span></button></h3>
      <ElButton v-if="canSchedule" type="primary" :plain="!editing" :loading="saving" @click="editing ? saveSchedule() : startScheduling()">{{ editing ? '保存' : '排产' }}</ElButton>
      <ElTag class="plan-status" type="info" effect="plain">{{ status }}</ElTag>
    </header>
    <div v-if="expanded" :id="regionId" class="product-routes" role="region" :aria-label="`${product.factory_code} ${product.product_name}生产路线`">
      <MaterialRouteProgress v-for="material in product.materials" :key="material.material_node_id" :material="material" :editing="editing && canSchedule" :saving="saving" :dates="draftDates" @date-changed="changeDate" />
      <ElEmpty v-if="!product.materials.length" description="暂无路线节点" :image-size="56" />
    </div>
  </article>
</template>

<style scoped>
.product-tree.is-expanded { border-color: var(--erp-border-strong); }
.product-heading { position: relative; isolation: isolate; overflow: hidden; border-radius: 11px; display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 24px; padding: 16px 20px; min-width: 0; }
.is-expanded .product-heading { border-radius: 11px 11px 0 0; }
h3 { min-width: 0; margin: 0; }
.product-toggle { display: flex; align-items: center; gap: 12px; width: 100%; min-height: 48px; padding: 4px; border: 0; border-radius: 8px; color: var(--erp-text); background: transparent; text-align: left; font: inherit; cursor: pointer; }
.product-toggle:focus-visible { outline: 2px solid var(--erp-focus); outline-offset: 2px; }
.toggle-icon { color: var(--erp-primary); transition: transform 150ms ease-out; }.is-expanded .toggle-icon { transform: rotate(90deg); }
.product-identity { display: grid; gap: 6px; min-width: 0; }.product-identity > strong { font-size: 16px; line-height: 1.5; font-weight: 600; overflow-wrap: anywhere; }.product-identity > span { font-size: 12px; line-height: 1.5; color: var(--erp-text-secondary); font-weight: 400; font-variant-numeric: tabular-nums; }.meta-divider { margin: 0 8px; color: var(--erp-text-muted); }
.completed-quantity { color: var(--erp-success-strong); font-weight: 600; overflow-wrap: anywhere; }
.product-routes { min-width: 0; border-top: 1px solid var(--erp-border); padding: 4px 0; background: var(--erp-surface-muted); border-radius: 0 0 12px 12px; }
@media (max-width: 900px) { .product-heading { gap: 12px; padding: 12px 16px; } }
@media (max-width: 520px) { .product-heading { grid-template-columns: minmax(0, 1fr) auto; padding: 12px; }.plan-status { grid-column: 1 / -1; justify-self: start; margin-left: 28px; }.product-toggle { gap: 8px; }.meta-divider { margin: 0 4px; } }
@media (prefers-reduced-motion: reduce) { .toggle-icon { transition: none; } }
</style>
<style scoped src="./progressTree.css"></style>
