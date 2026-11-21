/** 共享知识点名称与模糊搜索；实际 DAG 关系仍使用稳定 kc_id。 */
import { get } from './api.js'

export const FALLBACK_NODES = [
  { kc_id: 'kc_bayes_formula', name: '贝叶斯公式', chapter: 1, depends_on: ['kc_conditional_probability', 'kc_total_probability'] },
  { kc_id: 'kc_bayes', name: '贝叶斯公式', chapter: 1, depends_on: ['kc_conditional_probability', 'kc_total_probability'] },
  { kc_id: 'kc_conditional_probability', name: '条件概率', chapter: 1, depends_on: [] },
  { kc_id: 'kc_total_probability', name: '全概率公式', chapter: 1, depends_on: ['kc_conditional_probability'] },
  { kc_id: 'kc_random_variable', name: '随机变量', chapter: 2, depends_on: [] },
  { kc_id: 'kc_expectation', name: '数学期望', chapter: 4, depends_on: ['kc_random_variable'] },
]

let treeCache = null

export async function loadKnowledgeNodes() {
  if (treeCache) return treeCache
  try {
    const tree = await get('/api/knowledge/tree', { silent: true })
    treeCache = Array.isArray(tree?.nodes) ? tree.nodes : FALLBACK_NODES
  } catch {
    treeCache = FALLBACK_NODES
  }
  return treeCache
}

export function knowledgeLabel(nodes, kcId) {
  return nodes?.find((node) => node.kc_id === kcId)?.name
    || String(kcId || '未标注知识点').replace(/^kc_/, '').replaceAll('_', ' ')
}

function normalized(value) {
  return String(value || '').trim().toLowerCase().replace(/\s+/g, '')
}

export function searchKnowledgeNodes(nodes, query) {
  const wanted = normalized(query)
  if (!wanted) return []
  return (nodes || [])
    .map((node) => {
      const id = normalized(node.kc_id)
      const name = normalized(node.name)
      let score = 0
      if (wanted === id || wanted === name) score = 100
      else if (name.startsWith(wanted) || id.startsWith(wanted)) score = 80
      else if (name.includes(wanted) || wanted.includes(name)) score = 60
      else if (id.includes(wanted) || wanted.includes(id)) score = 40
      return { node, score }
    })
    .filter((item) => item.score > 0)
    .sort((a, b) => b.score - a.score || a.node.chapter - b.node.chapter || a.node.name.localeCompare(b.node.name, 'zh-CN'))
    .map((item) => item.node)
}

export function resolveKnowledgeQuery(nodes, query) {
  const candidates = searchKnowledgeNodes(nodes, query)
  return { selected: candidates[0] || null, candidates }
}
