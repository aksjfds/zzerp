<script setup lang="ts">
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import ResizableTable from '@/shared/table/ResizableTable.vue'
import type { AssemblyBomItem } from '../domain/types'

const props = defineProps<{ items: AssemblyBomItem[]; versionValue: string; editable?: boolean; saving?: boolean }>()
const emit = defineEmits<{ 'update:items': [items: AssemblyBomItem[]] }>()

function updateLabel(nodeId: string, field: 'assembly_no' | 'assembly_name', value: string) {
  if (!props.editable || props.saving) return
  emit('update:items', props.items.map(item => item.node_id === nodeId ? { ...item, [field]: value } : item))
}

function componentLabel(item: AssemblyBomItem) {
  return item.components.map(part => `${part.part_no} · ${part.part_name} × ${part.pcs}`).join('、')
}
</script>

<template>
  <DataTableCard>
    <template #title>装配体BOM</template>
    <template v-if="$slots.actions" #actions><slot name="actions" /></template>
    <ResizableTable width-key="engineering.assembly-bom" :data="items" row-key="node_id" empty-text="当前版本的正式流程暂无装配体">
      <ElTableColumn prop="assembly_no" label="厂编" width="170" class-name="data-reference">
        <template #default="{ row, $index }">
          <ElInput v-if="editable" :model-value="row.assembly_no" :disabled="saving" maxlength="200"
            :aria-label="'第 ' + ($index + 1) + ' 行装配体厂编'" @update:model-value="updateLabel(row.node_id, 'assembly_no', $event)" />
          <span v-else>{{ row.assembly_no }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="assembly_name" label="装配体名称" min-width="220" class-name="data-primary">
        <template #default="{ row, $index }">
          <ElInput v-if="editable" :model-value="row.assembly_name" :disabled="saving" maxlength="500"
            :aria-label="'第 ' + ($index + 1) + ' 行装配体名称'" @update:model-value="updateLabel(row.node_id, 'assembly_name', $event)" />
          <span v-else>{{ row.assembly_name }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="版本" width="90"><template #default>{{ versionValue }}</template></ElTableColumn>
      <ElTableColumn prop="department_name" label="生成工序" width="120" />
      <ElTableColumn label="组成配件及用量" min-width="300"><template #default="{ row }">{{ componentLabel(row) }}</template></ElTableColumn>
    </ResizableTable>
  </DataTableCard>
</template>
