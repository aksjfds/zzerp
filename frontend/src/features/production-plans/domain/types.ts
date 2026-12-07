import type { BomItem, ProcessFlow } from '@/features/process-designer'

export type PlanStatus = 'draft' | 'confirmed' | 'cancelled' | 'completed'
export type PlanAction = 'confirm' | 'unconfirm' | 'complete' | 'cancel'

export type PreparationPart = { part_node_id: string; first_department_node_id: string; plan_quantity: number }
export type PreparationPartDetail = PreparationPart & { completed_quantity: number; part_no: string; part_name: string; first_department_name: string; first_department_code: string }

export type ProductionPlanItemInput = {
  preparation_parts?: PreparationPart[]
  customer_order_item_id?: number
  version: number
  product_id: number
  plan_quantity: number
}

export type ProductionPlanInput = {
  kind: 'order' | 'stock'
  customer_order_id: number | null
  plan_no: string
  items: ProductionPlanItemInput[]
}

export type ProductionPlan = Omit<ProductionPlanInput, 'items'> & {
  customer_id: number | null
  order_date: string | null
  delivery_date: string | null
  can_edit: boolean
  can_delete: boolean
  can_unconfirm: boolean
  items: (Omit<ProductionPlanItemInput, 'preparation_parts' | 'customer_order_item_id'> & {
    plan_item_id: number
    customer_order_item_id: number | null
    order_appearance: string | null
    order_product_name: string | null
    preparation_parts: PreparationPartDetail[]
    order_quantity: number | null
    freeze_note: string | null
    completed_quantity: string
    product_name: string
    factory_code: string
    version_value: string
    customer_code: string
  })[]
  id: number
  customer_name: string
  order_no: string | null
  status: PlanStatus
  revision: number
  confirmed_at: string | null
  confirmed_by: string | null
  completed_at: string | null
  completed_by: string | null
  created_at: string
  updated_at: string
}


export type PlanProductDesign = {
  product_id: number
  version: number
  version_value: string
  product_name: string
  factory_code: string
  customer_code: string
  bom_items: BomItem[]
  process_flow: ProcessFlow
}
