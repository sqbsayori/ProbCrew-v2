/**
 * 知识页（W4 · T2）
 * ================
 * 两件事：① **F9 的上溯**（沿 `depends_on` 反向可达的前置集合）② 接口未就绪时**如实降级**。
 *
 * ★ **上溯在前端做**（`docs/06 §7` 的"不做什么"④ —— 已裁定：F9 的 BFS 不在服务端实现）。
 * ★ **全量 + 计数、不设门槛、不截断**（`docs/01` F9 · `docs/02 §2.2` 规则 3 · **决策 6A**）。
 * ★ 状态**单向从 URL 派生**（`#/knowledge?kc=&view=graph`，`docs/02 §7.1`）—— 本模块不留第二份状态；
 * DOM 只经 `core/dom`（**R-E：不用 `innerHTML`**）。
 * ★ **不造假数据**（N2）：真实端点不可用时用**契约 `examples`** 当假数据，并在页面上写明
 * "接口尚未实现" —— 两者必须一眼分得开。
 */
import { el, mount, txt } from '../../core/dom.js'
import { navigate, register } from '../../core/router.js'
import { get, stream } from '../../core/api.js'
import { endpoint, modelKey } from '../../core/auth.js'
import { card, createAnswerState, emptyState, notice, recordAnswerFrame, renderAnswerFrame } from '../../components/index.js'
import katex from '../../vendor/katex/katex.mjs'
import { knowledgeLabel, resolveKnowledgeQuery, searchKnowledgeNodes } from '../../core/knowledge.js'
import { qaAvailability } from '../../core/model.js'

if (!document.querySelector('link[data-knowledge-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/knowledge/styles.css',
    dataset: { knowledgeStyle: 'true' },
  }))
}
if (!document.querySelector('link[data-katex-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/vendor/katex/katex.min.css',
    dataset: { katexStyle: 'true' },
  }))
}

/**
 * 契约 `knowledge.schema.json` 的 `examples`（3 个节点）。
 * ★ 其中 `kc_bayes → kc_total_probability` 是**契约里刻意的缺环**（`nodes` 里没有这个节点）——
 * 它正是"缺环必须如实降级"这条判据的现成样本。
 */
const FALLBACK_TREE = {
  nodes: [
    { kc_id: 'kc_semantics', name: '样本空间与事件运算', chapter: 1, depends_on: [] },
    { kc_id: 'kc_conditional_prob', name: '条件概率', chapter: 3, depends_on: ['kc_semantics'] },
    {
      kc_id: 'kc_bayes',
      name: '贝叶斯公式',
      chapter: 3,
      depends_on: ['kc_conditional_prob', 'kc_total_probability'],
    },
  ],
}

/**
 * 契约 `attempt.schema.json` 的 `examples` 里出现过的 `kc_ids`（`GET /api/me/wrong` 未就绪时用）。
 * ★ `kc_random_variable` **不在**上面的图谱里 —— 起点不在图谱也要如实报出，不得静默。
 */
const FALLBACK_WRONG_KC_IDS = ['kc_bayes', 'kc_conditional_prob', 'kc_random_variable']

/** F9 的空集文案 —— 原文见 `docs/01` F9（**不是** F11 的"数据不足，暂不显示薄弱点"）。 */
export const EMPTY_TRACE_MESSAGE = '未定位到前置薄弱点'

/** F17 / F18 的降级话术（`docs/01` 的闭环完整性行给出 F17 的原文；F18 由接口状态如实说明）。 */
const DEGRADE = {
  F17: '本次未拆分题目',
  F18: '未找到匹配的公式或定理',
}

/** 翻页上限 —— 防"下一页永远有"时的死循环；触顶就**如实说没取全**（不冒充全量）。 */
const MAX_PAGES = 20

/**
 * F9 的上溯（**纯函数，无 DOM**）：从起点集合沿 `depends_on` 反向可达的前置集合。
 *
 * 口径逐条（计划 §4.6 写死）：同一路径不重复计数 · **集合不含起点自身** ·
 * 缺环（引用了图谱里不存在的知识点）**不计入**并单独报出 · 起点不在图谱也单独报出。
 *
 * @param {Array<{kc_id: string, depends_on?: string[]}>} nodes
 * @param {string[]} startIds
 * @returns {{ids: string[], missing: string[], unknownStarts: string[]}}
 */
export function tracePrerequisites(nodes, startIds) {
  const index = new Map(nodes.map((node) => [node.kc_id, node]))
  const queue = []
  for (const start of startIds) {
    for (const dependency of index.get(start)?.depends_on ?? []) queue.push(dependency)
  }
  const reachable = new Set()
  const missing = new Set()
  while (queue.length) {
    const id = queue.shift()
    if (reachable.has(id)) continue                 // ★ 同一路径不重复计数
    if (!index.has(id)) { missing.add(id); continue }  // ★ 缺环：不计入集合，如实报出
    reachable.add(id)
    for (const dependency of index.get(id).depends_on ?? []) queue.push(dependency)
  }
  for (const start of startIds) reachable.delete(start)  // ★ 集合不含起点自身
  return {
    ids: [...reachable].sort(),
    missing: [...missing].sort(),
    unknownStarts: startIds.filter((id) => !index.has(id)).sort(),
  }
}

/**
 * 取图谱：真端点不可用 ⇒ 契约 `examples` 假数据 + **如实标注**（N2）。
 * @returns {Promise<{nodes: any[], live: boolean, reason: string}>}
 */
async function loadTree() {
  try {
    // ★ `silent: true`（#29 的选项）：接口未就绪是**可预期**的失败，本页自己会如实降级，
    //   不该再让外壳广播一条全局 `api:error` 红提示（与 `GET /api/me/notice` 同一口径）。
    const tree = await get('/api/knowledge/tree', { silent: true })
    if (tree && Array.isArray(tree.nodes)) return { nodes: tree.nodes, live: true, reason: '' }
    return { nodes: FALLBACK_TREE.nodes, live: false, reason: '响应形状不符合契约' }
  } catch (error) {
    return { nodes: FALLBACK_TREE.nodes, live: false, reason: error?.message ?? '接口不可用' }
  }
}

/**
 * 取错题知识点集合：`GET /api/me/wrong` 是 **cursor 分页** ⇒ **翻页直到 `next_cursor` 为空**
 * 才算"全量"；中途失败或触到翻页上限 ⇒ `complete: false`，**不得用部分数据冒充全量**。
 */
async function loadWrongKcIds() {
  const ids = new Set()
  let cursor = ''
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const query = new URLSearchParams({ limit: '20' })
    if (cursor) query.set('cursor', cursor)
    // ★ 同上：错题端点属域2 的 W2，未就绪时本页走契约 examples 并显式标注 —— 不广播全局错误。
    const body = await get(`/api/me/wrong?${query.toString()}`, { silent: true })
    for (const item of body?.items ?? []) {
      for (const kcId of item?.kc_ids ?? []) ids.add(kcId)
    }
    cursor = String(body?.next_cursor ?? '')
    if (!cursor) return { ids: [...ids], complete: true }
  }
  return { ids: [...ids], complete: false }
}

/** 渲染器 —— 状态全部来自 `route`（URL），不留第二份。 */
export function render(route) {
  const kc = String(route?.query?.kc ?? '').trim()
  const view = String(route?.query?.view ?? '').trim() || 'graph'
  const body = el('div', { class: 'knowledge' }, [
    el('p', { class: 'knowledge__source', text: '正在加载知识图谱…' }),
  ])
  mount(document.querySelector('#app-main') ?? document.body, body)
  void paint(body, { kc, view })
}

async function paint(body, { kc, view }) {
  const tree = await loadTree()
  const blocks = [sourceLine(tree)]
  if (view !== 'graph') {
    blocks.push(notice({ message: `视图 ${view} 尚未实现 —— 本页只实现 graph`, tone: 'warn' }))
  }
  blocks.push(courseKnowledgeRag())
  blocks.push(formulaSearch(kc, tree))
  blocks.push(knowledgeSearch(tree))
  blocks.push(await traceBlock(tree, kc))
  mount(body, ...blocks)
}

function courseKnowledgeRag() {
  const input = el('input', {
    class: 'knowledge__input', type: 'search', maxlength: 2000,
    placeholder: '输入概念、公式或定理问题，例如：条件期望的重期望公式',
    'aria-label': '课程知识检索',
  })
  const result = el('div', { class: 'knowledge__rag-result', role: 'status', 'aria-live': 'polite' })
  const explanation = el('div', { class: 'knowledge__answer', 'aria-live': 'polite' })
  const submit = el('button', { class: 'button button--primary', type: 'submit', text: '检索课程证据' })
  const form = el('form', { class: 'knowledge__form' }, [input, submit])
  let hits = []
  let answer = createAnswerState()
  let abort = null

  const drawAnswer = () => {
    const events = answer.frames.map((frame) => renderAnswerFrame(frame)).filter(Boolean)
    const nodes = []
    if (answer.error) nodes.push(notice({ message: answer.error, tone: 'danger' }))
    if (events.length) nodes.push(el('ol', { class: 'answer-stream__events' }, events))
    mount(explanation, ...nodes)
  }

  const explain = async () => {
    const availability = qaAvailability(endpoint(), modelKey())
    if (!hits.length || !availability.available) return
    abort?.abort()
    abort = new AbortController()
    answer = createAnswerState()
    answer.status = 'running'
    drawAnswer()
    const selected = hits.slice(0, 3)
    const contextText = selected
      .map((hit) => `[${hit.cite_id}] ${hit.title}\n${hit.excerpt}`)
      .join('\n\n')
      .slice(0, 4000)
    try {
      await stream('/api/chat', {
        query: `请仅根据选中的课程证据解释：${input.value.trim()}`,
        context: { text: contextText, refs: selected.map((hit) => ({ kind: 'corpus', id: hit.cite_id })) },
        endpoint: endpoint(),
      }, {
        signal: abort.signal,
        modelKey: true,
        onFrame: (frame) => { recordAnswerFrame(answer, frame); drawAnswer() },
      })
    } catch (error) {
      if (error?.name !== 'AbortError') answer.error = `生成讲解失败：${error?.message || '未知错误'}`
      answer.status = 'error'
      drawAnswer()
    }
  }

  const drawResult = () => {
    const availability = qaAvailability(endpoint(), modelKey())
    if (!hits.length) {
      mount(result, emptyState({ title: '暂未检索', hint: '输入知识问题后展示课程证据与来源。' }))
      return
    }
    const action = el('button', {
      class: 'button button--primary', type: 'button', disabled: !availability.available || answer.status === 'running',
      text: answer.status === 'running' ? '讲解生成中…' : '生成基于这些证据的讲解', onclick: explain,
    })
    const settings = !availability.available
      ? el('a', { class: 'button', href: '#/settings?tab=model', text: '配置模型后生成讲解' })
      : null
    mount(result, ...[
      el('div', { class: 'knowledge__rag-meta' }, [
        el('span', { text: `检索到 ${hits.length} 条课程证据` }), action, settings,
      ].filter(Boolean)),
      !availability.available ? notice({ message: availability.message, tone: 'info' }) : null,
      el('div', { class: 'knowledge__evidence-list' }, hits.map(evidenceCard)),
    ].filter(Boolean))
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const queryText = input.value.trim()
    if (!queryText) {
      mount(result, notice({ message: '请输入知识问题。', tone: 'warn' }))
      return
    }
    submit.disabled = true
    mount(result, el('p', { class: 'knowledge__note', text: '正在检索课程证据…' }))
    try {
      const params = new URLSearchParams({ query: queryText, limit: '5' })
      const body = await get(`/api/knowledge/search?${params.toString()}`)
      hits = Array.isArray(body?.hits) ? body.hits : []
      answer = createAnswerState()
      mount(explanation)
      if (!hits.length) {
        const message = body?.status === 'unavailable' ? '课程语料暂不可用，暂时无法展示证据。' : '没有找到可核对的课程证据。'
        mount(result, notice({ message, tone: 'warn' }))
        return
      }
      drawResult()
    } catch (error) {
      mount(result, notice({ message: `知识检索失败：${error?.message || '未知错误'}`, tone: 'danger' }))
    } finally {
      submit.disabled = false
    }
  })

  drawResult()
  return card({ title: '课程知识检索 RAG', body: el('div', { class: 'knowledge__formula' }, [
    form,
    el('p', { class: 'knowledge__note', text: '证据检索不需要模型凭据；配置模型后可基于前三条证据生成讲解。' }),
    result,
    explanation,
  ]) })
}

function evidenceCard(hit) {
  const kind = { note: '笔记', exercise: '习题', document: '本地资料' }[hit?.source_kind] || '课程资料'
  const source = typeof hit?.source_url === 'string' && hit.source_url
    ? el('a', { href: hit.source_url, target: '_blank', rel: 'noopener noreferrer', text: '查看原始来源' })
    : hit?.open_url ? el('button', {
      class: 'button', type: 'button', text: '打开课程原文',
      onclick: async (event) => {
        const button = event.currentTarget
        button.disabled = true
        try {
          const response = await get(hit.open_url, { raw: true })
          const url = URL.createObjectURL(await response.blob())
          const link = el('a', { href: url, download: hit?.title || '课程资料' })
          link.click()
          setTimeout(() => URL.revokeObjectURL(url), 30_000)
        } finally {
          button.disabled = false
        }
      },
    }) : null
  const path = Array.isArray(hit?.heading_path) && hit.heading_path.length ? hit.heading_path.join(' / ') : hit?.section
  const printedPages = hit?.page_start ? `教材第 ${hit.page_start}${hit.page_end && hit.page_end !== hit.page_start ? `–${hit.page_end}` : ''} 页` : null
  const pdfPages = hit?.pdf_page_start && hit.pdf_page_start !== hit.page_start
    ? `PDF 第 ${hit.pdf_page_start}${hit.pdf_page_end && hit.pdf_page_end !== hit.pdf_page_start ? `–${hit.pdf_page_end}` : ''} 页`
    : null
  return el('article', { class: 'knowledge__evidence' }, [
    el('div', { class: 'knowledge__evidence-head' }, [
      el('strong', { text: hit?.title || hit?.cite_id || '课程证据' }),
      el('span', { class: 'knowledge__evidence-kind', text: kind }),
    ]),
    el('p', { class: 'knowledge__note', text: [hit?.cite_id || '—', printedPages, pdfPages, path || '—'].filter(Boolean).join(' · ') }),
    el('div', { class: 'knowledge__evidence-body' }, [
      renderMixedMath(hit?.excerpt || hit?.snippet || '证据正文暂不可用'),
    ]),
    el('p', { class: 'knowledge__evidence-source' }, [source, source ? ' · ' : null, `${hit?.license || '许可未知'} · ${hit?.source_path || hit?.source_rev || '路径未知'}`].filter(Boolean)),
  ])
}

function formulaSearch(kc, tree) {
  const input = el('input', {
    class: 'knowledge__input',
    type: 'search',
    placeholder: '输入完整公式或定理名称，例如：贝叶斯公式',
    maxlength: 64,
    'aria-label': '公式或定理名称',
  })
  const submit = el('button', { class: 'button button--primary', type: 'submit', text: '精确检索' })
  const result = el('div', { class: 'knowledge__formula-result', role: 'status', 'aria-live': 'polite' })
  const form = el('form', { class: 'knowledge__form' }, [input, submit])
  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const name = input.value.trim()
    if (!name) {
      mount(result, notice({ message: '请输入完整的公式或定理名称。', tone: 'warn' }))
      return
    }
    submit.disabled = true
    mount(result, notice({ message: '正在检索…', tone: 'info' }))
    try {
      const query = new URLSearchParams({ name })
      if (kc) query.set('kc', kc)
      const item = await get(`/api/knowledge/formula?${query.toString()}`, { silent: true })
      mount(result, formulaEntry(item))
    } catch (error) {
      const message = error?.code === 'not_found'
        ? `${DEGRADE.F18}（${name}${kc ? ` · ${kc}` : ''}）`
        : `公式检索暂不可用：${error?.message || '未知错误'}`
      const candidates = searchKnowledgeNodes(tree.nodes, name).slice(0, 8)
      mount(result,
        notice({ message, tone: error?.code === 'not_found' ? 'warn' : 'danger' }),
        candidates.length ? candidateList(candidates) : notice({ message: `未识别输入“${name}”。`, tone: 'warn' }))
    } finally {
      submit.disabled = false
    }
  })
  return card({ title: '公式 / 定理检索（F18）', body: el('div', { class: 'knowledge__formula' }, [
    form,
    el('p', { class: 'knowledge__note', text: kc ? `已按知识点 ${kc} 筛选；名称必须精确匹配。` : '名称必须精确匹配，不做模糊检索。' }),
    result,
  ]) })
}

function formulaEntry(item) {
  const formula = el('div', { class: 'knowledge__latex' })
  katex.render(String(item?.latex || ''), formula, { throwOnError: false, displayMode: true })
  return el('article', { class: 'knowledge__formula-entry' }, [
    el('h3', { text: item?.name || item?.fm_id || '公式' }),
    formula,
    el('p', {}, [el('strong', { text: '适用条件：' }), inlineMath(item?.conditions || '—')]),
    item?.counterexample ? el('p', {}, [el('strong', { text: '反例：' }), inlineMath(item.counterexample)]) : null,
    el('p', { class: 'knowledge__note', text: `知识点：${(item?.kc_ids || []).join('、') || '—'} · ${item?.fm_id || '—'}` }),
  ].filter(Boolean))
}

/** 把 $...$ 数学片段交给 KaTeX，其余文本保持纯文本节点。 */
function inlineMath(value) {
  const wrapper = el('span', { class: 'knowledge__inline-math' })
  const pattern = /(\$[^$]+\$)/g
  const text = String(value || '')
  let cursor = 0
  for (const match of text.matchAll(pattern)) {
    if (match.index > cursor) wrapper.append(txt(text.slice(cursor, match.index)))
    const math = el('span')
    katex.render(match[0].slice(1, -1), math, { throwOnError: false })
    wrapper.append(math)
    cursor = match.index + match[0].length
  }
  if (cursor < text.length) wrapper.append(txt(text.slice(cursor)))
  return wrapper
}

/** 渲染 OCR chunk 中由离线管线保留的 $$...$$ / $...$ 片段。 */
function renderMixedMath(value) {
  const wrapper = el('div', { class: 'knowledge__mixed-math' })
  const source = String(value || '')
  const pattern = /(\$\$[\s\S]*?\$\$|\$[^$\n]+?\$)/g
  let cursor = 0
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) wrapper.append(txt(source.slice(cursor, match.index)))
    const token = match[0]
    const display = token.startsWith('$$')
    const latex = token.slice(display ? 2 : 1, display ? -2 : -1)
    wrapper.append(renderMathSafe(latex, display))
    cursor = match.index + token.length
  }
  if (cursor < source.length) wrapper.append(txt(source.slice(cursor)))
  return wrapper
}

function renderMathSafe(latex, displayMode) {
  const normalized = String(latex || '')
    .replace(/\\_\{/g, '_{')
    .replace(/\\sum_\{j=1\}\^\{\*\}/g, '\\sum_{j=1}^{n}')
  const target = el(displayMode ? 'div' : 'span', { class: displayMode ? 'knowledge__math-display' : 'knowledge__inline-math' })
  try {
    katex.render(normalized, target, { throwOnError: true, strict: 'ignore', displayMode })
  } catch {
    const fallback = el(displayMode ? 'pre' : 'code', { class: 'knowledge__math-fallback', text: normalized })
    fallback.title = 'OCR 公式无法解析，已显示原始 LaTeX'
    return fallback
  }
  return target
}

function candidateList(nodes) {
  return el('div', { class: 'knowledge__candidates' }, [
    el('p', { class: 'knowledge__note', text: '可能对应的知识点：' }),
    el('ul', { class: 'knowledge__list' }, nodes.map((node) => el('li', {}, [
      el('a', {
        class: 'knowledge__chip',
        href: `#/knowledge?kc=${encodeURIComponent(node.kc_id)}`,
        text: `${node.name}（${node.kc_id}）`,
      }),
    ]))),
  ])
}

function knowledgeSearch(tree) {
  const input = el('input', {
    class: 'knowledge__input',
    type: 'search',
    placeholder: '输入中文知识点，例如“贝叶斯”或“条件”',
    maxlength: 64,
    'aria-label': '知识点名称',
  })
  const result = el('div', { class: 'knowledge__formula-result', role: 'status', 'aria-live': 'polite' })
  const form = el('form', { class: 'knowledge__form' }, [
    input,
    el('button', { class: 'button button--primary', type: 'submit', text: '查找知识点' }),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    const query = input.value.trim()
    if (!query) {
      mount(result, notice({ message: '请输入知识点名称。', tone: 'warn' }))
      return
    }
    const resolved = resolveKnowledgeQuery(tree.nodes, query)
    if (!resolved.selected) {
      mount(result, notice({ message: `未识别输入“${query}”。`, tone: 'warn' }))
      return
    }
    navigate(`#/knowledge?kc=${encodeURIComponent(resolved.selected.kc_id)}`)
  })
  return card({ title: '知识点中文检索', body: el('div', { class: 'knowledge__formula' }, [
    form,
    el('p', { class: 'knowledge__note', text: '支持名称、简称和部分名称；提交后使用稳定 kc_id 上溯。' }),
    result,
  ]) })
}

function sourceLine(tree) {
  return el('p', {
    class: 'knowledge__source',
    text: tree.live
      ? '数据来源：GET /api/knowledge/tree（真实接口）'
      : `数据来源：契约 examples 假数据 —— 接口尚未实现（${tree.reason}）`,
  })
}

/** F9 的展示：全量 + 计数；空集与缺环都**显式**说话（不得静默）。 */
async function traceBlock(tree, kc) {
  let origin
  if (kc) {
    const resolved = resolveKnowledgeQuery(tree.nodes, kc)
    origin = resolved.selected
      ? { ids: [resolved.selected.kc_id], label: `${resolved.selected.name}（${resolved.selected.kc_id}）`, note: '' }
      : { ids: [], label: kc, note: `未识别输入“${kc}”，不能当作“没有前置知识”。` }
  } else {
    origin = await resolveStarts(kc)
  }
  const traced = tracePrerequisites(tree.nodes, origin.ids)
  const countLine = el('p', {
    class: 'knowledge__count',
    text: `沿依赖上溯到 ${traced.ids.length} 个前置知识点（起点 ${origin.label}，全量显示、不截断）`,
  })
  const blocks = [card({ title: '依赖上溯（F9）', body: countLine })]

  if (!traced.ids.length) {
    blocks.push(emptyState({ title: EMPTY_TRACE_MESSAGE, hint: '起点本身没有可上溯的前置知识点。' }))
  } else {
    blocks.push(el('ul', { class: 'knowledge__list' }, traced.ids.map((id) => el('li', {}, [
      el('span', { class: 'knowledge__chip', text: `${label(tree.nodes, id)}（${id}）` }),
    ]))))
  }
  if (traced.missing.length) {
    blocks.push(notice({
      message: `缺环：依赖链引用了图谱里不存在的知识点 —— ${traced.missing.join(' · ')}（不计入上溯集合）`,
      tone: 'warn',
    }))
  }
  if (traced.unknownStarts.length) {
    blocks.push(notice({
      message: `起点不在图谱里 —— ${traced.unknownStarts.join(' · ')}（如实报出，不当作"没有薄弱点"）`,
      tone: 'warn',
    }))
  }
  if (origin.note) blocks.push(notice({ message: origin.note, tone: 'warn' }))
  return el('div', {}, blocks)
}

/** 起点优先级（计划 §4.6 写死）：`?kc=` → 错题知识点集合 → 都没有 ⇒ 空集文案那条路。 */
async function resolveStarts(kc) {
  if (kc) return { ids: [kc], label: `?kc=${kc}`, note: '' }
  try {
    const wrong = await loadWrongKcIds()
    const note = wrong.complete ? '' : '错题列表未取全（触到翻页上限或中途失败）—— 结果不是全量'
    return { ids: wrong.ids, label: '错题知识点', note }
  } catch (error) {
    return {
      ids: FALLBACK_WRONG_KC_IDS,
      label: '契约 examples 假数据',
      note: `GET /api/me/wrong 尚未实现（${error?.message ?? '接口不可用'}）—— 用契约 examples 演示`,
    }
  }
}

function label(nodes, kcId) {
  return knowledgeLabel(nodes, kcId)
}

register('#/knowledge', render)
