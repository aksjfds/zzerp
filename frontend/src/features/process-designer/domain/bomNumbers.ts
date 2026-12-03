import type { BomItem } from './types'

export function splitPartNumber(partNo: string) {
  const value = partNo.trim()
  const suffixStart = value.lastIndexOf('-') + 1
  return { prefix: value.slice(0, suffixStart), suffix: value.slice(suffixStart) }
}

export function nextPartNumber(factoryCode: string, items: BomItem[]): string {
  const prefix = factoryCode.trim()
  if (!prefix) return ''
  const start = `${prefix}-`
  let max = 0n
  for (const item of items) {
    const value = item.part_no.trim()
    if (!value.startsWith(start)) continue
    const suffix = value.slice(start.length)
    if (!/^\d+$/.test(suffix)) continue
    const number = BigInt(suffix)
    if (number > max) max = number
  }
  return `${start}${String(max + 1n).padStart(2, '0')}`
}
