/** 独立概率可视化页：标准目录、交互曲线和个人资产。 */
import { el, mount, qs } from '../../core/dom.js'
import { del, get, patch, post } from '../../core/api.js'
import { navigate, parse, register } from '../../core/router.js'
import { DISTRIBUTIONS, DISTRIBUTION_BY_ID } from '../../core/visualization.js'
import {
  card, emptyState, evidenceCard, notice, renderMixedMath, skeleton, visualizationChart,
} from '../../components/index.js'

if (!document.querySelector('link[data-visualizations-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet', href: '/features/visualizations/styles.css', dataset: { visualizationsStyle: 'true' },
  }))
}

const DEFAULT_PARAMETERS = {
  bernoulli: { p: 0.5 }, binomial: { n: 10, p: 0.3 },
  negative_binomial: { r: 5, p: 0.4 }, geometric: { p: 0.3 },
  hypergeometric: { N: 50, K: 10, n: 8 }, poisson: { lambda: 3 },
  uniform: { min: 0, max: 1 }, exponential: { lambda: 1 },
  normal: { mean: 0, stddev: 1 }, chi_square: { df: 5 }, student_t: { df: 8 }, f: { df1: 6, df2: 20 },
}

const PARAMETER_LABELS = {
  p: 'p', n: 'n', r: 'r', lambda: 'λ', min: 'a', max: 'b', mean: 'μ', stddev: 'σ', N: 'N', K: 'K', df: '自由度', df1: 'df₁', df2: 'df₂',
}

const state = {
  catalog: null,
  personal: [],
  tab: 'catalog',
  selected: null,
  selectedIsPersonal: false,
  spec: null,
  hits: [],
  evidenceState: '',
  query: '',
  status: '',
}

let chartTimer = null

function currentMain() { return qs('#app-main') }

function clone(value) { return JSON.parse(JSON.stringify(value)) }

function assetFormulas(asset) {
  const ids = asset?.formula_ids || (asset?.distribution_ids || []).map((id) => DISTRIBUTION_BY_ID[id]?.formula_id).filter(Boolean)
  return (ids || []).map((id) => state.catalog?.formulas?.[id]).filter(Boolean)
}

function allFormulaIdsForSpec(spec) {
  if (!spec) return []
  if (spec.kind === 'pmf_pdf_cdf') return spec.series.map((series) => DISTRIBUTION_BY_ID[series.distribution]?.formula_id).filter(Boolean)
  if (spec.kind === 'bayes_update') return ['fm_bayes']
  if (spec.kind === 'clt_sampling') return ['fm_central_limit']
  return ['fm_law_large_numbers']
}

function paramField(key, value, onChange) {
  const input = el('input', {
    class: 'visualization-field__input', type: 'number', step: 'any', value,
    'aria-label': PARAMETER_LABELS[key] || key,
  })
  input.addEventListener('input', () => onChange(Number(input.value)))
  return el('label', { class: 'visualization-field' }, [
    el('span', { class: 'visualization-field__label', text: PARAMETER_LABELS[key] || key }), input,
  ])
}

function distributionParameters(series, onChange) {
  const definition = DISTRIBUTION_BY_ID[series.distribution]
  return el('div', { class: 'visualization-fields' }, (definition?.parameters || []).map((key) => paramField(
    key, series.parameters[key], (value) => { series.parameters[key] = value; onChange() },
  )))
}

function seriesEditor(series, index, onChange, remove) {
  const select = el('select', { class: 'visualization-field__input', 'aria-label': `第 ${index + 1} 条曲线分布` },
    DISTRIBUTIONS.filter((item) => item.category === DISTRIBUTION_BY_ID[state.spec.series[0].distribution]?.category).map((item) => el('option', {
      value: item.id, text: item.label, selected: item.id === series.distribution,
    })))
  select.addEventListener('change', () => {
    series.distribution = select.value
    series.parameters = clone(DEFAULT_PARAMETERS[select.value])
    series.label = DISTRIBUTION_BY_ID[select.value].label
    redrawAll()
  })
  const labelInput = el('input', { class: 'visualization-field__input', type: 'text', value: series.label, maxlength: '64' })
  labelInput.addEventListener('input', () => { series.label = labelInput.value; scheduleChart() })
  return el('fieldset', { class: 'visualization-series' }, [
    el('legend', { text: `曲线 ${index + 1}` }),
    el('div', { class: 'visualization-fields' }, [
      el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: '分布' }), select]),
      el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: '名称' }), labelInput]),
    ]),
    distributionParameters(series, scheduleChart),
    state.spec.series.length > 1 ? el('button', { class: 'button', type: 'button', text: '删除曲线', onclick: remove }) : null,
  ].filter(Boolean))
}

function numericField(label, value, onChange, attrs = {}) {
  const input = el('input', { class: 'visualization-field__input', type: 'number', step: attrs.step || 'any', value, min: attrs.min, max: attrs.max })
  input.addEventListener('input', () => onChange(Number(input.value)))
  return el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: label }), input])
}

function editorControls() {
  if (state.spec.kind === 'pmf_pdf_cdf') {
    return el('div', { class: 'visualization-editor' }, [
      el('div', { class: 'visualization-toolbar' }, state.spec.display.views.map((view) => el('button', {
        class: view === state.spec.display.views[0] ? 'button button--primary' : 'button', type: 'button', text: view.toUpperCase(),
        onclick: () => { state.spec.display.views = [view, ...state.spec.display.views.filter((item) => item !== view)]; redrawAll() },
      }))),
      ...state.spec.series.map((series, index) => seriesEditor(series, index, scheduleChart, () => {
        state.spec.series.splice(index, 1); redrawAll()
      })),
      state.spec.series.length < 4 ? el('button', { class: 'button', type: 'button', text: '添加比较曲线', onclick: () => {
        const source = state.spec.series[0]
        state.spec.series.push({ series_id: `series_${state.spec.series.length + 1}`, label: `${source.label} 比较`, distribution: source.distribution, parameters: clone(source.parameters) })
        redrawAll()
      } }) : null,
    ].filter(Boolean))
  }
  if (state.spec.kind === 'bayes_update') {
    return el('div', { class: 'visualization-editor' }, state.spec.parameters.hypotheses.map((hypothesis) => el('fieldset', { class: 'visualization-series' }, [
      el('legend', { text: hypothesis.label }),
      el('div', { class: 'visualization-fields' }, [
        numericField('先验', hypothesis.prior, (value) => { hypothesis.prior = value; scheduleChart() }, { min: 0, max: 1, step: 0.01 }),
        numericField('似然', hypothesis.likelihood, (value) => { hypothesis.likelihood = value; scheduleChart() }, { min: 0, max: 1, step: 0.01 }),
      ]),
    ])))
  }
  const params = state.spec.parameters
  const dist = params.base_distribution || params.distribution
  const distributionKey = state.spec.kind === 'clt_sampling' ? 'base_distribution' : 'distribution'
  const distributionSelect = el('select', { class: 'visualization-field__input' }, DISTRIBUTIONS.map((item) => el('option', {
    value: item.id, text: item.label, selected: item.id === dist,
  })))
  distributionSelect.addEventListener('change', () => {
    params[distributionKey] = distributionSelect.value
    params.distribution_parameters = clone(DEFAULT_PARAMETERS[distributionSelect.value])
    redrawAll()
  })
  return el('div', { class: 'visualization-editor' }, [
    el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: '基础分布' }), distributionSelect]),
    el('div', { class: 'visualization-fields' }, DISTRIBUTION_BY_ID[dist].parameters.map((key) => paramField(key, params.distribution_parameters[key], (value) => {
      params.distribution_parameters[key] = value; redrawAll()
    }))),
    el('div', { class: 'visualization-fields' }, [
      numericField('样本量', params.sample_size, (value) => { params.sample_size = value; scheduleChart() }, { min: 1, max: 100000, step: 1 }),
      numericField('重复次数', params.repetitions, (value) => { params.repetitions = value; scheduleChart() }, { min: 10, max: 100000, step: 1 }),
      numericField('seed', params.seed, (value) => { params.seed = value; scheduleChart() }, { min: 0, max: 2147483647, step: 1 }),
    ]),
    el('p', { class: 'visualization-note', text: `当前基础分布：${DISTRIBUTION_BY_ID[dist]?.label || dist}` }),
  ])
}

function redrawAll() {
  const main = currentMain()
  if (!main) return
  mount(main, pageNode())
  if (state.selected) drawEvidence()
}

function drawChart() {
  const slot = qs('[data-viz-slot]')
  if (!slot) return
  mount(slot, visualizationChart(state.spec, {
    selectedView: state.spec.display?.views?.[0],
    onSelect: (x) => { if (state.spec.display) state.spec.display.selected_x = x },
  }))
}

function scheduleChart() {
  clearTimeout(chartTimer)
  chartTimer = setTimeout(drawChart, 120)
}

async function loadEvidence(asset) {
  state.hits = []
  state.evidenceState = 'loading'
  const evidenceSlot = qs('[data-viz-evidence]')
  if (evidenceSlot) mount(evidenceSlot, skeleton({ lines: 2 }))
  try {
    const query = asset?.evidence_query || (asset?.title ? `${asset.title} 概率论` : state.spec?.title || '概率分布')
    const params = new URLSearchParams({ query, limit: '3' })
    const body = await get(`/api/knowledge/search?${params.toString()}`, { silent: true })
    state.hits = Array.isArray(body?.hits) ? body.hits : []
    if (state.spec) state.spec.evidence_refs = state.hits.map((hit) => String(hit.cite_id || '')).filter(Boolean).slice(0, 3)
    state.evidenceState = state.hits.length ? 'ok' : (body?.status === 'unavailable' ? 'unavailable' : 'empty')
  } catch {
    state.evidenceState = 'unavailable'
  }
  drawEvidence()
}

function drawEvidence() {
  const slot = qs('[data-viz-evidence]')
  if (!slot) return
  if (state.evidenceState === 'loading') return mount(slot, skeleton({ lines: 2 }))
  if (!state.hits.length) return mount(slot, notice({
    message: state.evidenceState === 'unavailable' ? '教材证据暂不可用；图形和计算仍可继续使用。' : '未检索到对应教材证据；本图仍按标准定义计算。',
    tone: 'warn',
  }))
  mount(slot, el('div', { class: 'visualization-evidence' }, state.hits.map((hit) => evidenceCard(hit, { collapsed: true }))))
}

function savePanel() {
  const title = el('input', { class: 'visualization-field__input', type: 'text', value: state.selected?.title || state.spec.title, maxlength: '120' })
  const summary = el('textarea', { class: 'visualization-field__input', rows: '3', maxlength: '500', text: state.selected?.summary || '' })
  const tags = el('input', { class: 'visualization-field__input', type: 'text', value: (state.selected?.tags || []).join('，'), placeholder: '用逗号分隔，最多 10 个' })
  const status = el('div', { class: 'visualization-note', role: 'status' })
  const payload = () => ({ spec: state.spec, title: title.value.trim(), summary: summary.value.trim(), tags: tags.value.split(/[，,]/).map((item) => item.trim()).filter(Boolean).slice(0, 10) })
  const saveNew = el('button', { class: 'button button--primary', type: 'button', text: '另存为我的可视化', onclick: async () => {
    saveNew.disabled = true
    try { const item = await post('/api/me/visualizations', { ...payload(), source_kind: 'page_saved' }); mount(status, notice({ message: `已保存《${item.title}》。`, tone: 'success' })); await refreshPersonal() }
    catch (error) { mount(status, notice({ message: `保存失败：${error.message}`, tone: 'danger' })) }
    finally { saveNew.disabled = false }
  } })
  const update = state.selectedIsPersonal ? el('button', { class: 'button', type: 'button', text: '更新当前资产', onclick: async () => {
    update.disabled = true
    try { const item = await patch(`/api/me/visualizations/${state.selected.asset_id}`, { ...payload(), expected_revision: state.selected.revision }); state.selected = item; mount(status, notice({ message: `已更新到 revision ${item.revision}。`, tone: 'success' })) }
    catch (error) { mount(status, notice({ message: `更新失败：${error.message}`, tone: 'danger' }) ) }
    finally { update.disabled = false }
  } }) : null
  return card({ title: '保存个人资产', body: el('div', { class: 'visualization-save' }, [
    el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: '标题' }), title]),
    el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: '摘要' }), summary]),
    el('label', { class: 'visualization-field' }, [el('span', { class: 'visualization-field__label', text: '标签' }), tags]),
    el('div', { class: 'visualization-toolbar' }, [saveNew, update].filter(Boolean)), status,
    el('p', { class: 'visualization-note', text: '保存的是参数化 spec、摘要和证据引用，不保存完整聊天。默认仅自己可见。' }),
  ]) })
}

function detailNode() {
  const formulas = assetFormulas(state.selected).concat(allFormulaIdsForSpec(state.spec).map((id) => state.catalog.formulas[id]).filter(Boolean))
  const unique = [...new Map(formulas.map((item) => [item.fm_id, item])).values()]
  return el('div', { class: 'visualization-detail' }, [
    el('div', { class: 'visualization-detail__head' }, [
      el('div', {}, [el('h2', { text: state.selected?.title || state.spec.title }),
        el('p', { class: 'page__subtitle', text: state.selected?.summary || '基于标准定义计算；参数和取值范围由前端确定性渲染。' })]),
      el('a', { class: 'button', href: `#/visualizations?tab=${state.tab}`, text: '返回资产库' }),
    ]),
    formulaPanel(unique),
    el('div', { class: 'visualization-layout' }, [
      el('div', { class: 'visualization-canvas', 'data-viz-slot': '' }, [visualizationChart(state.spec, {
        selectedView: state.spec.display?.views?.[0],
        onSelect: (x) => { if (state.spec.display) state.spec.display.selected_x = x },
      })]),
      el('aside', { class: 'visualization-controls' }, [editorControls()]),
    ]),
    card({ title: '教材证据', body: el('div', { 'data-viz-evidence': '' }) }),
    savePanel(),
  ])
}

function formulaPanel(formulas) {
  if (!formulas.length) return null
  return card({ title: '公式与定义', body: el('div', { class: 'visualization-formulas' }, formulas.map((formula) => el('article', {}, [
    el('h3', { text: formula.name }), el('div', { class: 'visualization-formula' }, [renderMixedMath(`$$${formula.latex}$$`)]),
    formula.conditions ? el('p', { class: 'visualization-note', text: formula.conditions }) : null,
  ].filter(Boolean)))) })
}

function galleryCard(item, personal = false) {
  return el('article', { class: 'visualization-card' }, [
    el('div', { class: 'visualization-card__head' }, [el('h3', { text: item.title }), el('span', { class: 'visualization-badge', text: personal ? '我的' : '课程' })]),
    el('p', { text: item.summary || '参数化概率可视化' }),
    el('div', { class: 'visualization-tags' }, (item.tags || []).map((tag) => el('span', { text: tag }))),
    el('div', { class: 'visualization-toolbar' }, [
      el('a', { class: 'button button--primary', href: `#/visualizations?tab=${personal ? 'mine' : 'catalog'}&asset=${encodeURIComponent(item.asset_id)}`, text: '打开' }),
      personal ? el('button', { class: 'button', type: 'button', text: '带入学习助手', disabled: true, title: 'Agent 运行时接入后启用' }) : null,
      personal ? el('button', { class: 'button', type: 'button', text: '删除', onclick: async () => {
        if (!window.confirm(`删除《${item.title}》？`)) return
        await del(`/api/me/visualizations/${item.asset_id}`); await refreshPersonal(); redrawAll()
      } }) : null,
    ].filter(Boolean)),
  ])
}

function galleryNode() {
  const input = el('input', { class: 'visualization-field__input', type: 'search', placeholder: '搜索标题、摘要或标签', value: state.query })
  const search = el('button', { class: 'button', type: 'button', text: '检索', onclick: async () => { state.query = input.value.trim(); if (state.tab === 'mine') await refreshPersonal(); redrawAll() } })
  const rawItems = state.tab === 'mine' ? state.personal : (state.catalog?.assets || [])
  const needle = state.query.toLowerCase()
  const items = needle ? rawItems.filter((item) => `${item.title} ${item.summary} ${(item.tags || []).join(' ')}`.toLowerCase().includes(needle)) : rawItems
  return el('div', { class: 'visualization-page' }, [
    el('header', { class: 'page__header' }, [el('div', { class: 'page__titles' }, [el('h1', { class: 'page__title', text: '概率可视化' }), el('p', { class: 'page__subtitle', text: '确定性计算 · SVG 交互 · 可保存为个人资产' })])]),
    el('nav', { class: 'visualization-tabs', 'aria-label': '可视化资产范围' }, [
      el('button', { class: state.tab === 'catalog' ? 'button button--primary' : 'button', type: 'button', text: '课程可视化', onclick: async () => { state.tab = 'catalog'; state.query = ''; navigate('#/visualizations?tab=catalog') } }),
      el('button', { class: state.tab === 'mine' ? 'button button--primary' : 'button', type: 'button', text: '我的可视化', onclick: async () => { state.tab = 'mine'; state.query = ''; await refreshPersonal(); navigate('#/visualizations?tab=mine') } }),
    ]),
    el('div', { class: 'visualization-search' }, [input, search]),
    items.length ? el('div', { class: 'visualization-grid' }, items.map((item) => galleryCard(item, state.tab === 'mine'))) : emptyState({ title: state.tab === 'mine' ? '还没有个人可视化' : '暂无标准资产', hint: state.tab === 'mine' ? '打开课程资产并保存当前配置。' : '检查内容目录与接口。' }),
  ])
}

function pageNode() {
  return state.selected && state.spec ? detailNode() : galleryNode()
}

async function refreshPersonal() {
  try {
    const params = new URLSearchParams({ limit: '100', q: state.query })
    const body = await get(`/api/me/visualizations?${params.toString()}`, { silent: true })
    state.personal = Array.isArray(body?.items) ? body.items : []
  } catch { state.personal = [] }
}

function pickAsset(route) {
  const assetId = route.query?.asset
  if (!assetId) { state.selected = null; state.spec = null; return null }
  const pool = state.tab === 'mine' ? state.personal : (state.catalog?.assets || [])
  return pool.find((item) => item.asset_id === assetId) || null
}

export async function renderVisualizations(route = parse()) {
  const main = currentMain(); if (!main) return
  state.tab = route.query?.tab === 'mine' ? 'mine' : 'catalog'
  mount(main, skeleton({ lines: 5 }))
  try {
    if (!state.catalog) state.catalog = await get('/api/visualizations/catalog')
    if (state.tab === 'mine') await refreshPersonal()
    const selected = pickAsset(route)
    if (selected) {
      state.selected = selected
      state.selectedIsPersonal = state.tab === 'mine'
      if (state.selectedIsPersonal) {
        state.selected = await get(`/api/me/visualizations/${selected.asset_id}`)
        state.spec = clone(state.selected.spec)
      } else {
        state.spec = clone(selected.spec)
      }
      mount(main, pageNode())
      await loadEvidence(selected)
    } else {
      state.selected = null; state.spec = null
      mount(main, pageNode())
    }
  } catch (error) {
    mount(main, el('div', { class: 'visualization-page' }, [notice({ message: `可视化页加载失败：${error.message || '未知错误'}`, tone: 'danger' })]))
  }
}

register('#/visualizations', renderVisualizations)
