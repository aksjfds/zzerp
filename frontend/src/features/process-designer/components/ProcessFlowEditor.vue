<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import '@logicflow/core/es/index.css'
import '@logicflow/extension/lib/style/index.css'
import { getApiErrorDetail } from '@/api/request'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import { processNodeLegend } from '@/shared/process-flow/appearance'
import { collapseQcWarehouseNodes } from '@/shared/process-flow/qcWarehouseNodes'
import { queryProductionDepartments, type ProductionDepartment } from '@/features/production-departments'
import ProcessFlowCanvas from './ProcessFlowCanvas.vue'
import ProcessNodePalette from './ProcessNodePalette.vue'
import { orderedProcessDepartments } from '../composables/processDepartmentNodes'
import type { BomItem, ProcessFlow } from '../domain/types'

const props = defineProps<{ modelValue: ProcessFlow; bomItems: BomItem[]; readonly?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: ProcessFlow] }>()
const canvas = ref<InstanceType<typeof ProcessFlowCanvas>>()
const departments = ref<ProductionDepartment[]>([])
const departmentNodes = computed(() => orderedProcessDepartments(departments.value))
const loading = ref(false)
const error = ref('')
let active = true
let revision = 0
const placedBomIds = computed(() => props.modelValue.nodes.flatMap(node => node.type === 'part' ? [node.bom_item_id] : []))
const canvasFlow = computed(() => collapseQcWarehouseNodes(props.modelValue).flow)
async function loadDepartments() {
  const current = ++revision
  loading.value = true; error.value = ''
  try {
    const result = await queryProductionDepartments()
    if (active && current === revision) departments.value = result
  } catch (cause) {
    if (active && current === revision) error.value = getApiErrorDetail(cause)?.message || '生产部门加载失败'
  } finally { if (active && current === revision) loading.value = false }
}
function updateFlow(flow: ProcessFlow) { if (!props.readonly) emit('update:modelValue', flow) }
function graphData() { return canvas.value?.getGraphData() ?? props.modelValue }
function focusElement(id?: string) { canvas.value?.focusElement(id) }
function reload(flow: ProcessFlow) {
  canvas.value?.renderFlow(flow); emit('update:modelValue', flow)
}
defineExpose({ focusElement, getGraphData: graphData, reload })
onMounted(loadDepartments)
onBeforeUnmount(() => { active = false; revision += 1 })
</script>

<template>
  <section class="flow-editor">
    <LoadErrorAlert :message="error" :loading="loading" @retry="loadDepartments" />
    <div class="designer-shell card-motion">
      <div class="flow-toolbar">
        <header class="flow-toolbar__header">
          <div class="flow-toolbar__info">
            <h3>流程图</h3>
            <span>{{ canvasFlow.nodes.length }} 个节点 · {{ canvasFlow.edges.length }} 条连线</span>
            <ElTag size="small" :type="readonly ? 'info' : 'primary'">{{ readonly ? '只读查看' : '编辑模式' }}</ElTag>
          </div>
          <div v-if="readonly ? $slots['view-actions'] : $slots.actions" class="flow-toolbar__actions">
            <slot v-if="readonly" name="view-actions" />
            <slot v-else name="actions" :disabled="loading || Boolean(error)" />
          </div>
        </header>
        <ProcessNodePalette v-if="!readonly" :bom-items="bomItems" :department-nodes="departmentNodes" :placed-bom-ids="placedBomIds" :loading="loading" @drag-part="canvas?.dragPart($event)" @add-part="canvas?.addPart($event)" @drag-department="canvas?.dragDepartment($event)" @add-department="canvas?.addDepartment($event)" />
      </div>
      <div class="canvas-stage">
        <ProcessFlowCanvas ref="canvas" :model-value="modelValue" :bom-items="bomItems" :department-nodes="departmentNodes" :readonly="readonly" @update:model-value="updateFlow" />
        <div class="canvas-legend">
          <span v-for="color in processNodeLegend" :key="color.label"><i :style="{ background: color.fill }" />{{ color.label }}</span>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.designer-shell { min-width: 0; border: 1px solid var(--md-outline-variant); border-radius: var(--erp-radius-lg); overflow: hidden; }
@media (max-width: 600px) {
  .designer-shell { border-radius: var(--erp-radius); }
}
.canvas-stage { min-width: 0; background: var(--erp-surface-muted); }
.flow-toolbar { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; padding: 12px 16px; border-bottom: 1px solid var(--erp-border); background: var(--erp-surface); }
.flow-toolbar__header, .flow-toolbar__info, .flow-toolbar__actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.flow-toolbar__header { justify-content: space-between; }
.flow-toolbar__info { color: var(--erp-text-muted); font-size: 12px; }
.flow-toolbar__info h3 { margin: 0; color: var(--erp-text); font-size: 14px; }
.flow-toolbar__actions { margin-left: auto; }
.flow-toolbar__actions :slotted(.el-button) { margin: 0; }
.canvas-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 16px; padding: 12px 16px; border-top: 1px solid var(--erp-border); color: var(--erp-text-muted); background: var(--erp-surface); font-size: 11px; }
.canvas-legend > span { display: flex; align-items: center; gap: 6px; }
.canvas-legend i { width: 10px; height: 10px; border: 1px solid #999; border-radius: 3px; }
</style>
