/** 知识点依赖图的纯函数布局与聚焦算法；不访问 DOM 或网络。 */

export const GRAPH_NODE_WIDTH = 148
export const GRAPH_NODE_HEIGHT = 46
export const GRAPH_COLUMN_GAP = 72
export const GRAPH_ROW_GAP = 18
export const GRAPH_PADDING_X = 36
export const GRAPH_PADDING_Y = 36

function compareNode(left, right) {
  return Number(left?.chapter || 0) - Number(right?.chapter || 0)
    || String(left?.name || '').localeCompare(String(right?.name || ''), 'zh-CN')
    || String(left?.kc_id || '').localeCompare(String(right?.kc_id || ''), 'en')
}

export function buildKnowledgeGraph(rawNodes = []) {
  const nodes = []
  const byId = new Map()
  const seen = new Set()
  for (const raw of Array.isArray(rawNodes) ? rawNodes : []) {
    const kcId = String(raw?.kc_id || '').trim()
    if (!kcId || seen.has(kcId)) continue
    const node = {
      kc_id: kcId,
      name: String(raw?.name || kcId),
      chapter: Number(raw?.chapter || 0),
      depends_on: Array.isArray(raw?.depends_on) ? raw.depends_on.map(String) : [],
    }
    seen.add(kcId)
    nodes.push(node)
    byId.set(kcId, node)
  }

  const dependencies = new Map(nodes.map((node) => [
    node.kc_id,
    node.depends_on.filter((id) => byId.has(id)),
  ]))
  const dependents = new Map(nodes.map((node) => [node.kc_id, []]))
  const missingDependencies = []
  for (const node of nodes) {
    for (const dependency of node.depends_on) {
      if (!byId.has(dependency)) missingDependencies.push({ source: dependency, target: node.kc_id })
    }
    for (const dependency of dependencies.get(node.kc_id) || []) {
      dependents.get(dependency).push(node.kc_id)
    }
  }
  for (const ids of dependents.values()) ids.sort()

  const indegree = new Map(nodes.map((node) => [node.kc_id, (dependencies.get(node.kc_id) || []).length]))
  const depth = new Map(nodes.map((node) => [node.kc_id, 0]))
  const queue = nodes.filter((node) => indegree.get(node.kc_id) === 0).sort(compareNode)
  while (queue.length) {
    const current = queue.shift()
    for (const childId of dependents.get(current.kc_id) || []) {
      depth.set(childId, Math.max(depth.get(childId) || 0, (depth.get(current.kc_id) || 0) + 1))
      indegree.set(childId, (indegree.get(childId) || 0) - 1)
      if (indegree.get(childId) === 0) {
        queue.push(byId.get(childId))
        queue.sort(compareNode)
      }
    }
  }

  const maxDepth = Math.max(0, ...nodes.map((node) => depth.get(node.kc_id) || 0))
  const columns = Array.from({ length: maxDepth + 1 }, () => [])
  for (const node of nodes) columns[depth.get(node.kc_id) || 0].push(node)
  for (const column of columns) column.sort(compareNode)

  const order = new Map()
  columns.forEach((column, columnIndex) => {
    if (columnIndex > 0) {
      const averageParentOrder = (node) => {
        const values = (dependencies.get(node.kc_id) || [])
          .map((id) => order.get(id))
          .filter((value) => Number.isFinite(value))
        return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : Number.POSITIVE_INFINITY
      }
      column.sort((left, right) => {
        const leftOrder = averageParentOrder(left)
        const rightOrder = averageParentOrder(right)
        if (leftOrder !== rightOrder) return leftOrder - rightOrder
        return compareNode(left, right)
      })
    }
    column.forEach((node, rowIndex) => order.set(node.kc_id, rowIndex))
  })

  const maxRows = Math.max(1, ...columns.map((column) => column.length))
  const width = GRAPH_PADDING_X * 2
    + Math.max(1, columns.length) * GRAPH_NODE_WIDTH
    + Math.max(0, columns.length - 1) * GRAPH_COLUMN_GAP
  const height = GRAPH_PADDING_Y * 2
    + maxRows * GRAPH_NODE_HEIGHT
    + Math.max(0, maxRows - 1) * GRAPH_ROW_GAP

  const layoutNodes = []
  columns.forEach((column, columnIndex) => {
    const usedHeight = column.length * GRAPH_NODE_HEIGHT + Math.max(0, column.length - 1) * GRAPH_ROW_GAP
    const contentHeight = maxRows * GRAPH_NODE_HEIGHT + Math.max(0, maxRows - 1) * GRAPH_ROW_GAP
    const offset = Math.max(0, (contentHeight - usedHeight) / 2)
    column.forEach((node, rowIndex) => {
      layoutNodes.push({
        ...node,
        depth: columnIndex,
        x: GRAPH_PADDING_X + columnIndex * (GRAPH_NODE_WIDTH + GRAPH_COLUMN_GAP),
        y: GRAPH_PADDING_Y + offset + rowIndex * (GRAPH_NODE_HEIGHT + GRAPH_ROW_GAP),
      })
    })
  })

  const layoutById = new Map(layoutNodes.map((node) => [node.kc_id, node]))
  const edges = []
  for (const node of layoutNodes) {
    for (const dependency of dependencies.get(node.kc_id) || []) {
      edges.push({
        id: `${dependency}->${node.kc_id}`,
        source: dependency,
        target: node.kc_id,
        sourceNode: layoutById.get(dependency),
        targetNode: node,
      })
    }
  }
  return {
    nodes: layoutNodes,
    edges,
    byId: layoutById,
    dependencies,
    dependents,
    missingDependencies,
    width,
    height,
  }
}

function neighborhood(graph, startId, radius, adjacency) {
  const allowed = new Set()
  if (!graph.byId.has(startId)) return allowed
  allowed.add(startId)
  let frontier = [startId]
  for (let step = 0; step < radius; step += 1) {
    const next = []
    for (const current of frontier) {
      for (const neighbor of adjacency.get(current) || []) {
        if (allowed.has(neighbor)) continue
        allowed.add(neighbor)
        next.push(neighbor)
      }
    }
    frontier = next
    if (!frontier.length) break
  }
  return allowed
}

/** 聚焦当前节点前后两层，并重新做紧凑分层布局。 */
export function buildFocusGraph(graph, selectedId, radius = 2) {
  if (!graph?.byId?.has(selectedId)) return buildKnowledgeGraph([])
  const upstream = neighborhood(graph, selectedId, radius, graph.dependencies)
  const downstream = neighborhood(graph, selectedId, radius, graph.dependents)
  const allowed = new Set([...upstream, ...downstream])
  return buildKnowledgeGraph((graph.nodes || []).filter((node) => allowed.has(node.kc_id)))
}

/** 返回选中节点的全部前置、全部后继和直接关系。 */
export function relationSets(graph, selectedId) {
  if (!graph?.byId?.has(selectedId)) {
    return { prerequisites: new Set(), dependents: new Set(), directPrerequisites: [], directDependents: [] }
  }
  const prerequisites = neighborhood(graph, selectedId, Number.MAX_SAFE_INTEGER, graph.dependencies)
  prerequisites.delete(selectedId)
  const dependents = neighborhood(graph, selectedId, Number.MAX_SAFE_INTEGER, graph.dependents)
  dependents.delete(selectedId)
  return {
    prerequisites,
    dependents,
    directPrerequisites: [...(graph.dependencies.get(selectedId) || [])],
    directDependents: [...(graph.dependents.get(selectedId) || [])],
  }
}

/** 将错题知识点及其全部前置知识点合并为高亮集合。 */
export function wrongTraceSet(graph, startIds = []) {
  const result = new Set()
  const queue = []
  for (const id of Array.isArray(startIds) ? startIds : []) {
    if (!graph?.byId?.has(id) || result.has(id)) continue
    result.add(id)
    queue.push(id)
  }
  while (queue.length) {
    const current = queue.shift()
    for (const dependency of graph.dependencies.get(current) || []) {
      if (result.has(dependency)) continue
      result.add(dependency)
      queue.push(dependency)
    }
  }
  return result
}
