import type { FlowEdge, ProcessFlow } from './types'

export const QC_WAREHOUSE_LABEL = 'QC入库'

export type QcWarehouseLink = { qcId: string; warehouseId: string; edgeId: string }

function withSource(edge: FlowEdge, sourceId: string): FlowEdge {
  const anchorPrefix = `${edge.source_node_id}_`
  return {
    ...edge,
    source_node_id: sourceId,
    source_anchor_id: edge.source_anchor_id?.startsWith(anchorPrefix)
      ? `${sourceId}_${edge.source_anchor_id.slice(anchorPrefix.length)}` : undefined,
  }
}

export function collapseQcWarehouseNodes(flow: ProcessFlow) {
  const nodes = new Map(flow.nodes.map(node => [node.id, node]))
  const incoming = new Map<string, number>()
  const outgoing = new Map<string, FlowEdge[]>()
  for (const edge of flow.edges) {
    incoming.set(edge.target_node_id, (incoming.get(edge.target_node_id) ?? 0) + 1)
    const edges = outgoing.get(edge.source_node_id) ?? []
    edges.push(edge)
    outgoing.set(edge.source_node_id, edges)
  }
  const links = new Map<string, QcWarehouseLink>()
  for (const node of flow.nodes) {
    if (node.type !== 'department' || node.department_code !== 'warehouse' || !node.operation_owner_id) continue
    const owner = nodes.get(node.operation_owner_id)
    const edges = outgoing.get(node.operation_owner_id)
    if (owner?.type !== 'department' || owner.department_code !== 'qc' || owner.operation_owner_id
      || edges?.length !== 1 || edges[0]?.target_node_id !== node.id || incoming.get(node.id) !== 1) continue
    links.set(owner.id, { qcId: owner.id, warehouseId: node.id, edgeId: edges[0].id })
  }
  if (!links.size) return { flow, links }

  const warehouseSources = new Map([...links.values()].map(link => [link.warehouseId, link.qcId]))
  const internalEdges = new Set([...links.values()].map(link => link.edgeId))
  return {
    links,
    flow: {
      ...flow,
      nodes: flow.nodes.filter(node => !warehouseSources.has(node.id)).map(node => (
        node.type === 'department' && links.has(node.id)
          ? { ...node, department_code: 'warehouse', label: QC_WAREHOUSE_LABEL }
          : node
      )),
      edges: flow.edges.filter(edge => !internalEdges.has(edge.id)).map(edge => {
        const source = warehouseSources.get(edge.source_node_id)
        return source === undefined ? edge : withSource(edge, source)
      }),
    },
  }
}

function reserveId(base: string, used: Set<string>) {
  let id = base
  for (let index = 1; used.has(id); index++) id = `${base}:${index}`
  used.add(id)
  return id
}

export function expandQcWarehouseNodes(flow: ProcessFlow, composites: ReadonlyMap<string, true | QcWarehouseLink>): ProcessFlow {
  if (!composites.size) return flow
  const used = new Set([...flow.nodes, ...flow.edges].map(item => item.id))
  const links = new Map<string, QcWarehouseLink>()
  for (const [qcId, link] of composites) {
    if (link === true || link.qcId !== qcId || link.edgeId === link.warehouseId
      || used.has(link.warehouseId) || used.has(link.edgeId)) continue
    links.set(qcId, link)
    used.add(link.warehouseId)
    used.add(link.edgeId)
  }
  for (const qcId of composites.keys()) {
    if (links.has(qcId)) continue
    const base = qcId.slice(0, 70)
    links.set(qcId, {
      qcId, warehouseId: reserveId(`${base}:warehouse`, used),
      edgeId: reserveId(`${base}:qc-warehouse`, used),
    })
  }

  const internalEdges: FlowEdge[] = []
  const nodes = flow.nodes.flatMap(node => {
    const link = links.get(node.id)
    if (!link || node.type !== 'department') return [node]
    internalEdges.push({
      id: link.edgeId, edge_type: 'polyline', source_node_id: link.qcId, target_node_id: link.warehouseId,
    })
    return [
      { ...node, department_code: 'qc', label: 'QC部', requires_warehouse_receipt: undefined, operation_owner_id: undefined },
      {
        id: link.warehouseId, type: 'department' as const, department_code: 'warehouse', label: '入库', x: node.x, y: node.y,
        operation_owner_id: node.id, requires_warehouse_receipt: true as const,
      },
    ]
  })
  const edges = flow.edges.map(edge => {
    const source = links.get(edge.source_node_id)
    return source ? withSource(edge, source.warehouseId) : edge
  })
  return { ...flow, nodes, edges: [...edges, ...internalEdges] }
}
