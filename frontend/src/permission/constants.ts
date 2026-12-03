export const PRODUCT_PERMISSIONS = {
  view: 'engineering:product:view',
  add: 'engineering:product:add',
  edit: 'engineering:product:edit',
  version: 'engineering:product:version',
  versionPublish: 'engineering:product:version-publish',
  versionDisable: 'engineering:product:version-disable',
  bom: 'engineering:product:bom',
  assemblyBom: 'engineering:product:assembly-bom',
  flowEdit: 'engineering:product:flow-edit',
} as const

export const ADMIN_ACCOUNTS = 'admin:accounts:manage'

export const DEPARTMENT_WORK_ORDER_VIEW = 'department:work-order:view'
export const HANDOFF_READ_PERMISSIONS = ['handoff:view', 'handoff:history']
export const DEPARTMENT_WORKSPACE_PERMISSIONS = [
  DEPARTMENT_WORK_ORDER_VIEW, ...HANDOFF_READ_PERMISSIONS, 'material:view', 'todo:view', 'material-request:view',
  'stock:view', 'ledger:view', 'purchase:view', 'qc:history', 'qc:workers:statistics', 'qc:workers:manage',
  'grinding:statistics', 'grinding:workers:manage', 'grinding:processes:manage',
]
export const PROGRESS_VIEW_PERMISSIONS = ['plan:progress', 'handoff:history', 'qc:history', 'stock:view', 'ledger:view', 'outsource:view']
export const DEPARTMENT_REPORT_PREFIXES = {
  issues: 'department-report',
  grinding_workers: 'grinding:report',
  qc_workers: 'qc:report',
  outsource: 'outsource:report',
} as const
export const DEPARTMENT_REPORT_PERMISSIONS = Object.values(DEPARTMENT_REPORT_PREFIXES)
  .flatMap(prefix => [`${prefix}:view`, `${prefix}:export`])

export const PLAN_PERMISSIONS = {
  view: 'plan:view',
  add: 'plan:add',
  edit: 'plan:edit',
  confirm: 'plan:confirm',
  cancel: 'plan:cancel',
  progress: 'plan:progress',
  schedule: 'plan:schedule',
  unconfirm: 'plan:unconfirm',
  complete: 'plan:complete',
  delete: 'plan:delete',
  freeze: 'plan:freeze',
  unfreeze: 'plan:unfreeze',
  report: 'plan:report-export',
  preparationAdd: 'preparation:add',
  preparationEdit: 'preparation:edit',
} as const
