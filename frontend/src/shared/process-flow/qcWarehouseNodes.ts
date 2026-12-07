import type { FlowEdge, FlowNode, FlowPoint, ProcessFlow } from './types'

type DepartmentNode = Extract<FlowNode, { type: 'department' }>

export type QcWarehouseAttachment = {
  warehouse: DepartmentNode
  edge: FlowEdge
  qcPosition: FlowPoint
  nodeIndex: number
  edgeIndex: number
}

export function qcWarehouseAttachment(properties: Record<string, unknown> | undefined) {
  return properties?.qcWarehouse as QcWarehouseAttachment | undefined
}

function withSource(edge: FlowEdge, sourceId: string): FlowEdge {
  const prefix = `${edge.source_node_id}_`
  return {
    ...edge,
    source_node_id: sourceId,
    source_anchor_id: edge.source_anchor_id?.startsWith(prefix)
      ? `${sourceId}_${edge.source_anchor_id.slice(prefix.length)}` : undefined,
  }
}

export function projectQcWarehouseNodes(flow: ProcessFlow, merge = true) {
  const attachments = new Map<string, QcWarehouseAttachment>()
  const visibleNodeIds = new Map<string, string>()
  if (!merge) return { flow, attachments, visibleNodeIds }

  const byId = new Map(flow.nodes.map((node, index) => [node.id, { node, index }]))
  const incomingCount = new Map<string, number>()
  const outgoing = new Map<string, { edge: FlowEdge; index: number }[]>()
  flow.edges.forEach((edge, index) => {
    incomingCount.set(edge.target_node_id, (incomingCount.get(edge.target_node_id) ?? 0) + 1)
    const edges = outgoing.get(edge.source_node_id) ?? []
    edges.push({ edge, index })
    outgoing.set(edge.source_node_id, edges)
  })

  for (const qc of flow.nodes) {
    if (qc.type !== 'department' || qc.department_code !== 'qc') continue
    const exits = outgoing.get(qc.id)
    const entry = exits?.[0]
    if (exits?.length !== 1 || !entry) continue
    const target = byId.get(entry.edge.target_node_id)
    if (!target) continue
    const warehouse = target.node
    if (warehouse.type !== 'department' || !['warehouse', 'finished'].includes(warehouse.department_code)
      || incomingCount.get(warehouse.id) !== 1
      || outgoing.get(warehouse.id)?.some(({ edge }) => edge.target_node_id === qc.id)) continue
    attachments.set(qc.id, {
      warehouse, edge: entry.edge, qcPosition: { x: qc.x, y: qc.y },
      nodeIndex: target.index, edgeIndex: entry.index,
    })
    visibleNodeIds.set(warehouse.id, qc.id)
  }

  if (!attachments.size) return { flow, attachments, visibleNodeIds }
  const internalEdges = new Set([...attachments.values()].map(({ edge }) => edge.id))
  return {
    attachments, visibleNodeIds,
    flow: {
      ...flow,
      nodes: flow.nodes.filter(node => !visibleNodeIds.has(node.id)),
      edges: flow.edges.flatMap(edge => {
        if (internalEdges.has(edge.id)) return []
        const source = visibleNodeIds.get(edge.source_node_id)
        return [source ? withSource(edge, source) : edge]
      }),
    },
  }
}

function reserveId(used: Set<string>, preferred: string) {
  let id = preferred
  for (let index = 1; used.has(id); index++) id = `${preferred}:${index}`
  used.add(id)
  return id
}

function insertAt<T>(items: T[], positions: { item: T; index: number }[]) {
  positions.sort((left, right) => left.index - right.index)
  for (const { item, index } of positions) items.splice(index, 0, item)
  return items
}

export function expandQcWarehouseNodes(flow: ProcessFlow, attachments: ReadonlyMap<string, QcWarehouseAttachment>): ProcessFlow {
  if (!attachments.size) return flow
  const used = new Set([...flow.nodes, ...flow.edges].map(item => item.id))
  const nodes: { item: FlowNode; index: number }[] = []
  const edges: { item: FlowEdge; index: number }[] = []
  const warehouseIds = new Map<string, string>()

  for (const qc of flow.nodes) {
    const attachment = attachments.get(qc.id)
    if (!attachment || qc.type !== 'department' || qc.department_code !== 'qc') continue
    const { warehouse, edge, qcPosition, nodeIndex, edgeIndex } = attachment
    const original = edge.source_node_id === qc.id
    const baseId = qc.id.slice(0, 70)
    const warehouseId = reserveId(used, original ? warehouse.id : `${baseId}:store`)
    const edgeId = reserveId(used, original ? edge.id : `${baseId}:store-link`)
    const move = (point: FlowPoint) => ({ x: point.x + qc.x - qcPosition.x, y: point.y + qc.y - qcPosition.y })
    nodes.push({
      index: original ? nodeIndex : flow.nodes.length + nodes.length,
      item: {
        ...warehouse, ...move(warehouse), id: warehouseId,
        label_position: warehouse.label_position && move(warehouse.label_position),
        operation_owner_id: warehouse.operation_owner_id === edge.source_node_id ? qc.id : warehouse.operation_owner_id,
      },
    })
    const targetAnchor = edge.target_anchor_id?.startsWith(`${warehouse.id}_`)
      ? `${warehouseId}_${edge.target_anchor_id.slice(warehouse.id.length + 1)}` : undefined
    edges.push({
      index: original ? edgeIndex : flow.edges.length + edges.length,
      item: {
        ...withSource(edge, qc.id), id: edgeId, target_node_id: warehouseId, target_anchor_id: targetAnchor,
        start_point: edge.start_point && move(edge.start_point), end_point: edge.end_point && move(edge.end_point),
        label_position: edge.label_position && move(edge.label_position), points: edge.points?.map(move),
      },
    })
    warehouseIds.set(qc.id, warehouseId)
  }

  return {
    ...flow,
    nodes: insertAt([...flow.nodes], nodes),
    edges: insertAt(flow.edges.map(edge => {
      const source = warehouseIds.get(edge.source_node_id)
      return source ? withSource(edge, source) : edge
    }), edges),
  }
}
