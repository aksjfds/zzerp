<script setup lang="ts">
import { computed, ref, toRaw, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type LogicFlow from '@logicflow/core'
import type { ProductionDepartment } from '@/features/production-departments'
import type { BomItem, ProcessFlow } from '../domain/types'
import { processDepartmentNodeConfig } from '../composables/processDepartmentNodes'
import { useLogicFlowInstance } from '../composables/useLogicFlowInstance'
import { PROCESS_FLOW_GRID_SIZE } from '@/shared/process-flow/appearance'
import { outsourceNodeLabel, outsourceProcesses, type OutsourceProcess } from '@/shared/outsourcing/processes'

const props = defineProps<{ modelValue: ProcessFlow; bomItems: Pick<BomItem, 'id' | 'part_name'>[]; departmentNodes?: ProductionDepartment[]; readonly?: boolean }>()
const emit = defineEmits<{
  'update:modelValue': [flow: ProcessFlow]
}>()
const containerRef = ref<HTMLDivElement>()
const choosingOutsource = ref<{ nodeId: string; process?: OutsourceProcess }>()
const outsourceDialog = computed({
  get: () => !!choosingOutsource.value,
  set: (open: boolean) => { if (!open) choosingOutsource.value = undefined },
})
const partNames = computed(() => new Map(props.bomItems.flatMap(part =>
  part.id === undefined ? [] : [[part.id, part.part_name] as const],
)))
let emittedFlow: ProcessFlow | undefined
const {
  currentFlow, handleKeydown, instance, renderFlow, setReadonly, setOutsourceProcess,
} = useLogicFlowInstance(containerRef, {
  initialFlow: () => props.modelValue, readonly: () => Boolean(props.readonly),
  partNames: () => partNames.value,
  departmentNodes: () => props.departmentNodes ?? [],
  onChange: flow => { emittedFlow = flow; emit('update:modelValue', flow) },
  onConnectionError: message => ElMessage.error(message),
  onChooseOutsourceProcess: (nodeId, process) => { choosingOutsource.value = { nodeId, process } },
})
watch(() => props.readonly, value => {
  setReadonly(Boolean(value))
  if (value) choosingOutsource.value = undefined
})
watch(() => props.modelValue, (flow) => {
  const wasEmitted = toRaw(flow) === emittedFlow
  emittedFlow = undefined
  if (!instance.value || wasEmitted || JSON.stringify(currentFlow()) === JSON.stringify(flow)) return
  renderFlow(flow)
})

function partConfig(part: BomItem): LogicFlow.NodeConfig | undefined {
  if (!part.id || props.readonly) return
  if (currentFlow().nodes.some(node => node.type === 'part' && node.bom_item_id === part.id)) {
    ElMessage.warning('该配件已放入流程图')
    return
  }
  return {
    type: 'part', x: 0, y: 0, text: `${part.part_no} · ${part.part_name}`,
    properties: { bomItemId: part.id, partDisplayName: part.part_name },
  }
}
function dragPart(part: BomItem) {
  const config = partConfig(part)
  if (config) instance.value?.dnd.startDrag(config)
}
function dragDepartment(department: ProductionDepartment) {
  if (!props.readonly) instance.value?.dnd.startDrag(processDepartmentNodeConfig(department))
}
function add(config?: LogicFlow.NodeConfig) {
  const lf = instance.value
  if (!lf || props.readonly || !config) return
  const nodes = lf.graphModel.nodes
  const x = nodes.length ? Math.max(...nodes.map(node => node.x + node.width)) + 3 * PROCESS_FLOW_GRID_SIZE : 0
  const node = lf.addNode({ ...config, x, y: 0 })
  lf.selectElementById(node.id)
  lf.focusOn({ id: node.id })
}
function addPart(part: BomItem) { add(partConfig(part)) }
function addDepartment(department: ProductionDepartment) { add(processDepartmentNodeConfig(department)) }
function focusElement(id?: string) {
  if (id && instance.value?.getModelById(id)) {
    instance.value.selectElementById(id)
    instance.value.focusOn({ id })
  }
}
function confirmOutsourceProcess() {
  const choice = choosingOutsource.value
  if (!choice?.process) return
  setOutsourceProcess(choice.nodeId, choice.process)
  outsourceDialog.value = false
}
defineExpose({ dragPart, addPart, dragDepartment, addDepartment, focusElement, getGraphData: currentFlow, renderFlow })
</script>

<template>
  <div ref="containerRef" class="flow-canvas" :class="{ 'is-readonly': readonly }" @keydown.capture="handleKeydown" />
  <ElDialog v-model="outsourceDialog" title="选择外发工序" width="min(420px, 94vw)" align-center append-to-body>
    <ElSelect v-if="choosingOutsource" v-model="choosingOutsource.process" aria-label="外发工序"
      placeholder="选择外发工序" class="outsource-selector">
      <ElOption v-for="process in outsourceProcesses" :key="process" :value="process" :label="outsourceNodeLabel(process)" />
    </ElSelect>
    <template #footer>
      <ElButton @click="outsourceDialog = false">取消</ElButton>
      <ElButton type="primary" :disabled="!choosingOutsource?.process" @click="confirmOutsourceProcess">确认</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.flow-canvas { position: relative; min-width: 0; height: clamp(540px, calc(100vh - 240px), 800px); background: #fff; touch-action: none; }
.outsource-selector { width: 100%; }
.flow-canvas :deep(.lf-grid > svg) {
  background-color: #fff;
  background-image:
    linear-gradient(#e9e9e9 1px, transparent 1px),
    linear-gradient(90deg, #e9e9e9 1px, transparent 1px),
    linear-gradient(#f5f5f5 1px, transparent 1px),
    linear-gradient(90deg, #f5f5f5 1px, transparent 1px);
  background-size: 50px 50px, 50px 50px, 10px 10px, 10px 10px;
}
.flow-canvas :deep(.lf-edge path),
.flow-canvas :deep(.lf-edge polyline),
.flow-canvas :deep(.lf-node-content > g > rect),
.flow-canvas :deep(.lf-node-content > g > polygon) { vector-effect: non-scaling-stroke; }
.flow-canvas :deep(.lf-anchor) { pointer-events: all; transform: scale(var(--process-node-anchor-scale, 1)); transform-box: fill-box; transform-origin: center; }
.flow-canvas :deep(.process-node-port) { fill: #d9d9d9; stroke: #999; stroke-width: 1; cursor: crosshair; }
.flow-canvas :deep(.process-node-port:hover) { fill: #ff7f0e; stroke: #ff7f0e; }
.flow-canvas.is-readonly { cursor: grab; }
.flow-canvas.is-readonly:active { cursor: grabbing; }
.flow-canvas.is-middle-panning { cursor: grabbing; }
.flow-canvas :deep(.process-selection-box) { position: absolute; z-index: 20; pointer-events: none; border: 1px solid var(--erp-focus); background: color-mix(in srgb, var(--erp-focus) 12%, transparent); }
@media (max-width: 600px) { .flow-canvas { height: 480px; } }
</style>
