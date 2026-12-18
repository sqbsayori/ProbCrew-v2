/** 知识点图谱与教材检索工作台。 */
import { el, mount, qs } from '../../core/dom.js'
import { navigate, register } from '../../core/router.js'
import { get, stream } from '../../core/api.js'
import { endpoint, modelKey } from '../../core/auth.js'
import { qaAvailability } from '../../core/model.js'
import {
  card,
  createAnswerState,
  emptyState,
  evidenceCard,
  notice,
  recordAnswerFrame,
  renderAnswerResult,
  renderMixedMath,
  searchBar,
  skeleton,
} from '../../components/index.js'
import katex from '../../vendor/katex/katex.mjs'
import { knowledgeLabel, resolveKnowledgeQuery, searchKnowledgeNodes } from '../../core/knowledge.js'
import {
  GRAPH_NODE_HEIGHT,
  GRAPH_NODE_WIDTH,
  buildFocusGraph,
  buildKnowledgeGraph,
  relationSets,
  wrongTraceSet,
} from './graph.js'

if (!document.querySelector('link[data-knowledge-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/knowledge/styles.css',
    dataset: { knowledgeStyle: 'true' },
  }))
}

const SVG_NS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/')
const MAX_WRONG_PAGES = 20
const ZOOM_MIN = 0.1
const ZOOM_MAX = 1.6
const ZOOM_STEP = 0.1
const NODE_NAME_LIMIT = 10

const FALLBACK_TREE = {
  nodes: [
    { kc_id: 'kc_semantics', name: '样本空间与事件运算', chapter: 1, depends_on: [] },
    { kc_id: 'kc_conditional_prob', name: '条件概率', chapter: 3, depends_on: ['kc_semantics'] },
    { kc_id: 'kc_bayes', name: '贝叶斯公式', chapter: 3, depends_on: ['kc_conditional_prob'] },
  ],
}

let paintSeq = 0

/** 保留旧导出：只计算起点之外的上溯集合。 */
export function tracePrerequisites(nodes, startIds = []) {
  const index = new Map((nodes || []).map((node) => [node.kc_id, node]))
  const queue = []
  for (const start of startIds) {
    for (const dependency of index.get(start)?.depends_on || []) queue.push(dependency)
  }
  const reachable = new Set()
  const missing = new Set()
  while (queue.length) {
    const id = queue.shift()
    if (reachable.has(id)) continue
    if (!index.has(id)) {
      missing.add(id)
      continue
    }
    reachable.add(id)
    for (const dependency of index.get(id)?.depends_on || []) queue.push(dependency)
  }
  for (const start of startIds) reachable.delete(start)
  return {
    ids: [...reachable].sort(),
    missing: [...missing].sort(),
    unknownStarts: startIds.filter((id) => !index.has(id)).sort(),
  }
}

async function loadTree() {
  try {
    const tree = await get('/api/knowledge/tree', { silent: true })
    if (tree && Array.isArray(tree.nodes)) {
      return { nodes: tree.nodes, live: true, reason: '', counts: tree.counts || null }
    }
    return { nodes: FALLBACK_TREE.nodes, live: false, reason: '返回结构不完整', counts: null }
  } catch (error) {
    return { nodes: FALLBACK_TREE.nodes, live: false, reason: error?.message || '接口暂不可用', counts: null }
  }
}

async function loadWrongKcIds() {
  const ids = new Set()
  let cursor = ''
  for (let page = 0; page < MAX_WRONG_PAGES; page += 1) {
    const query = new URLSearchParams({ limit: '20' })
    if (cursor) query.set('cursor', cursor)
    const body = await get(`/api/me/wrong?${query.toString()}`, { silent: true })
    for (const item of body?.items || []) {
      for (const kcId of item?.kc_ids || []) ids.add(String(kcId))
    }
    cursor = String(body?.next_cursor || '')
    if (!cursor) return { ids: [...ids], complete: true }
  }
  return { ids: [...ids], complete: false }
}

function normalizeTab(value) {
  return String(value || '') === 'search' ? 'search' : 'graph'
}

function normalizeView(value) {
  return String(value || '') === 'focus' ? 'focus' : 'full'
}

function knowledgeHref({ tab = 'graph', kc = '', mode = 'full' } = {}) {
  const query = new URLSearchParams()
  if (tab === 'search') query.set('tab', 'search')
  if (kc) query.set('kc', kc)
  if (mode === 'focus') query.set('view', 'focus')
  const suffix = query.toString()
  return `#/knowledge${suffix ? `?${suffix}` : ''}`
}

function pageSubtitle(tab) {
  return tab === 'search'
    ? '按课程资料检索可核对证据，或按完整名称查找公式与定理。'
    : '浏览课程知识依赖图，查看节点关系、相关公式、课程证据与练习入口。'
}

function knowledgeTabs({ activeTab, hrefFor }) {
  const link = (tab, label) => el('a', {
    class: 'page-standard-tab knowledge-tab',
    href: hrefFor(tab),
    'aria-current': activeTab === tab ? 'page' : null,
    text: label,
  })
  const graph = link('graph', '知识图谱')
  const search = link('search', '教材检索')
  return {
    node: el('nav', { class: 'page-standard-tabs knowledge-tabs', 'aria-label': '知识点视图' }, [graph, search]),
    links: { graph, search },
  }
}

function buildKnowledgeHeader({ tree, tab, feedback, tabs, onSearch }) {
  const actions = el('div', { class: 'knowledge-head__actions' })
  if (tree) {
    const input = el('input', {
      class: 'ui-input knowledge-search__input',
      type: 'search',
      list: 'knowledge-node-options',
      maxlength: '64',
      placeholder: '搜索知识点，例如“贝叶斯”或“条件概率”',
      'aria-label': '搜索知识点',
    })
    const button = el('button', { class: 'button button--primary', type: 'submit', text: '查找' })
    const form = searchBar({
      input,
      action: button,
      onSubmit: (value) => onSearch?.(value),
      className: 'knowledge-search',
    })
    const options = el('datalist', { id: 'knowledge-node-options' }, (tree.nodes || []).map((node) => el('option', {
      value: node.name,
      label: `第${node.chapter}章`,
    })))
    actions.append(el('div', { class: 'knowledge-head__search' }, [form, options, feedback]))
  }
  actions.append(tabs.node)
  return el('header', { class: 'knowledge-head page-standard-head app-sticky-head' }, [
    el('div', { class: 'page-standard-head__copy knowledge-head__copy' }, [
      el('h1', { text: '知识点' }),
      el('p', { text: pageSubtitle(tab) }),
    ]),
    actions,
  ])
}

function loadingPage(tab, kc, mode) {
  const tabs = knowledgeTabs({
    activeTab: tab,
    hrefFor: (target) => knowledgeHref({ tab: target, kc, mode }),
  })
  const feedback = el('p', { class: 'knowledge-search__feedback', role: 'status', 'aria-live': 'polite', hidden: true })
  const header = buildKnowledgeHeader({ tree: null, tab, feedback, tabs, onSearch: () => {} })
  return el('section', { class: 'page-shell knowledge-page' }, [
    header,
    card({ title: '正在加载知识点', body: skeleton({ lines: 4 }) }),
  ])
}

function setFeedback(node, message = '', tone = '') {
  if (!node) return
  node.hidden = !message
  node.textContent = message
  node.dataset.tone = tone
}

function sortedNodeIds(graph, ids) {
  return [...ids]
    .filter((id) => graph.byId.has(id))
    .sort((left, right) => {
      const a = graph.byId.get(left)
      const b = graph.byId.get(right)
      return Number(a?.chapter || 0) - Number(b?.chapter || 0)
        || String(a?.name || '').localeCompare(String(b?.name || ''), 'zh-CN')
    })
}

function nodeChip(graph, id, onSelect) {
  const node = graph.byId.get(id)
  if (!node) return null
  return el('button', {
    class: 'knowledge-chip',
    type: 'button',
    text: node.name,
    title: `查看 ${node.name}`,
    onclick: () => onSelect?.(id),
  })
}

function relationGroup(graph, title, ids, onSelect, emptyText) {
  const idsSorted = sortedNodeIds(graph, ids)
  return el('div', { class: 'knowledge-relation' }, [
    el('div', { class: 'knowledge-relation__head' }, [
      el('span', { class: 'knowledge-relation__title', text: title }),
      el('span', { class: 'knowledge-relation__count', text: String(idsSorted.length) }),
    ]),
    idsSorted.length
      ? el('div', { class: 'knowledge-chip-list' }, idsSorted.map((id) => nodeChip(graph, id, onSelect)).filter(Boolean))
      : el('p', { class: 'knowledge-detail__empty', text: emptyText }),
  ])
}

function formulaLatexNode(latex) {
  const node = el('div', { class: 'knowledge-formula__latex' })
  try {
    katex.render(String(latex || ''), node, { throwOnError: false, displayMode: true })
  } catch {
    node.append(el('code', { text: String(latex || '') }))
  }
  return node
}

function formulaCard(item) {
  return el('details', { class: 'knowledge-formula' }, [
    el('summary', { class: 'knowledge-formula__summary' }, [
      el('strong', { text: item?.name || '未命名公式' }),
      el('span', { class: 'knowledge-formula__toggle', text: '查看公式与条件' }),
    ]),
    el('div', { class: 'knowledge-formula__body' }, [
      formulaLatexNode(item?.latex),
      el('p', {}, [el('strong', { text: '适用条件：' }), renderMixedMath(item?.conditions || '—')]),
      item?.counterexample
        ? el('p', {}, [el('strong', { text: '反例：' }), renderMixedMath(item.counterexample)])
        : null,
    ].filter(Boolean)),
  ])
}

function renderRelationSection(graph, node, onSelect) {
  const relations = relationSets(graph, node.kc_id)
  const directPrerequisites = sortedNodeIds(graph, relations.directPrerequisites)
  const directDependents = sortedNodeIds(graph, relations.directDependents)
  const allPrerequisites = sortedNodeIds(graph, [...relations.prerequisites])
  const missing = (node.depends_on || []).filter((id) => !graph.byId.has(id))
  const children = [
    el('h3', { class: 'knowledge-detail__section-title', text: '知识关系' }),
    relationGroup(graph, '直接前置', directPrerequisites, onSelect, '暂无直接前置'),
  ]
  if (allPrerequisites.length > directPrerequisites.length) {
    children.push(el('details', { class: 'knowledge-detail__more' }, [
      el('summary', { text: `全部前置（${allPrerequisites.length}）` }),
      el('div', { class: 'knowledge-chip-list' }, allPrerequisites.map((id) => nodeChip(graph, id, onSelect)).filter(Boolean)),
    ]))
  }
  children.push(relationGroup(graph, '直接后续', directDependents, onSelect, '暂无直接后续'))
  if (missing.length) children.push(notice({ message: '图谱中有未收录的前置知识点，已忽略显示。', tone: 'warn' }))
  return el('section', { class: 'knowledge-detail__section' }, children)
}

function renderDetailBody({ graph, node, onSelect }) {
  const detailBody = el('div', { class: 'knowledge-detail__body' }, [
    el('div', { class: 'knowledge-detail__head' }, [
      el('div', {}, [
        el('h2', { text: node.name }),
        el('p', { class: 'knowledge-detail__meta', text: `第 ${node.chapter} 章` }),
      ]),
    ]),
    renderRelationSection(graph, node, onSelect),
  ])
  detailBody.append(
    el('section', { class: 'knowledge-detail__section' }, [
      el('h3', { class: 'knowledge-detail__section-title', text: '相关公式' }),
      el('div', { class: 'knowledge-detail__slot', dataset: { formulaSlot: '' } }, [skeleton({ lines: 2 })]),
    ]),
    el('section', { class: 'knowledge-detail__section' }, [
      el('h3', { class: 'knowledge-detail__section-title', text: '课程证据' }),
      el('div', { class: 'knowledge-detail__slot', dataset: { evidenceSlot: '' } }, [skeleton({ lines: 2 })]),
    ]),
    el('div', { class: 'knowledge-detail__practice' }, [
      el('a', {
        class: 'button button--primary',
        href: `#/practice?kc=${encodeURIComponent(node.kc_id)}`,
        text: '练习这个知识点',
      }),
    ]),
  )
  return detailBody
}

function renderSearchTab(tree) {
  return el('div', { class: 'knowledge-content knowledge-search-page' }, [
    el('div', { class: 'knowledge-search-grid' }, [
      courseEvidenceSearch(tree),
      formulaSearchSection(tree),
    ]),
  ])
}

function courseEvidenceSearch(tree) {
  const input = el('input', {
    class: 'ui-input knowledge-search__input',
    type: 'search',
    maxlength: '2000',
    placeholder: '输入概念、公式或定理问题，例如：条件期望的重期望公式',
    'aria-label': '课程证据检索问题',
  })
  const submit = el('button', { class: 'button button--primary', type: 'submit', text: '检索课程证据' })
  const result = el('div', { class: 'knowledge-search-result', role: 'status', 'aria-live': 'polite' })
  const explanation = el('div', { class: 'knowledge-answer-result', 'aria-live': 'polite' })
  const form = searchBar({
    input,
    action: submit,
    onSubmit: (value) => { void runSearch(value) },
    className: 'knowledge-query-form',
  })
  let hits = []
  let conceptRoute = { detected: [], dependencies: [], route_cite_ids: [], unmapped: [] }
  let answer = createAnswerState()
  let currentQuery = ''
  let abort = null
  let searchSeq = 0

  const drawAnswer = () => mount(explanation, renderAnswerResult(answer, { processTitle: '讲解过程' }))

  const explain = async () => {
    const availability = qaAvailability(endpoint(), modelKey())
    if (!hits.length || !availability.available) return
    abort?.abort()
    const controller = new AbortController()
    abort = controller
    const nextAnswer = createAnswerState()
    nextAnswer.status = 'running'
    answer = nextAnswer
    drawAnswer()
    const selected = hits.slice(0, 3)
    const contextText = selected
      .map((hit) => `[${hit.cite_id}] ${hit.title}\n${hit.excerpt || hit.snippet || ''}`)
      .join('\n\n')
      .slice(0, 4000)
    try {
      await stream('/api/chat', {
        query: `请仅根据选中的课程证据解释：${currentQuery}`,
        context: {
          text: contextText,
          refs: selected.map((hit) => ({ kind: 'corpus', id: hit.cite_id })),
        },
        endpoint: endpoint(),
      }, {
        signal: controller.signal,
        modelKey: true,
        onFrame: (frame) => {
          if (abort !== controller) return
          recordAnswerFrame(answer, frame)
          drawAnswer()
        },
      })
    } catch (error) {
      if (abort !== controller) return
      if (error?.name !== 'AbortError') answer.error = `生成讲解失败：${error?.message || '未知错误'}`
      answer.status = 'error'
      drawAnswer()
    }
  }

  const drawResult = () => {
    const availability = qaAvailability(endpoint(), modelKey())
    if (!hits.length) {
      mount(result, emptyState({ title: '输入问题开始检索', hint: '结果会展示课程证据、来源与受控原文入口。' }))
      return
    }
    const action = el('button', {
      class: 'button button--primary',
      type: 'button',
      disabled: !availability.available || answer.status === 'running',
      text: answer.status === 'running' ? '讲解生成中…' : '基于证据生成讲解',
      onclick: explain,
    })
    const settings = !availability.available
      ? el('a', { class: 'button', href: '#/settings?tab=model', text: '配置模型后生成讲解' })
      : null
    const items = [
      el('div', { class: 'knowledge-evidence-toolbar' }, [
        el('span', { text: `检索到 ${hits.length} 条课程证据` }),
        action,
        settings,
      ].filter(Boolean)),
    ]
    if (conceptRoute.detected.length) {
      items.push(notice({
        message: `涉及知识点：${conceptRoute.detected.map((id) => knowledgeLabel(tree.nodes, id)).join('、')}${conceptRoute.dependencies.length ? `；已补充前置概念：${conceptRoute.dependencies.map((id) => knowledgeLabel(tree.nodes, id)).join('、')}` : ''}`,
        tone: 'info',
      }))
    }
    if (conceptRoute.unmapped.length) {
      items.push(notice({
        message: `以下知识点暂无课程证据映射：${conceptRoute.unmapped.map((id) => knowledgeLabel(tree.nodes, id)).join('、')}`,
        tone: 'warn',
      }))
    }
    if (!availability.available) items.push(notice({ message: availability.message, tone: 'info' }))
    items.push(el('div', { class: 'knowledge-evidence-list' }, hits.map((hit) => evidenceCard(hit, { collapsed: false }))))
    mount(result, ...items)
  }

  const runSearch = async (raw) => {
    const queryText = String(raw || '').trim()
    if (!queryText) {
      mount(result, notice({ message: '请输入要检索的课程问题。', tone: 'warn' }))
      return
    }
    const current = ++searchSeq
    currentQuery = queryText
    abort?.abort()
    abort = null
    answer = createAnswerState()
    mount(explanation)
    submit.disabled = true
    mount(result, el('p', { class: 'knowledge-detail__loading', text: '正在检索课程证据…' }))
    try {
      const params = new URLSearchParams({ query: queryText, limit: '5' })
      const body = await get(`/api/knowledge/search?${params.toString()}`)
      if (current !== searchSeq) return
      hits = Array.isArray(body?.hits) ? body.hits : []
      conceptRoute = body?.concepts || { detected: [], dependencies: [], route_cite_ids: [], unmapped: [] }
      if (!hits.length) {
        const message = body?.status === 'unavailable'
          ? '课程语料暂不可用，暂时无法展示证据。'
          : '没有找到可核对的课程证据，请换一个更具体的说法。'
        mount(result, notice({ message, tone: 'warn' }))
        return
      }
      drawResult()
    } catch (error) {
      if (current !== searchSeq) return
      mount(result, notice({ message: `课程证据检索失败：${error?.message || '未知错误'}`, tone: 'danger' }))
    } finally {
      if (current === searchSeq) submit.disabled = false
    }
  }

  drawResult()
  return card({
    title: '课程证据检索',
    description: '按问题检索教材证据；不配置模型也可以查看来源、摘录与受控原文。',
    body: el('div', { class: 'knowledge-search-section' }, [form, result, explanation]),
  })
}

function formulaSearchSection(tree) {
  const input = el('input', {
    class: 'ui-input knowledge-search__input',
    type: 'search',
    maxlength: '64',
    placeholder: '输入完整公式或定理名称，例如：贝叶斯公式',
    'aria-label': '公式或定理名称',
  })
  const submit = el('button', { class: 'button button--primary', type: 'submit', text: '查找公式' })
  const result = el('div', { class: 'knowledge-search-result', role: 'status', 'aria-live': 'polite' })
  const form = searchBar({
    input,
    action: submit,
    onSubmit: (value) => { void runSearch(value) },
    className: 'knowledge-query-form',
  })
  let searchSeq = 0

  const runSearch = async (raw) => {
    const name = String(raw || '').trim()
    if (!name) {
      mount(result, notice({ message: '请输入完整的公式或定理名称。', tone: 'warn' }))
      return
    }
    const current = ++searchSeq
    submit.disabled = true
    mount(result, el('p', { class: 'knowledge-detail__loading', text: '正在查找公式…' }))
    try {
      const params = new URLSearchParams({ name })
      const item = await get(`/api/knowledge/formula?${params.toString()}`, { silent: true })
      if (current !== searchSeq) return
      mount(result, el('article', { class: 'knowledge-formula-result' }, [
        el('h3', { text: item?.name || '公式结果' }),
        formulaLatexNode(item?.latex),
        el('p', {}, [el('strong', { text: '适用条件：' }), renderMixedMath(item?.conditions || '—')]),
        item?.counterexample
          ? el('p', {}, [el('strong', { text: '反例：' }), renderMixedMath(item.counterexample)])
          : null,
      ].filter(Boolean)))
    } catch (error) {
      if (current !== searchSeq) return
      const message = error?.code === 'not_found'
        ? '未找到匹配的公式或定理。'
        : `公式检索暂不可用：${error?.message || '未知错误'}`
      const candidates = searchKnowledgeNodes(tree.nodes, name).slice(0, 6)
      const nodes = [notice({ message, tone: error?.code === 'not_found' ? 'warn' : 'danger' })]
      if (candidates.length) {
        nodes.push(el('p', { class: 'knowledge-detail__empty', text: '可能相关的知识点：' }))
        nodes.push(el('div', { class: 'knowledge-chip-list' }, candidates.map((node) => el('a', {
          class: 'knowledge-chip',
          href: knowledgeHref({ tab: 'graph', kc: node.kc_id }),
          text: node.name,
        }))))
      }
      mount(result, ...nodes)
    } finally {
      if (current === searchSeq) submit.disabled = false
    }
  }

  mount(result, emptyState({ title: '按完整名称查找公式', hint: '名称必须精确匹配；选中知识点后，图谱详情也会列出关联公式。' }))
  return card({
    title: '公式 / 定理检索',
    description: '按完整名称精确查找公式、适用条件和反例。',
    body: el('div', { class: 'knowledge-search-section' }, [form, result]),
  })
}

function svgElement(tag, attrs = {}, children = []) {
  const node = document.createElementNS(SVG_NS, tag)
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue
    node.setAttribute(key, String(value))
  }
  for (const child of children) {
    node.append(child instanceof Node ? child : document.createTextNode(String(child)))
  }
  return node
}

function shortNodeName(name) {
  const chars = [...String(name || '知识点')]
  return chars.length > NODE_NAME_LIMIT ? `${chars.slice(0, NODE_NAME_LIMIT - 1).join('')}…` : chars.join('')
}

function graphMarker(id, activeClass) {
  return svgElement('marker', {
    id,
    viewBox: '0 0 10 10',
    refX: '9',
    refY: '5',
    markerWidth: '7',
    markerHeight: '7',
    orient: 'auto-start-reverse',
  }, [
    svgElement('path', { d: 'M 0 0 L 10 5 L 0 10 z', class: `knowledge-graph__arrow ${activeClass}`.trim() }),
  ])
}

function edgePath(source, target) {
  const startX = source.x + GRAPH_NODE_WIDTH
  const startY = source.y + GRAPH_NODE_HEIGHT / 2
  const endX = target.x
  const endY = target.y + GRAPH_NODE_HEIGHT / 2
  const bend = Math.max(28, Math.abs(endX - startX) * 0.42)
  return `M ${startX} ${startY} C ${startX + bend} ${startY}, ${endX - bend} ${endY}, ${endX} ${endY}`
}

function buildGraphSvg(graph, fullGraph, selectedId, traceIds, traceActive, onSelect) {
  const relations = relationSets(fullGraph, selectedId)
  const relationHighlight = new Set(selectedId ? [selectedId, ...relations.prerequisites, ...relations.dependents] : [])
  const highlight = traceActive ? new Set([...traceIds, ...(selectedId ? [selectedId] : [])]) : relationHighlight
  const hasHighlight = highlight.size > 0
  const svg = svgElement('svg', {
    class: 'knowledge-graph',
    viewBox: `0 0 ${graph.width} ${graph.height}`,
    role: 'img',
    'aria-label': `知识点依赖图，共 ${graph.nodes.length} 个知识点`,
    xmlns: SVG_NS,
  })
  svg.append(svgElement('defs', {}, [
    graphMarker('knowledge-graph-arrow', ''),
    graphMarker('knowledge-graph-arrow-active', 'is-active'),
  ]))

  for (const edge of graph.edges) {
    const active = hasHighlight ? highlight.has(edge.source) && highlight.has(edge.target) : true
    const dimmed = hasHighlight && !active
    svg.append(svgElement('path', {
      d: edgePath(edge.sourceNode, edge.targetNode),
      class: `knowledge-graph__edge ${active ? 'is-active' : ''} ${dimmed ? 'is-dimmed' : ''}`.trim(),
      'marker-end': active ? 'url(#knowledge-graph-arrow-active)' : 'url(#knowledge-graph-arrow)',
      'aria-hidden': 'true',
    }))
  }

  for (const node of graph.nodes) {
    const isSelected = node.kc_id === selectedId
    const isPrerequisite = !traceActive && relations.prerequisites.has(node.kc_id)
    const isDependent = !traceActive && relations.dependents.has(node.kc_id)
    const isWrongTrace = traceActive && traceIds.has(node.kc_id)
    const isDimmed = hasHighlight && !highlight.has(node.kc_id)
    const classes = [
      'knowledge-graph__node',
      isSelected ? 'is-selected' : '',
      isPrerequisite ? 'is-prerequisite' : '',
      isDependent ? 'is-dependent' : '',
      isWrongTrace ? 'is-wrong-trace' : '',
      isDimmed ? 'is-dimmed' : '',
    ].filter(Boolean).join(' ')
    const chapterText = node.chapter ? `第 ${node.chapter} 章` : '未分章'
    const nodeGroup = svgElement('g', {
      class: classes,
      transform: `translate(${node.x} ${node.y})`,
      tabindex: '0',
      role: 'button',
      'aria-label': `${node.name}，${chapterText}`,
      'aria-pressed': String(isSelected),
      'data-kc-id': node.kc_id,
      'data-chapter': node.chapter,
    }, [
      svgElement('title', {}, [node.name]),
      svgElement('rect', {
        class: 'knowledge-graph__node-box',
        width: GRAPH_NODE_WIDTH,
        height: GRAPH_NODE_HEIGHT,
        rx: '10',
      }),
      svgElement('text', {
        class: 'knowledge-graph__node-name',
        x: '10',
        y: '19',
      }, [shortNodeName(node.name)]),
      svgElement('text', {
        class: 'knowledge-graph__node-meta',
        x: '10',
        y: '35',
      }, [chapterText]),
    ])
    nodeGroup.addEventListener('click', (event) => {
      event.stopPropagation()
      onSelect?.(node.kc_id)
    })
    nodeGroup.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return
      event.preventDefault()
      onSelect?.(node.kc_id)
    })
    svg.append(nodeGroup)
  }
  return svg
}

function mountGraphWorkbench({ main, tree, graph, state, invalidKc }) {
  const traceStatus = el('p', { class: 'knowledge-graph__status', role: 'status', 'aria-live': 'polite', hidden: true })
  const viewport = el('div', {
    class: 'knowledge-graph__viewport',
    tabindex: '0',
    'aria-label': '知识点依赖图，可点击节点查看详情',
  })
  const detail = el('aside', { class: 'knowledge-detail', 'aria-label': '知识点详情' })
  const zoomOutput = el('span', { class: 'knowledge-graph__zoom-value', text: '100%' })
  const fullButton = el('button', { class: 'button knowledge-tool', type: 'button', text: '全图' })
  const focusButton = el('button', { class: 'button knowledge-tool', type: 'button', text: '只看当前' })
  const traceButton = el('button', { class: 'button knowledge-tool', type: 'button', text: '按错题定位' })
  const zoomOut = el('button', { class: 'button knowledge-tool knowledge-tool--icon', type: 'button', text: '−', 'aria-label': '缩小图谱' })
  const zoomIn = el('button', { class: 'button knowledge-tool knowledge-tool--icon', type: 'button', text: '+', 'aria-label': '放大图谱' })
  const fitButton = el('button', { class: 'button knowledge-tool', type: 'button', text: '适应画布' })
  const resetButton = el('button', { class: 'button knowledge-tool', type: 'button', text: '重置视图' })
  const toolbar = el('div', { class: 'knowledge-graph__toolbar' }, [
    el('div', { class: 'knowledge-graph__modes', role: 'group', 'aria-label': '图谱显示范围' }, [fullButton, focusButton]),
    el('div', { class: 'knowledge-graph__zoom', role: 'group', 'aria-label': '图谱缩放' }, [zoomOut, zoomOutput, zoomIn, fitButton, resetButton]),
    el('div', { class: 'knowledge-graph__trace' }, [traceButton]),
  ])
  const feedback = el('p', { class: 'knowledge-search__feedback', role: 'status', 'aria-live': 'polite', hidden: true })
  const graphPanel = el('section', { class: 'knowledge-graph-panel', 'aria-label': '知识点依赖图' }, [
    toolbar,
    traceStatus,
    viewport,
  ])
  const layout = el('div', { class: 'knowledge-layout' }, [graphPanel, detail])
  let tabs = null

  let selectedId = state.selectedId
  let mode = state.mode
  let scale = state.scale
  let traceIds = new Set()
  let traceActive = false
  let traceLoading = false
  let graphLayout = graph
  let detailToken = 0

  function setTraceStatus(message = '') {
    traceStatus.textContent = message
    traceStatus.hidden = !message
  }

  function centerPoint() {
    return {
      x: (viewport.scrollLeft + viewport.clientWidth / 2) / Math.max(scale, ZOOM_MIN),
      y: (viewport.scrollTop + viewport.clientHeight / 2) / Math.max(scale, ZOOM_MIN),
    }
  }

  function fitScale(nextLayout) {
    const width = Math.max(1, viewport.clientWidth || 640)
    const height = Math.max(1, viewport.clientHeight || 520)
    const ratio = Math.min((width - 16) / nextLayout.width, (height - 16) / nextLayout.height)
    return Math.max(ZOOM_MIN, Math.min(1.4, ratio))
  }

  function scrollToNode(nodeId) {
    const node = graphLayout.byId.get(nodeId)
    if (!node) return
    viewport.scrollLeft = Math.max(0, node.x * scale + GRAPH_NODE_WIDTH * scale / 2 - viewport.clientWidth / 2)
    viewport.scrollTop = Math.max(0, node.y * scale + GRAPH_NODE_HEIGHT * scale / 2 - viewport.clientHeight / 2)
  }

  function currentLayout() {
    if (mode === 'focus' && selectedId && graph.byId.has(selectedId)) {
      return buildFocusGraph(graph, selectedId)
    }
    return graph
  }

  function renderGraph({ fit = false, resetScale = false, centerId = null, preserveCenter = null, origin = false } = {}) {
    graphLayout = currentLayout()
    if (fit) scale = fitScale(graphLayout)
    if (resetScale) scale = 1
    scale = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, scale))
    const svg = buildGraphSvg(graphLayout, graph, selectedId, traceIds, traceActive, selectNode)
    const pixelWidth = Math.max(1, Math.round(graphLayout.width * scale))
    const pixelHeight = Math.max(1, Math.round(graphLayout.height * scale))
    svg.setAttribute('width', String(pixelWidth))
    svg.setAttribute('height', String(pixelHeight))
    svg.style.width = `${pixelWidth}px`
    svg.style.height = `${pixelHeight}px`
    mount(viewport, svg)
    syncToolbar()
    window.requestAnimationFrame(() => {
      if (fit || origin) {
        viewport.scrollLeft = 0
        viewport.scrollTop = 0
      } else if (centerId) {
        scrollToNode(centerId)
      } else if (preserveCenter) {
        viewport.scrollLeft = Math.max(0, preserveCenter.x * scale - viewport.clientWidth / 2)
        viewport.scrollTop = Math.max(0, preserveCenter.y * scale - viewport.clientHeight / 2)
      }
    })
  }

  function updateUrl() {
    const next = knowledgeHref({ tab: 'graph', kc: selectedId, mode })
    if (window.location.hash !== next && window.history?.replaceState) {
      window.history.replaceState(null, '', next)
    }
  }

  function syncHeaderTabs() {
    if (!tabs?.links) return
    tabs.links.graph.setAttribute('href', knowledgeHref({ tab: 'graph', kc: selectedId, mode }))
    tabs.links.search.setAttribute('href', knowledgeHref({ tab: 'search', kc: selectedId, mode }))
  }

  function syncToolbar() {
    fullButton.setAttribute('aria-pressed', String(mode === 'full'))
    focusButton.setAttribute('aria-pressed', String(mode === 'focus'))
    focusButton.disabled = !selectedId
    zoomOutput.textContent = `${Math.round(scale * 100)}%`
    traceButton.textContent = traceActive ? '清除错题定位' : '按错题定位'
    traceButton.disabled = traceLoading
    syncHeaderTabs()
  }

  function selectNode(kcId) {
    if (!graph.byId.has(kcId)) return
    selectedId = kcId
    updateUrl()
    setFeedback(feedback)
    renderGraph({ fit: mode === 'focus', centerId: mode === 'focus' ? null : kcId })
    syncToolbar()
    loadDetail(kcId)
  }

  function switchMode(nextMode) {
    if (nextMode === 'focus' && !selectedId) return
    mode = nextMode
    if (mode === 'focus' && traceActive) {
      traceActive = false
      traceIds = new Set()
      setTraceStatus()
    }
    updateUrl()
    renderGraph(mode === 'focus'
      ? { fit: true }
      : { fit: !selectedId, centerId: selectedId || null })
    syncToolbar()
  }

  function zoomBy(delta) {
    const center = centerPoint()
    scale = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, Math.round((scale + delta) * 10) / 10))
    renderGraph({ preserveCenter: center })
  }

  async function toggleWrongTrace() {
    if (traceActive) {
      traceActive = false
      traceIds = new Set()
      setTraceStatus()
      renderGraph({ preserveCenter: centerPoint() })
      syncToolbar()
      return
    }
    if (traceLoading) return
    if (mode === 'focus') {
      mode = 'full'
      updateUrl()
      renderGraph({ fit: true })
    }
    traceLoading = true
    setTraceStatus('正在读取错题知识点…')
    syncToolbar()
    const center = centerPoint()
    try {
      const wrong = await loadWrongKcIds()
      if (state.token !== paintSeq) return
      const ids = wrongTraceSet(graph, wrong.ids)
      if (!ids.size) {
        setTraceStatus('暂无错题记录，无法按错题定位。')
        return
      }
      traceIds = ids
      traceActive = true
      const wrongCount = wrong.ids.filter((id) => graph.byId.has(id)).length
      setTraceStatus(`已高亮 ${ids.size} 个错题相关知识点（错题知识点 ${wrongCount} 个${wrong.complete ? '' : '，错题列表未完整读取'}）。`)
      renderGraph({ preserveCenter: center })
      syncToolbar()
    } catch (error) {
      setTraceStatus(`错题定位失败：${error?.message || '未知错误'}`)
    } finally {
      traceLoading = false
      syncToolbar()
    }
  }

  function loadDetail(kcId) {
    const node = graph.byId.get(kcId)
    if (!node) {
      mount(detail, emptyState({ title: '选择一个知识点', hint: '点击图谱节点或使用上方搜索查看学习详情。' }))
      return
    }
    const token = ++detailToken
    mount(detail, renderDetailBody({ graph, node, onSelect: selectNode }))
    const formulaSlot = qs('[data-formula-slot]', detail)
    const evidenceSlot = qs('[data-evidence-slot]', detail)
    if (formulaSlot) {
      get(`/api/knowledge/formulas?${new URLSearchParams({ kc: kcId }).toString()}`, { silent: true })
        .then((body) => {
          if (token !== detailToken || state.token !== paintSeq) return
          const items = Array.isArray(body?.items) ? body.items : []
          mount(formulaSlot, items.length
            ? el('div', { class: 'knowledge-formula-list' }, items.map(formulaCard))
            : emptyState({ title: '暂无关联公式', hint: '该知识点暂无关联公式或定理。' }))
        })
        .catch(() => {
          if (token !== detailToken || state.token !== paintSeq) return
          mount(formulaSlot, notice({ message: '关联公式暂时无法读取，请稍后重试。', tone: 'warn' }))
        })
    }
    if (evidenceSlot) {
      const query = new URLSearchParams({ query: node.name, limit: '3' })
      get(`/api/knowledge/search?${query.toString()}`, { silent: true })
        .then((body) => {
          if (token !== detailToken || state.token !== paintSeq) return
          const hits = Array.isArray(body?.hits) ? body.hits.slice(0, 3) : []
          mount(evidenceSlot, hits.length
            ? el('div', { class: 'knowledge-detail__evidence' }, hits.map((hit) => evidenceCard(hit, { collapsed: true, compact: true })))
            : emptyState({ title: '暂无课程证据', hint: '当前知识点暂未匹配到课程证据。' }))
        })
        .catch(() => {
          if (token !== detailToken || state.token !== paintSeq) return
          mount(evidenceSlot, notice({ message: '课程证据暂时不可用，请稍后重试。', tone: 'warn' }))
        })
    }
  }

  tabs = knowledgeTabs({
    activeTab: 'graph',
    hrefFor: (target) => knowledgeHref({ tab: target, kc: selectedId, mode }),
  })
  const header = buildKnowledgeHeader({
    tree,
    tab: 'graph',
    feedback,
    tabs,
    onSearch: (raw) => {
      const queryText = String(raw || '').trim()
      if (!queryText) {
        setFeedback(feedback, '请输入知识点名称。', 'warn')
        return
      }
      const resolved = resolveKnowledgeQuery(tree.nodes, queryText)
      if (!resolved.selected) {
        setFeedback(feedback, `未找到知识点“${queryText}”。`, 'warn')
        return
      }
      setFeedback(feedback)
      selectNode(resolved.selected.kc_id)
    },
  })
  const content = el('div', { class: 'knowledge-content' }, [
    tree.live ? null : notice({ message: '课程知识目录暂不可用，当前展示示例结构；接口恢复后会加载完整图谱。', tone: 'warn' }),
    layout,
  ].filter(Boolean))
  mount(main, el('section', { class: 'page-shell knowledge-page', dataset: { block: 'knowledge-workbench' } }, [header, content]))

  const initialNode = selectedId ? graph.byId.get(selectedId) : null
  renderGraph({
    fit: !initialNode,
    centerId: initialNode ? selectedId : null,
    origin: !initialNode,
  })
  if (initialNode) {
    loadDetail(selectedId)
  } else {
    mount(detail, invalidKc
      ? notice({ message: '未找到对应知识点，请从图谱或上方搜索重新选择。', tone: 'warn' })
      : emptyState({ title: '选择一个知识点', hint: '点击图谱节点或使用上方搜索查看学习详情。' }))
  }
  syncToolbar()

  viewport.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'touch' || event.button !== 0) return
    if (event.target?.closest?.('.knowledge-graph__node')) return
    const stateDrag = {
      x: event.clientX,
      y: event.clientY,
      left: viewport.scrollLeft,
      top: viewport.scrollTop,
    }
    let moved = false
    const move = (moveEvent) => {
      const dx = moveEvent.clientX - stateDrag.x
      const dy = moveEvent.clientY - stateDrag.y
      if (Math.abs(dx) + Math.abs(dy) > 4) moved = true
      if (!moved) return
      viewport.scrollLeft = Math.max(0, stateDrag.left - dx)
      viewport.scrollTop = Math.max(0, stateDrag.top - dy)
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('pointercancel', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
  })

  fullButton.addEventListener('click', () => switchMode('full'))
  focusButton.addEventListener('click', () => switchMode('focus'))
  zoomOut.addEventListener('click', () => zoomBy(-ZOOM_STEP))
  zoomIn.addEventListener('click', () => zoomBy(ZOOM_STEP))
  fitButton.addEventListener('click', () => renderGraph({ fit: true }))
  resetButton.addEventListener('click', () => renderGraph({
    resetScale: true,
    centerId: selectedId || null,
    origin: !selectedId,
  }))
  traceButton.addEventListener('click', () => { void toggleWrongTrace() })
}

async function paint(main, { token, tab, mode, kc }) {
  const tree = await loadTree()
  if (token !== paintSeq) return
  const graph = buildKnowledgeGraph(tree.nodes)
  const requestedKc = String(kc || '').trim()
  const selectedId = requestedKc && graph.byId.has(requestedKc) ? requestedKc : ''
  const state = { token, tab, mode, selectedId, scale: 1 }

  if (tab === 'search') {
    const tabs = knowledgeTabs({
      activeTab: 'search',
      hrefFor: (target) => knowledgeHref({ tab: target, kc: selectedId, mode }),
    })
    const feedback = el('p', { class: 'knowledge-search__feedback', role: 'status', 'aria-live': 'polite', hidden: true })
    const header = buildKnowledgeHeader({
      tree,
      tab: 'search',
      feedback,
      tabs,
      onSearch: (raw) => {
        const queryText = String(raw || '').trim()
        if (!queryText) {
          setFeedback(feedback, '请输入知识点名称。', 'warn')
          return
        }
        const resolved = resolveKnowledgeQuery(tree.nodes, queryText)
        if (!resolved.selected) {
          setFeedback(feedback, `未找到知识点“${queryText}”。`, 'warn')
          return
        }
        navigate(knowledgeHref({ tab: 'graph', kc: resolved.selected.kc_id, mode }))
      },
    })
    const content = el('div', { class: 'knowledge-content' }, [
      tree.live ? null : notice({ message: '课程知识目录暂不可用，当前检索仍可使用已有课程证据和公式。', tone: 'warn' }),
      renderSearchTab(tree),
    ].filter(Boolean))
    mount(main, el('section', { class: 'page-shell knowledge-page', dataset: { block: 'knowledge-search' } }, [header, content]))
    return
  }

  mountGraphWorkbench({ main, tree, graph, state, invalidKc: Boolean(requestedKc && !selectedId) })
}

/** 页面状态从 URL 进入；图谱节点选择使用 replaceState 更新当前视图。 */
export function render(route = { query: {} }) {
  const main = qs('#app-main')
  if (!main) return
  const token = ++paintSeq
  const tab = normalizeTab(route?.query?.tab)
  const mode = normalizeView(route?.query?.view)
  const kc = String(route?.query?.kc || '').trim()
  mount(main, loadingPage(tab, kc, mode))
  void paint(main, { token, tab, mode, kc })
}

register('#/knowledge', render)
