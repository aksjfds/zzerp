<script setup lang="ts">
import { onScopeDispose, reactive, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import { queryWorkshopRecords, type CatalogKind, type WorkshopRecord } from '../api'

const props = defineProps<{ workshops: { code: string; name: string }[] }>()
const workshop = defineModel<string>('workshop')
const worker = defineModel<number>('worker')
const process = defineModel<number>('process')
const options = reactive<Record<CatalogKind, WorkshopRecord[]>>({ workers: [], processes: [] })
const sequence = { workers: 0, processes: 0 }

async function search(kind: CatalogKind, keyword = '') {
  const revision = ++sequence[kind]
  if (!workshop.value) return
  try {
    const data = await queryWorkshopRecords(kind, 1, keyword, true, workshop.value)
    if (revision === sequence[kind]) options[kind] = data.data
  } catch (error) {
    if (revision === sequence[kind]) ElMessage.error(getApiErrorDetail(error)?.message || '无法加载车间档案')
  }
}

watch(workshop, () => {
  worker.value = undefined
  process.value = undefined
  for (const kind of ['workers', 'processes'] as const) {
    options[kind] = []
    void search(kind)
  }
}, { immediate: true })
onScopeDispose(() => { sequence.workers++; sequence.processes++ })
</script>

<template>
  <ElFormItem label="车间" required>
    <ElSelect v-model="workshop" placeholder="选择车间">
      <ElOption v-for="item in props.workshops" :key="item.code" :value="item.code" :label="item.name" />
    </ElSelect>
  </ElFormItem>
  <ElFormItem label="工人" required>
    <ElSelect v-model="worker" filterable remote :disabled="!workshop" :remote-method="(keyword: string) => search('workers', keyword)" placeholder="选择工人">
      <ElOption v-for="item in options.workers" :key="item.id" :value="item.id" :label="item.name" />
    </ElSelect>
  </ElFormItem>
  <ElFormItem label="工艺" required>
    <ElSelect v-model="process" filterable remote :disabled="!workshop" :remote-method="(keyword: string) => search('processes', keyword)" placeholder="选择工艺">
      <ElOption v-for="item in options.processes" :key="item.id" :value="item.id" :label="item.name" />
    </ElSelect>
  </ElFormItem>
</template>
