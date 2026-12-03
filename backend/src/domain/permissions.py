from domain.errors import DomainViolation
from domain.outsourcing import OUTSOURCE_PROCESS_NAMES

PRODUCT_VIEW = "engineering:product:view"
PRODUCT_ADD = "engineering:product:add"
PRODUCT_EDIT = "engineering:product:edit"
PLAN_VIEW = "plan:view"
PLAN_ADD = "plan:add"
PLAN_EDIT = "plan:edit"
PLAN_CONFIRM = "plan:confirm"
PLAN_CANCEL = "plan:cancel"
DEPARTMENT_WORK_ORDER_VIEW = "department:work-order:view"
ADMIN_ACCOUNTS = 'admin:accounts:manage'

HANDOFF_VIEW = 'handoff:view'
HISTORY_VIEW = 'handoff:history'
HANDOFF_CREATE = 'handoff:create'
HANDOFF_CONFIRM = 'handoff:confirm'
HANDOFF_CANCEL = 'handoff:cancel'
HANDOFF_RECEIVE = 'handoff:receive'
DOCUMENT_PRINT = 'document:print'
LEDGER_VIEW = 'ledger:view'
MATERIAL_VIEW = 'material:view'
STOCK_VIEW = 'stock:view'
TODO_VIEW = 'todo:view'
REQUEST_VIEW = 'material-request:view'
REQUEST_CREATE = 'material-request:create'
REQUEST_CANCEL = 'material-request:cancel'
REQUEST_REJECT = 'material-request:reject'
REQUEST_TICKET = 'material-request:ticket'
TRANSFER_CREATE = 'transfer:create'
TRANSFER_CONFIRM = 'transfer:confirm'
COMPONENT_TRANSFER = 'transfer:component'
REPAIR_RECEIVE = 'repair:receive'
REPAIR_RETURN = 'repair:return'
REPAIR_CONFIRM = 'repair:confirm'
REPORT_VIEW = 'department-report:view'
REPORT_EXPORT = 'department-report:export'

QC_RECEIVE = 'qc:receive'
QC_ASSIGN = 'qc:assign'
QC_INSPECT = 'qc:inspect'
QC_REINSPECT = 'qc:reinspect'
QC_REPAIR_ORIGINAL = 'qc:repair-original'
QC_REPAIR_CROSS = 'qc:repair-cross'
QC_GOOD = 'qc:good-issue'
QC_SCRAP = 'qc:scrap-issue'
QC_SCRAP_BATCH = 'qc:scrap-batch'
QC_SCRAP_CONFIRM = 'qc:scrap-confirm'
QC_HISTORY = 'qc:history'
QC_WORKER_STATS = 'qc:workers:statistics'
QC_WORKER_MANAGE = 'qc:workers:manage'

GRIND_ASSIGN = 'grinding:assign'
GRIND_ISSUE = 'grinding:assignment-issue'
GRIND_STATS = 'grinding:statistics'
GRIND_WORKER_MANAGE = 'grinding:workers:manage'
GRIND_PROCESS_MANAGE = 'grinding:processes:manage'

OUTSOURCE_VIEW = 'outsource:view'
OUTSOURCE_PROCESS_PERMISSIONS = {process: f'outsource:{process}' for process in OUTSOURCE_PROCESS_NAMES}
OUTSOURCE_RETURN = 'outsource:return'
OUTSOURCE_REPAIR_SEND = 'outsource:repair-send'
OUTSOURCE_REPAIR_RECEIVE = 'outsource:repair-receive'

WAREHOUSE_ISSUE = 'warehouse:issue'
WAREHOUSE_TRANSFER_RECEIVE = 'warehouse:transfer-receive'
WAREHOUSE_FINISHED_RECEIVE = 'warehouse:finished-receive'
WAREHOUSE_MANUAL = 'warehouse:manual-stock'
WAREHOUSE_SALE_CONFIRM = 'warehouse:sales-confirm'
WAREHOUSE_SALE_CANCEL = 'warehouse:sales-cancel'
PURCHASE_VIEW = 'purchase:view'
PURCHASE_CREATE = 'purchase:create'
PURCHASE_RECEIVE = 'purchase:receive'
PURCHASE_ISSUE = 'purchase:issue'

ORDER_CLOSE = 'order:close'
PLAN_PROGRESS = 'plan:progress'
PLAN_SCHEDULE = 'plan:schedule'
PLAN_UNCONFIRM = 'plan:unconfirm'
PLAN_COMPLETE = 'plan:complete'
PLAN_DELETE = 'plan:delete'
PLAN_FREEZE = 'plan:freeze'
PLAN_UNFREEZE = 'plan:unfreeze'
PLAN_REPORT = 'plan:report-export'
PREPARATION_ADD = 'preparation:add'
PREPARATION_EDIT = 'preparation:edit'
PRODUCT_VERSION = 'engineering:product:version'
PRODUCT_VERSION_PUBLISH = 'engineering:product:version-publish'
PRODUCT_VERSION_DISABLE = 'engineering:product:version-disable'
PRODUCT_BOM = 'engineering:product:bom'
PRODUCT_ASSEMBLY_BOM = 'engineering:product:assembly-bom'
PRODUCT_FLOW_EDIT = 'engineering:product:flow-edit'

REVOKE_PERMISSIONS = {
    'receipt': 'revoke:receipt', 'issue': 'revoke:issue', 'assignment': 'revoke:grinding-assignment',
    'qc_receipt': 'revoke:qc-receipt', 'qc_assignment': 'revoke:qc-assignment', 'inspection': 'revoke:inspection',
    'rework': 'revoke:repair', 'warehouse': 'revoke:warehouse-issue', 'manual_stock': 'revoke:manual-stock',
    'cleanup_receipt': 'revoke:transfer-receipt', 'frozen_receipt': 'revoke:transfer-receipt',
    'outsource': 'revoke:outsource', 'outsource_return': 'revoke:outsource-return',
    'purchase': 'revoke:purchase', 'purchase_receipt': 'revoke:purchase-receipt',
}

PLAN_STATUS_PERMISSIONS = {'confirm': PLAN_CONFIRM, 'unconfirm': PLAN_UNCONFIRM, 'complete': PLAN_COMPLETE}
REPORT_PERMISSIONS = {
    'issues': (REPORT_VIEW, REPORT_EXPORT),
    'grinding_workers': ('grinding:report:view', 'grinding:report:export'),
    'qc_workers': ('qc:report:view', 'qc:report:export'),
    'outsource': ('outsource:report:view', 'outsource:report:export'),
}

DEPARTMENT_NAMES = {
    'engineering': '工程部', 'business': '业务部', 'pmc': 'PMC', 'stamp': '冲压部', 'cnc': 'CNC部',
    'grinding': '磨房', 'outsource': '委外部', 'vibration': '震机部', 'laser': '激光部',
    'assembly': '装配部', 'qc': 'QC部', 'warehouse': '仓库部',
}
MANAGEMENT_ROLES = {'engineering': 'engineer', 'business': 'business', 'pmc': 'planner'}


def require_grant(grants, *required: str) -> None:
    if not any(permission in grants for permission in required):
        raise DomainViolation('permission_denied', '无权办理此操作', status_code=403)
