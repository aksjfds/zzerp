export const outsourceProcessNames = {
  etching: '蚀字',
  oil_filling: '填油',
  plating: '电镀',
  polishing: '抛光',
  cnc: 'CNC',
  resin_dropping: '滴胶',
  rubber_coating: '包胶',
} as const

export type OutsourceProcess = keyof typeof outsourceProcessNames
export const outsourceProcesses = Object.keys(outsourceProcessNames) as OutsourceProcess[]
export const outsourceNodeLabel = (process: OutsourceProcess) => `外发${outsourceProcessNames[process]}`
export const outsourceProcessOf = (label: string) => outsourceProcesses.find(process => outsourceNodeLabel(process) === label)
export const outsourcePermission = (process: OutsourceProcess) => `outsource:${process}`
