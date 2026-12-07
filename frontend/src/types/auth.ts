export type UserProfile = {
  id: number
  username: string
  name: string
  is_system: boolean
  role: string
  department_code?: string | null
  operation_codes: string[]
  workshop_codes: string[] | null
  execution_target_codes: string[] | null
  account_department: string | null
  position: 'administrator' | 'supervisor' | 'clerk'
  permissions: string[]
}

export type LoginPayload = {
  username: string
  password: string
}

export type LoginDepartmentOption = {
  code: string
  name: string
  accounts: { username: string; name: string }[]
}
