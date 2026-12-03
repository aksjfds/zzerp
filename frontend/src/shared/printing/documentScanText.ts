import { maxQrTextBytes } from './qrCode'

export type DocumentScanField = readonly [label: string, value: string | null | undefined, slotName?: string]

const utf8 = new TextEncoder()
const bytes = (text: string) => utf8.encode(text).length

function compact(value: string, limit: number) {
  const text = value.replace(/\s+/gu, ' ').trim()
  if (bytes(text) <= limit) return text

  let result = '', used = bytes('…')
  for (const character of text) {
    used += bytes(character)
    if (used > limit) break
    result += character
  }
  return `${result}…`
}

export function documentScanText(title: string, number: string, fields: readonly DocumentScanField[], details: readonly string[] = []) {
  const lines = [compact(title, 75), `单号：${compact(number, 80)}`]
  let used = bytes(lines.join('\n'))
  function append(line: string, reserve = 0) {
    const cost = 1 + bytes(line)
    if (used + cost + reserve > maxQrTextBytes) return false
    lines.push(line)
    used += cost
    return true
  }

  const omittedDetails = (count: number) => `另有 ${count} 项，见单据清单`
  const detailsReserve = details.length ? 1 + bytes(omittedDetails(details.length)) : 0
  const omittedFields = '其余信息见单据'
  const fieldsReserve = 1 + bytes(omittedFields)
  let omitted = false
  for (const [label, raw] of fields) {
    const value = raw?.trim()
    if (!value || value === '—' || label === '备注') continue
    if (!append(`${label}：${compact(value, 72)}`, detailsReserve + fieldsReserve)) omitted = true
  }
  if (omitted) append(omittedFields, detailsReserve)

  for (const [index, detail] of details.entries()) {
    const remaining = details.length - index
    if (append(compact(detail, 90), remaining > 1 ? 1 + bytes(omittedDetails(remaining - 1)) : 0)) continue
    append(omittedDetails(remaining))
    break
  }
  return lines.join('\n')
}
