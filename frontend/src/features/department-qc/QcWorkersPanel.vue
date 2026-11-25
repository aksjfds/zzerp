<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { service, getApiErrorDetail } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { DEPARTMENT_WORK_ORDER_OPERATE } from '@/permission/constants'
type Worker = { id: number; name: string; enabled: boolean }
const auth = useAuthStore()
const writable = computed(() => auth.user?.department_code === 'qc' && auth.hasPermission(DEPARTMENT_WORK_ORDER_OPERATE))
const rows = ref<Worker[]>([]), error = ref(''), loading = ref(false), saving = ref(false)
const editing = ref<Partial<Worker>>(), name = ref(''), enabled = ref(true)
let active = true
async function refresh() {
  loading.value = true
  try { const { data } = await service.get<{ data: Worker[] }>('/departments/qc/workers'); if (active) { rows.value = data.data; error.value = '' } }
  catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '工人加载失败' }
  finally { if (active) loading.value = false }
}
function edit(row?: Worker) { error.value = ''; editing.value = row || {}; name.value = row?.name || ''; enabled.value = row?.enabled ?? true }
async function save() {
  if (!writable.value || saving.value || !name.value.trim()) return
  saving.value = true
  try {
    const payload = { name: name.value.trim(), enabled: enabled.value }
    if (editing.value?.id) await service.put(`/departments/qc/workers/${editing.value.id}`, payload)
    else await service.post('/departments/qc/workers', payload)
    if (active) { editing.value = undefined; await refresh() }
  } catch (cause) { if (active) error.value = getApiErrorDetail(cause)?.message || '工人保存失败' }
  finally { saving.value = false }
}
onMounted(refresh)
onBeforeUnmount(() => { active = false })
</script>
<template>
  <section class="qc-workers">
    <header><h2>QC工人管理</h2><div><ElButton :loading="loading" @click="refresh">刷新</ElButton><ElButton v-if="writable" type="primary" @click="edit()">新增工人</ElButton></div></header>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <ElTable :data="rows" v-loading="loading" row-key="id"><ElTableColumn prop="name" label="工人" /><ElTableColumn label="状态"><template #default="{ row }"><ElTag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</ElTag></template></ElTableColumn><ElTableColumn v-if="writable" label="操作"><template #default="{ row }"><ElButton link type="primary" @click="edit(row)">编辑</ElButton></template></ElTableColumn></ElTable>
    <ElDialog :model-value="!!editing" title="工人资料" width="min(420px, 94vw)" align-center :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @close="editing = undefined">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <ElForm label-position="top" :disabled="saving" @submit.prevent="save"><ElFormItem label="姓名" required><ElInput v-model="name" maxlength="100" /></ElFormItem><ElFormItem label="状态"><ElSwitch v-model="enabled" active-text="启用" inactive-text="停用" /></ElFormItem><ElButton type="primary" native-type="submit" :loading="saving">保存</ElButton></ElForm>
    </ElDialog>
  </section>
</template>
<style scoped>
.qc-workers { padding: 24px; border: 1px solid var(--erp-border); border-radius: 12px; background: var(--erp-surface); }
header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; } h2 { margin: 0; font-size: 20px; }
</style>
