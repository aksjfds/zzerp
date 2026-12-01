import type LogicFlow from '@logicflow/core'
import { rebasePolylineEndpoints } from './routePolyline'

export const PROCESS_FLOW_MIN_CANVAS_SCALE = 0.02

export function refreshProcessEdgeEndpoints(lf: LogicFlow, changedNodes?: ReadonlySet<string>) {
  lf.graphModel.edges.forEach((edge) => {
    if (changedNodes && !changedNodes.has(edge.sourceNodeId) && !changedNodes.has(edge.targetNodeId)) return
    const startPoint = edge.getBeginAnchor(
      edge.sourceNode,
      edge.targetNode,
      edge.sourceAnchorId,
    )
    const endPoint = edge.getEndAnchor(edge.targetNode, edge.targetAnchorId)
    if (!startPoint || !endPoint) return
    if (startPoint.x === edge.startPoint.x && startPoint.y === edge.startPoint.y
      && endPoint.x === edge.endPoint.x && endPoint.y === edge.endPoint.y) return
    const start = { x: startPoint.x, y: startPoint.y }
    const end = { x: endPoint.x, y: endPoint.y }
    const pointsList = rebasePolylineEndpoints(edge.pointsList, start, end, edge.sourceAnchorId, edge.targetAnchorId)
    edge.updateAttributes({
      startPoint: start,
      endPoint: end,
      pointsList: pointsList ?? [],
    })
    edge.initPoints()
  })
}
