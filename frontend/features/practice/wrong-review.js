/** 练习页内的错题复习视图；保留 #/wrong 深链接但不再维护第二套一级页面。 */
import { el, mount, qs } from '../../core/dom.js'
import { navigate } from '../../core/router.js'
import { get } from '../../core/api.js'
import { card, table, notice, emptyState, skeleton } from '../../components/index.js'
import { knowledgeLabel, loadKnowledgeNodes, resolveKnowledgeQuery } from '../../core/knowledge.js'

if (!document.querySelector('link[data-wrong-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/wrong/styles.css',
    dataset: { wrongStyle: 'true' },
  }))
}

let seq = 0
let state = null
let mainEl = null

function itemId(row) {
  return row?.item_id || row?.prob_id || row?.problem?.prob_id || ''
}

function itemStem(row) {
  return row?.stem || row?.problem?.stem || row?.item?.stem || itemId(row) || '题目内容暂不可用'
}

function itemKcs(row) {
  return Array.isArray(row?.kc_ids) ? row.kc_ids : []
}

function redoHref(row, kc) {
  const query = new URLSearchParams()
  if (itemId(row)) query.set('item', itemId(row))
  if (kc) query.set('kc', kc)
  return `#/practice?${query.toString()}`
}

function filterForm() {
  const input = el('input', {
    class: 'practice-filter__input',
    type: 'search',
    list: 'practice-review-kc-options',
    placeholder: '输入中文知识点，例如“贝叶斯”或“条件”',
    value: state.kcQuery || '',
  })
  const options = el('datalist', { id: 'practice-review-kc-options' }, state.nodes.map((node) => el('option', {
    value: node.name,
    label: `${node.kc_id} · 第${node.chapter}章`,
  })))
  const form = el('form', { class: 'practice-filter' }, [
    input,
    options,
    el('button', { class: 'button button--primary', type: 'submit', text: '筛选' }),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    const raw = input.value.trim()
    if (!raw) {
      navigate('#/practice?view=wrong')
      return
    }
    const resolved = resolveKnowledgeQuery(state.nodes, raw)
    if (!resolved.selected) {
      state.filterError = `未找到知识点“${raw}”，请从候选名称中选择。`
      draw()
      return
    }
    navigate(`#/practice?view=wrong&kc=${encodeURIComponent(resolved.selected.kc_id)}`)
  })
  return form
}

function groupCard(kc, rows) {
  const body = table({
    columns: [
      { key: 'stem', label: '题目', render: (row) => el('span', { text: itemStem(row) }) },
      { key: 'source', label: '来源', render: (row) => row?.source === 'wrong_review' ? '错题重做' : '练习' },
      { key: 'reason', label: '错因 / 作答', render: (row) => row?.mistake_id || row?.answer_raw || '待补充错因' },
      { key: 'redo', label: '操作', render: (row) => el('a', { class: 'practice-problem-link', href: redoHref(row, kc), text: '重做' }) },
    ],
    rows,
    empty: '暂无错题',
  })
  return card({ title: `${knowledgeLabel(state.nodes, kc)}（${rows.length}）`, body })
}

function reviewGroups() {
  if (!state.items.length) return emptyState({ title: '暂无错题', hint: '答错且被判定链记录后，错题会出现在这里。' })
  const groups = new Map()
  for (const row of state.items) {
    const kc = itemKcs(row)[0] || 'kc_unknown'
    if (!groups.has(kc)) groups.set(kc, [])
    groups.get(kc).push(row)
  }
  return el('div', { class: 'wrong-groups' }, [...groups].map(([kc, rows]) => groupCard(kc, rows)))
}

function draw() {
  if (!mainEl || !state) return
  mount(mainEl, el('section', { class: 'page wrong-page', dataset: { block: 'practice-wrong-view' } }, [
    el('header', { class: 'page__header' }, [
      el('div', { class: 'page__titles' }, [
        el('h1', { class: 'page__title', text: '错题复习' }),
        el('p', { class: 'page__subtitle', text: '练习闭环 · 按知识点筛选 · 可重做' }),
      ]),
      el('div', { class: 'page__toolbar' }, [
        el('a', { class: 'button button--primary', href: '#/practice', text: '返回刷题' }),
      ]),
    ]),
    state.error ? notice({ message: state.error, tone: 'danger' }) : null,
    state.filterError ? notice({ message: state.filterError, tone: 'warn' }) : null,
    card({ title: '按知识点筛选', body: filterForm() }),
    reviewGroups(),
  ].filter(Boolean)))
}

async function fetchWrong(kc) {
  const query = new URLSearchParams({ limit: '50' })
  if (kc) query.set('kc', kc)
  const page = await get(`/api/me/wrong?${query.toString()}`)
  return Array.isArray(page?.items) ? page.items : []
}

export async function renderWrongReview(route = { query: {} }) {
  const main = qs('#app-main')
  if (!main) return
  const current = ++seq
  mainEl = main
  mount(main, el('section', { class: 'page wrong-page' }, [card({ title: '错题复习', body: skeleton({ lines: 4 }) })]))
  let nodes = []
  let items = []
  let error = ''
  try {
    nodes = await loadKnowledgeNodes()
  } catch {
    nodes = []
  }
  try {
    items = await fetchWrong(route.query.kc || '')
  } catch (err) {
    error = `错题加载失败：${err?.message || '未知错误'}`
  }
  if (current !== seq) return
  state = { nodes, items, error, filterError: '', kcQuery: route.query.kc || '' }
  draw()
}
