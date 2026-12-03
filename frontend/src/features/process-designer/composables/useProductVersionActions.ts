import { onScopeDispose, type ComputedRef } from 'vue'
import type { Router } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getApiErrorDetail } from '@/api/request'
import type { useEngineeringProductsStore } from '../stores/engineeringProducts'
import type { ProductEditSection, ProductForm, ProductVersionAction } from '../domain/types'

type Options = {
  form: ProductForm
  productId: ComputedRef<number | null>
  selectedVersion: ComputedRef<number | undefined>
  versionDirty: ComputedRef<boolean>
  router: Router
  store: ReturnType<typeof useEngineeringProductsStore>
  loadProductVersion: (version?: number) => Promise<boolean>
  reloadVersions: () => Promise<void>
}

export function useProductVersionActions(options: Options) {
  const {
    form,
    loadProductVersion,
    productId,
    reloadVersions,
    router,
    selectedVersion,
    store,
    versionDirty,
  } = options

  let active = true
  onScopeDispose(() => { active = false })

  function replaceMode(mode: 'view' | 'edit', section?: ProductEditSection) {
    return router.replace({
      query: { mode, section, version: form.version ? String(form.version) : undefined },
    })
  }

  async function enterEditMode(section: ProductEditSection) {
    await replaceMode('edit', section)
  }

  async function returnViewMode() {
    if (versionDirty.value) {
      try {
        await ElMessageBox.confirm(
          '当前产品基础信息、BOM 或流程有未保存内容，返回查看会丢失修改，是否继续？',
          '未保存修改',
          {
            type: 'warning',
            confirmButtonText: '返回查看',
            cancelButtonText: '继续编辑',
          },
        )
      } catch {
        return
      }
      if (form.version && !await loadProductVersion(form.version)) return
    }
    await replaceMode('view')
  }

  async function createVersion(versionValue: string, sourceVersion: number, changeNote: string) {
    if (!productId.value || form.revision === null) return false
    if (versionDirty.value) {
      ElMessage.warning('请先保存当前版本中未保存的修改')
      return false
    }
    const id = productId.value
    try {
      const product = await store.createVersion(id, form.revision, versionValue, sourceVersion, changeNote)
      if (active && productId.value === id) {
        ElMessage.success(`已创建草稿 ${product.version_value}`)
        await refreshVersion(product.version)
      }
      return true
    } catch (error) {
      if (active) ElMessage.error(getApiErrorDetail(error)?.message || '创建新版本失败')
      return false
    }
  }

  async function refreshVersion(version?: number) {
    try {
      await Promise.all([loadProductVersion(version), reloadVersions()])
    } catch (error) {
      if (active) ElMessage.error(getApiErrorDetail(error)?.message || '版本列表未能刷新')
    }
  }

  async function changeVersionState(version: number, action: ProductVersionAction) {
    if (!productId.value || form.revision === null) return
    if (versionDirty.value) {
      ElMessage.warning('请先保存当前版本中未保存的修改')
      return
    }
    const id = productId.value
    const displayedVersion = selectedVersion.value
    try {
      await store.changeVersionState(id, version, form.revision, action)
      if (!active || productId.value !== id) return
      ElMessage.success(action === 'publish' ? '版本已发布' : '版本已停用')
      await refreshVersion(displayedVersion)
    } catch (error) {
      if (active) ElMessage.error(getApiErrorDetail(error)?.message || '版本状态未能更新')
    }
  }

  return { createVersion, changeVersionState, enterEditMode, returnViewMode }
}
