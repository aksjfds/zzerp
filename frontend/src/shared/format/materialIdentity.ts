export type MaterialIdentitySource = {
  factory_code?: string
  product_name?: string
  product?: string
  material_no?: string
  material_name?: string
  material?: string
  part_no?: string
  part_name?: string
  version_value?: string
  is_finished?: boolean
}

export const materialIdentityColumns: {
  key: 'factoryCode' | 'name' | 'version'
  label: string
  width?: number
  minWidth?: number
  className?: string
}[] = [
  { key: 'factoryCode', label: '厂编', width: 170, className: 'data-reference' },
  { key: 'name', label: '配件', minWidth: 260, className: 'data-primary' },
  { key: 'version', label: '版本', width: 90 },
]

function splitLabel(label: string) {
  const separator = label.indexOf(' · ')
  return separator < 0 ? { number: '', name: label } : { number: label.slice(0, separator), name: label.slice(separator + 3) }
}

export function materialIdentity(source?: MaterialIdentitySource) {
  if (!source) return { factoryCode: '', name: '', version: '' }
  const product = splitLabel(source.product || '')
  const material = splitLabel(source.material || '')
  const productName = source.product_name ?? product.name
  const materialName = source.material_name ?? source.part_name ?? material.name
  const finished = source.is_finished || materialName === '成品' || !materialName
  return {
    factoryCode: (finished ? source.factory_code || product.number : source.material_no || source.part_no || material.number) || '—',
    name: (finished ? productName : [productName, materialName].filter(Boolean).join('-')) || '—',
    version: source.version_value || '—',
  }
}
