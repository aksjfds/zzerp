import type LogicFlow from '@logicflow/core'
import { nextProcessNodePosition, processFlowDisplayLabel, processFlowNodeAnchors, processFlowNodeSize } from './appearance'
import { expandQcWarehouseNodes, projectQcWarehouseNodes, qcWarehouseAttachment, type QcWarehouseAttachment } from './qcWarehouseNodes'
import { processRouteNumbers } from './routeNumbers'
import { rebasePolylineEndpoints } from './routePolyline'
import {
  inspectionType,
  PROCESS_FLOW_SCHEMA_VERSION,
  type FlowEdge,
  type FlowNode,
  type FlowPoint,
  type ProcessFlow,
} from './types'

export function toLogicFlowData(
  executionFlow: ProcessFlow,
  partNames: ReadonlyMap<number, string>,
  { flow, attachments } = projectQcWarehouseNodes(executionFlow),
): LogicFlow.GraphConfigData {
  const nodesById = nodeGeometryById(flow.nodes, partNames, attachments)
  const movedNodes = positionAttachedNodes(flow, nodesById)
  const routeNumbers = processRouteNumbers(flow)
  return {
    nodes: flow.nodes.map((node) => ({
      id: node.id,
      type: node.type,
      x: nodesById.get(node.id)!.x,
      y: nodesById.get(node.id)!.y,
      text: node.label_position
        ? { value: node.label, ...node.label_position }
        : node.label,
      zIndex: node.z_index,
      rotate: node.rotation,
      properties: {
        routeNumber: routeNumbers.get(node.id) ?? null,
        ...(node.type === 'part'
          ? { bomItemId: node.bom_item_id, partDisplayName: partNames.get(node.bom_item_id) ?? null }
          : { departmentCode: node.department_code,
              inspectionType: node.inspection_type,
              ...(attachments.has(node.id) ? { qcWarehouse: attachments.get(node.id) } : {}),
              ...(node.department_code === 'warehouse' && (node.requires_warehouse_receipt || node.operation_owner_id)
                ? { requiresWarehouseReceipt: true } : {}) }),
      },
    })),
    edges: flow.edges.map(source => {
      const restored = movedNodes.has(source.source_node_id) || movedNodes.has(source.target_node_id)
      const edge = normalizeEdgeAnchor(restored ? repositionEdge(source, nodesById) : source, nodesById)
      return {
        id: edge.id,
        type: edge.edge_type,
        sourceNodeId: edge.source_node_id,
        targetNodeId: edge.target_node_id,
        sourceAnchorId: edge.source_anchor_id,
        targetAnchorId: edge.target_anchor_id,
        startPoint: edge.start_point,
        endPoint: edge.end_point,
        pointsList: edge.points,
        text: edge.label_position && edge.label
          ? { value: edge.label, ...edge.label_position }
          : edge.label || undefined,
        zIndex: edge.z_index,
      }
    }),
  }
}

export function fromLogicFlowData(data: LogicFlow.GraphData, partNames: ReadonlyMap<number, string>): ProcessFlow {
  const attachments = new Map<string, QcWarehouseAttachment>()
  for (const node of data.nodes) {
    const attachment = qcWarehouseAttachment(node.properties)
    if (attachment) attachments.set(node.id, attachment)
  }
  const nodes = data.nodes.map(toBusinessNode)
  const nodesById = nodeGeometryById(nodes, partNames, attachments)
  const edges = data.edges.map(edge => toBusinessEdge(edge, nodesById))
  const flow = expandQcWarehouseNodes({
    schema_version: PROCESS_FLOW_SCHEMA_VERSION,
    nodes,
    edges,
  }, attachments)
  if (!attachments.size) return flow
  const executionGeometry = nodeGeometryById(flow.nodes, partNames)
  return { ...flow, edges: flow.edges.map(edge => normalizeEdgeAnchor(edge, executionGeometry)) }
}

function toBusinessNode(node: LogicFlow.NodeData): FlowNode {
  const base = {
    id: node.id, x: node.x, y: node.y, label: textValue(node.text),
    label_position: textPosition(node.text), z_index: node.zIndex, rotation: node.rotate,
  }
  const properties = node.properties ?? {}
  if (node.type === 'part' && typeof properties.bomItemId === 'number') {
    return { ...base, type: 'part', bom_item_id: properties.bomItemId }
  }
  if (node.type === 'department' && typeof properties.departmentCode === 'string' && properties.departmentCode) {
    return { ...base, type: 'department', department_code: properties.departmentCode,
      inspection_type: inspectionType(properties.inspectionType),
      ...(properties.departmentCode === 'warehouse' && properties.requiresWarehouseReceipt === true
        ? { requires_warehouse_receipt: true } : {}) }
  }
  throw new Error(`节点类型或来源资料不完整：${node.id}`)
}

function toBusinessEdge(edge: LogicFlow.EdgeData, nodesById: Map<string, NodeGeometry>): FlowEdge {
  return normalizeEdgeAnchor({
    id: edge.id,
    edge_type: 'polyline',
    source_node_id: edge.sourceNodeId,
    target_node_id: edge.targetNodeId,
    source_anchor_id: edge.sourceAnchorId,
    target_anchor_id: edge.targetAnchorId,
    start_point: edge.startPoint,
    end_point: edge.endPoint,
    points: edge.pointsList,
    label: textValue(edge.text) || undefined,
    label_position: textPosition(edge.text),
    z_index: edge.zIndex,
  }, nodesById)
}

function textValue(text: LogicFlow.TextConfig | string | undefined): string {
  return typeof text === 'string' ? text : text?.value ?? ''
}

function textPosition(text: LogicFlow.TextConfig | string | undefined): FlowPoint | undefined {
  return typeof text === 'object' ? { x: text.x, y: text.y } : undefined
}

type NodeGeometry = Parameters<typeof processFlowNodeAnchors>[0]
type NodeAnchor = { id: string; point: FlowPoint }

function nodeGeometryById(nodes: FlowNode[], partNames: ReadonlyMap<number, string>, attachments?: ReadonlyMap<string, QcWarehouseAttachment>) {
  return new Map(nodes.map(node => {
    const label = processFlowDisplayLabel(node.label,
      node.type === 'part' ? partNames.get(node.bom_item_id) : undefined,
      node.type === 'department' ? node.department_code : undefined,
      attachments?.get(node.id)?.warehouse.department_code)
    const { id, x, y } = node
    return [id, { id, x, y, ...processFlowNodeSize(label) }]
  }))
}

function positionAttachedNodes(flow: ProcessFlow, geometry: Map<string, NodeGeometry>) {
  const positions = [...geometry.values()]
  const waiting = new Set(flow.nodes.flatMap(node => {
    if (node.type !== 'department' || !node.operation_owner_id) return []
    const owner = geometry.get(node.operation_owner_id)
    return owner?.x === node.x && owner.y === node.y ? [node.id] : []
  }))
  for (const { warehouse } of projectQcWarehouseNodes(flow).attachments.values()) {
    const target = geometry.get(warehouse.id)!
    if (positions.some(other => other.id !== target.id
      && Math.abs(other.x - target.x) < (other.width + target.width) / 2
      && Math.abs(other.y - target.y) < (other.height + target.height) / 2)) {
      waiting.add(target.id)
    }
  }
  const moved = new Set<string>()
  if (!waiting.size) return moved

  // Previously hidden steps can overlap other nodes when shown separately.
  const next = new Map<string, string>()
  for (const edge of flow.edges) {
    if (waiting.has(edge.target_node_id)) next.set(edge.source_node_id, edge.target_node_id)
  }
  const placed = positions.filter(node => !waiting.has(node.id))
  for (const source of placed) {
    const targetId = next.get(source.id)
    if (!targetId || !waiting.delete(targetId)) continue
    const target = geometry.get(targetId)!
    const positions = [1, 2, 0, 3].map(direction => nextProcessNodePosition(placed, source, target, direction))
    const closest = positions.reduce((best, position) => distance(position, source) < distance(best, source) ? position : best)
    Object.assign(target, closest)
    placed.push(target)
    moved.add(targetId)
  }
  return moved
}

function repositionEdge(edge: FlowEdge, geometry: Map<string, NodeGeometry>): FlowEdge {
  const source = geometry.get(edge.source_node_id)
  const target = geometry.get(edge.target_node_id)
  if (!source || !target) return edge
  const dx = target.x - source.x, dy = target.y - source.y
  const side = Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 1 : 3) : (dy >= 0 ? 2 : 0)
  return { ...edge, source_anchor_id: `${source.id}_${side}`, target_anchor_id: `${target.id}_${(side + 2) % 4}`,
    start_point: undefined, end_point: undefined, points: undefined }
}

function normalizeEdgeAnchor(edge: FlowEdge, nodesById: Map<string, NodeGeometry>): FlowEdge {
  const source = nodesById.get(edge.source_node_id)
  const target = nodesById.get(edge.target_node_id)
  if (!source || !target) return { ...edge }

  const sourceAnchor = resolveAnchor(source, 1, edge.source_anchor_id, edge.start_point)
  const targetAnchor = resolveAnchor(target, 3, edge.target_anchor_id, edge.end_point)
  return {
    ...edge,
    source_anchor_id: sourceAnchor.id,
    target_anchor_id: targetAnchor.id,
    start_point: sourceAnchor.point,
    end_point: targetAnchor.point,
    points: edge.points?.length
      ? rebasePolylineEndpoints(edge.points, sourceAnchor.point, targetAnchor.point, sourceAnchor.id, targetAnchor.id)
      : undefined,
  }
}

function resolveAnchor(
  node: NodeGeometry,
  side: 1 | 3,
  anchorId?: string,
  referencePoint?: FlowPoint,
): { id: string; point: FlowPoint } {
  const anchors = processFlowNodeAnchors(node).map(({ id, x, y }) => ({ id, point: { x, y } }))
  const matched = anchorId ? anchors.find(anchor => anchor.id === anchorId) : undefined
  if (matched) return matched
  if (referencePoint) return nearestAnchor(anchors, referencePoint)
  return anchors[side]!
}

function nearestAnchor(
  anchors: NodeAnchor[],
  point: FlowPoint,
): { id: string; point: FlowPoint } {
  return anchors.reduce((best, anchor) => (
    distance(anchor.point, point) < distance(best.point, point) ? anchor : best
  ))
}

function distance(a: FlowPoint, b: FlowPoint): number {
  return (a.x - b.x) ** 2 + (a.y - b.y) ** 2
}
