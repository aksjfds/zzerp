import { PROCESS_FLOW_SCHEMA_VERSION, type ProcessFlow } from '@/shared/process-flow/types'
export { PROCESS_FLOW_SCHEMA_VERSION } from '@/shared/process-flow/types'
export type { FlowNodeType, FlowPoint, FlowNode, FlowEdge, ProcessFlow } from '@/shared/process-flow/types'

export type BomItem = {
  id?: number
  product_version?: number
  part_name: string
  part_no: string
  pcs: number
  remark: string
  sort_order?: number
}

export type AssemblyBomItem = {
  node_id: string
  department_name: string
  assembly_no: string
  assembly_name: string
  components: Pick<BomItem, 'part_no' | 'part_name' | 'pcs'>[]
}

export type AssemblyBomLabelUpdate = Pick<AssemblyBomItem, 'node_id'> & Partial<Pick<AssemblyBomItem, 'assembly_no' | 'assembly_name'>>

export type ProductFields = {
  customer_id: number | null
  customer_name: string
  product_name: string
  factory_code: string
  customer_code: string
}

export type ProductSummary = ProductFields & {
  id: number
  version: number
  version_value: string
  version_status: ProductVersionStatus
  revision: number
  bom_count: number
  design_ready: boolean
  design_ready_reason: string
  created_at: string
  updated_at: string
}

export function productVersionKey({ id, version }: Pick<ProductSummary, 'id' | 'version'>) {
  return `${id}:${version}`
}

export type EngineeringProduct = ProductFields & {
  id: number
  version: number
  version_value: string
  version_status: ProductVersionStatus
  current_version: number
  revision: number
  base_info_editable: boolean
  version_editable: boolean
  design_ready: boolean
  design_ready_reason: string
  bom_items: BomItem[]
  assembly_bom_items: AssemblyBomItem[]
  process_flow: ProcessFlow
  process_flow_is_draft: boolean
  created_at: string
  updated_at: string
}

export type ProductVersionChoice = { version: number; value: string }
export type ProductVersionStatus = 'draft' | 'published' | 'disabled'
export type ProductVersionAction = 'publish' | 'disable'
export type ProductVersionPlanReference = {
  plan_no: string
  kind: 'order' | 'stock'
  status: 'draft' | 'confirmed' | 'completed' | 'cancelled'
  confirmed_at: string
}
export type ManagedProductVersion = ProductVersionChoice & {
  status: ProductVersionStatus
  source_version: number | null
  change_note: string
  created_at: string
  published_at: string | null
  disabled_at: string | null
  locking_plans: ProductVersionPlanReference[]
}
export const productVersionStatusLabels = { draft: '草稿', published: '已发布', disabled: '已停用' } as const
export type ProductEditSection = 'base' | 'bom' | 'assembly' | 'flow'

export type CreateProductPayload = ProductFields & { version_value: string; bom_items: BomItem[] }

export type ProductForm = ProductFields & {
  version: number | null
  version_value: string
  revision: number | null
  bom_items: BomItem[]
  assembly_bom_items: AssemblyBomItem[]
  process_flow: ProcessFlow
  process_flow_is_draft: boolean
}

export const EMPTY_FLOW = (): ProcessFlow => ({
  schema_version: PROCESS_FLOW_SCHEMA_VERSION,
  nodes: [],
  edges: [],
})
