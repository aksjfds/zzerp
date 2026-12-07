<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorDetail } from '@/api/request'
import DataTableCard from '@/shared/layout/DataTableCard.vue'
import ResizableTable from '@/shared/table/ResizableTable.vue'
import LoadErrorAlert from '@/shared/feedback/LoadErrorAlert.vue'
import {
  createAccount, loadAccounts, setAccountPermissions, setAccountState, updateAccount,
  type AccountDirectory, type AccountPosition, type ManagedAccount, type OperationPermission,
} from './api'

const auth = useAuthStore()
const router = useRouter()
const directory = ref<AccountDirectory>({ accounts: [], departments: [] })
const administratorTab = 'administrator'
const activeTab = ref('')
const isAdministratorTab = computed(() => activeTab.value === administratorTab)
const accountQuery = ref('')
const permissionQuery = ref('')
const loading = ref(false)
const loadError = ref('')
const saving = ref(false)
const actionError = ref('')
const accountDialog = ref(false)
const permissionDialog = ref(false)
const selected = ref<ManagedAccount>()
const draft = reactive({ username: '', name: '', department: '', position: 'clerk' as AccountPosition, password: '' })
const grants = ref<string[]>([])
const workshopGrants = ref<string[]>([])
const targetGrants = ref<string[]>([])
const useDefault = ref(false)
const advancedPermissions = ref(false)
const positions = { administrator: '系统管理员', supervisor: '主管', clerk: '文员' }
const departmentNames = computed(() => new Map(directory.value.departments.map(item => [item.code, item.name])))
const selectedDepartment = computed(() => directory.value.departments.find(item => item.code === selected.value?.account_department))
const selectedWorkshops = computed(() => selectedDepartment.value?.workshops ?? [])
const departmentAccounts = computed(() => directory.value.accounts.filter(account => account.account_department === activeTab.value))
const accountRows = computed(() => isAdministratorTab.value
  ? directory.value.accounts.filter(account => account.is_system)
  : filterAccounts(accountQuery.value))
const permissionRows = computed(() => filterAccounts(permissionQuery.value))
const permissionGroups = computed(() => {
  const groups = new Map<string, OperationPermission[]>()
  for (const permission of selectedDepartment.value?.permissions ?? []) {
    const group = groups.get(permission.group) ?? []
    group.push(permission)
    groups.set(permission.group, group)
  }
  return groups
})
const basicPermissionGroups = computed(() => {
  const selectedCodes = new Set(grants.value)
  const permissions = new Map(selectedDepartment.value?.permissions.map(item => [item.code, item.label]))
  return (selectedDepartment.value?.basic_permission_groups ?? []).map(({ label, codes }) => {
    const selectedCount = codes.filter(code => selectedCodes.has(code)).length
    return { label, codes, selectedCount, scope: codes.map(code => permissions.get(code)) }
  })
})

function departmentName(account: ManagedAccount) {
  return departmentNames.value.get(account.account_department ?? '') ?? '—'
}

function filterAccounts(query: string) {
  const keyword = query.trim().toLowerCase()
  return departmentAccounts.value.filter(account => [account.username, account.name, departmentName(account), positions[account.position]]
    .some(value => value.toLowerCase().includes(keyword)))
}

async function refresh() {
  if (loading.value || saving.value) return
  loading.value = true
  loadError.value = ''
  try {
    directory.value = await loadAccounts()
    if (!isAdministratorTab.value && !departmentNames.value.has(activeTab.value)) {
      activeTab.value = directory.value.departments[0]?.code ?? administratorTab
    }
  }
  catch (error) { loadError.value = getApiErrorDetail(error)?.message || '无法加载账户' }
  finally { loading.value = false }
}

function replaceAccount(account: ManagedAccount) {
  const index = directory.value.accounts.findIndex(item => item.id === account.id)
  if (index < 0) directory.value.accounts.push(account)
  else directory.value.accounts.splice(index, 1, account)
}

function editAccount(account?: ManagedAccount) {
  selected.value = account
  actionError.value = ''
  Object.assign(draft, {
    username: account?.username ?? '',
    name: account?.name ?? '',
    department: account ? '' : activeTab.value,
    position: 'clerk',
    password: '',
  })
  accountDialog.value = true
}

async function saveAccount() {
  const account = selected.value
  const name = draft.name.trim()
  const username = draft.username.trim()
  const password = draft.password.trim()
  const minimum = account?.is_system ? 12 : 8
  if (!name) {
    actionError.value = '请填写姓名'
    return
  }
  if (!account && (!draft.department || !/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(username))) {
    actionError.value = '请选择部门并填写有效用户名'
    return
  }
  if ((!account || password) && password.length < minimum) {
    actionError.value = `密码至少需要 ${minimum} 个字符`
    return
  }
  await save(async () => {
    const result = account
      ? await updateAccount(account.id, { name, password: password || null, revision: account.revision })
      : await createAccount({ username, name, department: draft.department, position: draft.position, password })
    replaceAccount(result)
    accountDialog.value = false
    draft.password = ''
    ElMessage.success(account ? '账户已更新' : '账户已创建')
    if (account?.is_system && password) {
      auth.clearSession()
      await router.replace({ path: '/login', query: { entry: 'administrator' } })
    } else if (account?.is_system && auth.user) {
      auth.user.name = result.name
    }
  })
}

async function save(action: () => Promise<void>, showMessage = false) {
  if (saving.value) return
  saving.value = true
  actionError.value = ''
  try { await action() }
  catch (error) {
    actionError.value = getApiErrorDetail(error)?.message || '操作未能保存'
    if (showMessage) ElMessage.error(actionError.value)
  } finally { saving.value = false }
}

async function changeState(account: ManagedAccount) {
  await save(async () => {
    if (account.enabled) {
      try {
        await ElMessageBox.confirm(
          `停用 ${account.name}（${account.username}）后，当前登录会话将失效。`,
          '停用账户',
          { type: 'warning', confirmButtonText: '确认停用', cancelButtonText: '取消' },
        )
      } catch {
        return
      }
    }
    replaceAccount(await setAccountState(account, !account.enabled))
    ElMessage.success(account.enabled ? '账户已停用' : '账户已启用')
  }, true)
}

function editPermissions(account: ManagedAccount) {
  selected.value = account
  grants.value = [...account.permissions]
  workshopGrants.value = [...(account.workshop_codes ?? [])]
  targetGrants.value = [...(account.execution_target_codes ?? [])]
  useDefault.value = account.uses_default_permissions
  advancedPermissions.value = false
  actionError.value = ''
  permissionDialog.value = true
}

function updatePermissionGroup(codes: string[], checked: boolean) {
  const selectedCodes = new Set(grants.value)
  for (const code of codes) {
    if (checked) selectedCodes.add(code)
    else selectedCodes.delete(code)
  }
  grants.value = [...selectedCodes]
  useDefault.value = false
}

function restoreDefaults() {
  const position = selected.value?.position
  if (!selectedDepartment.value || (position !== 'supervisor' && position !== 'clerk')) return
  grants.value = [...selectedDepartment.value[position]]
  useDefault.value = true
}

async function savePermissions() {
  const account = selected.value
  if (!account) return
  await save(async () => {
    const workshops = account.department_code && account.position === 'clerk' ? workshopGrants.value : undefined
    replaceAccount(await setAccountPermissions(account, useDefault.value ? null : grants.value, workshops,
      workshops === undefined ? undefined : targetGrants.value))
    permissionDialog.value = false
    ElMessage.success('权限已保存')
  })
}

onMounted(refresh)
</script>

<template>
  <div class="page-container account-admin">
    <header class="page-heading"><h1>账户管理</h1></header>
    <section v-if="activeTab" class="account-tabs card-motion" aria-label="账户分组">
      <ElTabs v-model="activeTab">
        <ElTabPane label="管理员" :name="administratorTab" />
        <ElTabPane v-for="item in directory.departments" :key="item.code" :label="item.name" :name="item.code" />
      </ElTabs>
    </section>
    <DataTableCard :search="isAdministratorTab ? undefined : accountQuery" search-placeholder="搜索用户名、姓名、部门或岗位"
      @update:search="accountQuery = $event">
      <template #title>{{ isAdministratorTab ? '管理员账户' : '账户管理' }}</template>
      <template #actions>
        <ElButton :loading="loading" :disabled="saving" @click="refresh">刷新</ElButton>
        <ElButton v-if="!isAdministratorTab" type="primary" :disabled="loading || saving || !activeTab" @click="editAccount()">创建账户</ElButton>
      </template>
      <LoadErrorAlert :message="loadError" :loading="loading" @retry="refresh" />
      <ResizableTable v-loading="loading" width-key="admin-accounts" :data="accountRows" row-key="id" stripe>
        <ElTableColumn prop="username" label="用户名" min-width="155" />
        <ElTableColumn prop="name" label="姓名" min-width="140" />
        <ElTableColumn v-if="!isAdministratorTab" label="部门" width="100"><template #default="{ row }">{{ departmentName(row) }}</template></ElTableColumn>
        <ElTableColumn label="岗位" width="108"><template #default="{ row }">{{ positions[(row as ManagedAccount).position] }}</template></ElTableColumn>
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <ElTag :type="!row.enabled ? 'info' : row.has_password ? 'success' : 'warning'" effect="light">
              {{ !row.enabled ? '停用' : row.has_password ? '启用' : '待设置密码' }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="140">
          <template #default="{ row }">
            <ElButton link type="primary" :disabled="saving" @click="editAccount(row)">编辑</ElButton>
            <ElButton v-if="!row.is_system" link :type="row.enabled ? 'warning' : 'success'" :disabled="saving" @click="changeState(row)">{{ row.enabled ? '停用' : '启用' }}</ElButton>
          </template>
        </ElTableColumn>
      </ResizableTable>
    </DataTableCard>
    <DataTableCard v-if="!isAdministratorTab" v-model:search="permissionQuery" search-placeholder="搜索用户名、姓名、部门或岗位">
      <template #title>权限划分</template>
      <template #actions>
        <ElButton :loading="loading" :disabled="saving" @click="refresh">刷新</ElButton>
      </template>
      <ResizableTable v-loading="loading" width-key="admin-permissions" :data="permissionRows" row-key="id" stripe>
        <ElTableColumn prop="username" label="用户名" min-width="155" />
        <ElTableColumn prop="name" label="姓名" min-width="140" />
        <ElTableColumn label="部门" width="100"><template #default="{ row }">{{ departmentName(row) }}</template></ElTableColumn>
        <ElTableColumn label="岗位" width="108"><template #default="{ row }">{{ positions[(row as ManagedAccount).position] }}</template></ElTableColumn>
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <ElTag :type="!row.enabled ? 'info' : row.has_password ? 'success' : 'warning'" effect="light">
              {{ !row.enabled ? '停用' : row.has_password ? '启用' : '待设置密码' }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作权限" min-width="150">
          <template #default="{ row }">{{ row.uses_default_permissions ? '岗位默认' : '自定义' }} · {{ row.permissions.length }} 项</template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="120">
          <template #default="{ row }">
            <ElButton link type="primary" :disabled="saving" @click="editPermissions(row)">分配权限</ElButton>
          </template>
        </ElTableColumn>
      </ResizableTable>
    </DataTableCard>
  </div>
  <ElDialog v-model="accountDialog" :title="selected ? '编辑账户' : '创建账户'" width="min(480px, 94vw)" align-center destroy-on-close :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @closed="draft.password = ''">
    <ElForm label-position="top" @submit.prevent="saveAccount">
      <ElFormItem label="用户名"><ElInput v-model="draft.username" :disabled="Boolean(selected)" maxlength="50" autocomplete="off" /></ElFormItem>
      <ElFormItem label="姓名"><ElInput v-model="draft.name" maxlength="100" /></ElFormItem>
      <div v-if="!selected" class="account-form-row">
        <ElFormItem label="部门">
          <ElSelect v-model="draft.department" placeholder="选择部门">
            <ElOption v-for="item in directory.departments" :key="item.code" :label="item.name" :value="item.code" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="岗位">
          <ElSelect v-model="draft.position">
            <ElOption label="主管" value="supervisor" /><ElOption label="文员" value="clerk" />
          </ElSelect>
        </ElFormItem>
      </div>
      <ElFormItem :label="selected ? '新密码' : '登录密码'">
        <ElInput v-model="draft.password" type="password" show-password autocomplete="new-password" maxlength="100" :placeholder="selected ? '留空保留当前密码' : '至少 8 个字符'" />
      </ElFormItem>
      <p v-if="actionError" class="form-error" role="alert">{{ actionError }}</p>
      <div class="dialog-actions">
        <ElButton :disabled="saving" @click="accountDialog = false">取消</ElButton>
        <ElButton native-type="submit" type="primary" :loading="saving">保存</ElButton>
      </div>
    </ElForm>
  </ElDialog>
  <ElDialog v-model="permissionDialog" title="分配权限" width="min(700px, 94vw)" align-center destroy-on-close :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving">
    <div v-if="selected" class="permission-heading">
      <strong>{{ selected.name }} · {{ departmentName(selected) }} · {{ positions[selected.position] }}</strong>
      <div class="permission-heading-actions">
        <ElTag :type="useDefault ? 'info' : 'primary'">{{ useDefault ? '岗位默认' : '自定义' }} · 已选 {{ grants.length }} 项</ElTag>
        <ElButton :disabled="saving" :aria-pressed="advancedPermissions"
          @click="advancedPermissions = !advancedPermissions">{{ advancedPermissions ? '基础' : '高级' }}</ElButton>
      </div>
    </div>
    <fieldset v-if="selectedDepartment?.execution_targets.length" class="workshop-permissions">
      <legend>节点范围</legend>
      <span v-if="selected?.position === 'supervisor'">本部门所有节点</span>
      <ElCheckboxGroup v-else v-model="targetGrants" class="permission-options" :disabled="saving">
        <ElCheckbox v-for="target in selectedDepartment.execution_targets" :key="target.code" :value="target.code">{{ target.name }}</ElCheckbox>
      </ElCheckboxGroup>
    </fieldset>
    <fieldset v-if="selectedWorkshops.length" class="workshop-permissions">
      <legend>车间范围</legend>
      <span v-if="selected?.position === 'supervisor'">本部门所有车间</span>
      <ElCheckboxGroup v-else v-model="workshopGrants" class="permission-options" :disabled="saving">
        <ElCheckbox v-for="shop in selectedWorkshops" :key="shop.code" :value="shop.code">{{ shop.name }}</ElCheckbox>
      </ElCheckboxGroup>
    </fieldset>
    <div v-if="!advancedPermissions" class="basic-permission-groups" aria-label="按类别分配权限">
      <div v-for="group in basicPermissionGroups" :key="group.label" class="basic-permission">
        <ElCheckbox :model-value="group.selectedCount === group.codes.length" :disabled="saving"
          :indeterminate="group.selectedCount > 0 && group.selectedCount < group.codes.length"
          @change="updatePermissionGroup(group.codes, $event === true)">{{ group.label }}</ElCheckbox>
        <ElTooltip trigger="click" effect="light" placement="top">
          <template #content>
            <ul class="basic-permission-scope">
              <li v-for="(label, index) in group.scope" :key="group.codes[index]">{{ label }}</li>
            </ul>
          </template>
          <ElButton link :aria-label="`查看「${group.label}」包含的操作，已选 ${group.selectedCount} 项，共 ${group.codes.length} 项`">
            {{ group.selectedCount }}/{{ group.codes.length }}
          </ElButton>
        </ElTooltip>
      </div>
    </div>
    <ElCheckboxGroup v-else v-model="grants" class="permission-groups" :disabled="saving" @change="useDefault = false">
      <fieldset v-for="[group, options] in permissionGroups" :key="group">
        <legend>{{ group }}</legend>
        <div class="permission-options">
          <ElCheckbox v-for="item in options" :key="item.code" :value="item.code">{{ item.label }}</ElCheckbox>
        </div>
      </fieldset>
    </ElCheckboxGroup>
    <p v-if="actionError" class="form-error" role="alert">{{ actionError }}</p>
    <template #footer>
      <div class="dialog-actions">
        <ElButton class="restore-permissions" :disabled="saving" @click="restoreDefaults">恢复岗位默认</ElButton>
        <ElButton :disabled="saving" @click="permissionDialog = false">取消</ElButton>
        <ElButton type="primary" :loading="saving" @click="savePermissions">保存权限</ElButton>
      </div>
    </template>
  </ElDialog>
</template>

<style scoped>
.account-admin { padding: clamp(16px, 3vw, 32px); display: grid; gap: 16px; }
.page-heading h1 { margin: 0; font-size: 24px; }
.account-tabs { min-width: 0; padding: 0 16px; border: 1px solid var(--erp-border); border-radius: var(--erp-radius); background: var(--erp-surface); }
.account-tabs :deep(.el-tabs__header) { margin: 0; }
.account-form-row, .permission-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px 16px; }
.permission-heading, .dialog-actions { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; justify-content: space-between; }
.permission-heading-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.basic-permission-groups { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 12px; margin-top: 16px; }
.basic-permission { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-width: 0; padding: 6px 12px; border: 1px solid var(--erp-border); border-radius: 8px; }
.basic-permission :deep(.el-checkbox) { margin: 0; height: auto; min-width: 0; min-height: 32px; }
.basic-permission :deep(.el-checkbox__label) { white-space: normal; line-height: 1.4; }
.basic-permission :deep(.el-button) { flex-shrink: 0; min-height: 32px; color: var(--erp-primary); font-size: 12px; font-variant-numeric: tabular-nums; }
.basic-permission-scope { margin: 4px 0; padding-inline-start: 18px; }
.dialog-actions { justify-content: flex-end; }
.dialog-actions :deep(.el-button + .el-button) { margin: 0; }
.restore-permissions { margin-right: auto; }
.permission-groups { display: grid; gap: 12px; margin-top: 16px; max-height: min(52vh, 500px); overflow: auto; padding: 4px; }
.permission-groups fieldset { border: 1px solid var(--erp-border); border-radius: 8px; padding: 4px 14px 10px; min-width: 0; }
.permission-groups legend { padding-inline: 5px; font-size: 14px; font-weight: 600; line-height: 1.5; }
.workshop-permissions { border: 1px solid var(--erp-border); border-radius: 8px; margin: 14px 0 0; padding: 4px 14px 10px; min-width: 0; }
.workshop-permissions legend { padding-inline: 5px; font-size: 14px; font-weight: 600; }
.permission-options :deep(.el-checkbox) { height: auto; min-height: 30px; white-space: normal; margin: 0; }
.form-error { color: var(--el-color-danger); }
@media (max-width: 540px) { .permission-options, .basic-permission-groups { grid-template-columns: 1fr; } }
</style>
