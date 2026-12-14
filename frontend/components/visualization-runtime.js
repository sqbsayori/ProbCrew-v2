/** 可嵌入学习助手右栏的可编辑概率可视化运行时。 */
import { el, mount, qs } from '../core/dom.js'
import { get, post } from '../core/api.js'
import { DISTRIBUTIONS, DISTRIBUTION_BY_ID } from '../core/visualization.js'
import {
  card,
  evidenceCard,
  formField,
  formulaSurface,
  notice,
  renderMixedMath,
  skeleton,
  visualizationChart,
} from './index.js'

if (!document.querySelector('link[data-visualizations-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet', href: '/features/visualizations/styles.css', dataset: { visualizationsStyle: 'true' },
  }))
}

const DEFAULT_PARAMETERS = {
  bernoulli: { p: 0.5 }, binomial: { n: 10, p: 0.3 }, negative_binomial: { r: 5, p: 0.4 },
  geometric: { p: 0.3 }, hypergeometric: { N: 50, K: 10, n: 8 }, poisson: { lambda: 3 },
  uniform: { min: 0, max: 1 }, exponential: { lambda: 1 }, normal: { mean: 0, stddev: 1 },
  chi_square: { df: 5 }, student_t: { df: 8 }, f: { df1: 6, df2: 20 },
}
const PARAMETER_LABELS = { p: 'p', n: 'n', r: 'r', lambda: 'λ', min: 'a', max: 'b', mean: 'μ', stddev: 'σ', N: 'N', K: 'K', df: '自由度', df1: 'df₁', df2: 'df₂' }

function clone(value) { return JSON.parse(JSON.stringify(value)) }

function formulaIdsForSpec(spec) {
  if (!spec) return []
  if (spec.kind === 'pmf_pdf_cdf') return spec.series.map((series) => DISTRIBUTION_BY_ID[series.distribution]?.formula_id).filter(Boolean)
  if (spec.kind === 'bayes_update') return ['fm_bayes']
  if (spec.kind === 'clt_sampling') return ['fm_central_limit']
  return ['fm_law_large_numbers']
}

function assetFormulaIds(asset, spec) {
  return [...new Set([...(asset?.formula_ids || []), ...formulaIdsForSpec(spec)])]
}

export async function createVisualizationRuntime({ host, asset = null, spec = null, catalog = null, onComplete = () => {} }) {
  let currentSpec = spec ? clone(spec) : null
  let currentAsset = asset ? clone(asset) : null
  let currentCatalog = catalog
  let destroyed = false
  let chartTimer = null
  let evidenceStatus = 'idle'
  let evidenceHits = []

  const loadAsset = async () => {
    if (!currentCatalog) currentCatalog = await get('/api/visualizations/catalog')
    if (currentSpec) return
    if (currentAsset?.source === 'personal' && currentAsset.asset_id) {
      currentAsset = await get(`/api/me/visualizations/${encodeURIComponent(currentAsset.asset_id)}`)
      currentSpec = clone(currentAsset.spec)
      return
    }
    const assetId = currentAsset?.asset_id || ''
    const found = (currentCatalog?.assets || []).find((item) => item.asset_id === assetId)
    if (!found) throw new Error('可视化资产不存在')
    currentAsset = found
    currentSpec = clone(found.spec)
  }

  const paramField = (key, value, onChange) => {
    const input = el('input', { class: 'ui-input', type: 'number', step: 'any', value, 'aria-label': PARAMETER_LABELS[key] || key })
    input.addEventListener('input', () => onChange(Number(input.value)))
    return formField({ label: PARAMETER_LABELS[key] || key, control: input })
  }

  const numericField = (label, value, onChange, attrs = {}) => {
    const input = el('input', { class: 'ui-input', type: 'number', step: attrs.step || 'any', value, min: attrs.min, max: attrs.max })
    input.addEventListener('input', () => onChange(Number(input.value)))
    return formField({ label, control: input })
  }

  const scheduleChart = () => {
    clearTimeout(chartTimer)
    chartTimer = setTimeout(drawChart, 100)
  }

  const drawChart = () => {
    if (destroyed) return
    const slot = qs('[data-sidebar-viz-slot]', host)
    if (!slot) return
    mount(slot, visualizationChart(currentSpec, {
      selectedView: currentSpec.display?.views?.[0],
      onSelect: (x) => { if (currentSpec.display) currentSpec.display.selected_x = x },
    }))
  }

  const distributionParameters = (series) => el('div', { class: 'visualization-fields' }, (DISTRIBUTION_BY_ID[series.distribution]?.parameters || []).map((key) => paramField(
    key, series.parameters[key], (value) => { series.parameters[key] = value; scheduleChart() },
  )))

  const seriesEditor = (series, index) => el('fieldset', { class: 'visualization-series' }, [
    el('legend', { text: `曲线 ${index + 1}` }),
    el('div', { class: 'visualization-fields' }, [
      formField({ label: '名称', control: el('input', {
        class: 'ui-input', type: 'text', value: series.label, maxlength: '64',
        oninput: (event) => { series.label = event.currentTarget.value; scheduleChart() },
      }) }),
      formField({ label: '分布', control: el('select', {
        class: 'ui-input', onchange: (event) => {
          series.distribution = event.currentTarget.value
          series.parameters = clone(DEFAULT_PARAMETERS[series.distribution])
          series.label = DISTRIBUTION_BY_ID[series.distribution].label
          render()
        },
      }, DISTRIBUTIONS.filter((item) => item.category === DISTRIBUTION_BY_ID[series.distribution]?.category).map((item) => el('option', { value: item.id, text: item.label, selected: item.id === series.distribution }))) }),
    ]),
    distributionParameters(series),
    currentSpec.series.length > 1 ? el('button', {
      class: 'button', type: 'button', text: '删除曲线',
      onclick: () => { currentSpec.series.splice(index, 1); render() },
    }) : null,
  ].filter(Boolean))

  const editorControls = () => {
    if (currentSpec.kind === 'pmf_pdf_cdf') {
      return el('div', { class: 'visualization-editor' }, [
        el('div', { class: 'visualization-toolbar' }, currentSpec.display.views.map((view) => el('button', {
          class: view === currentSpec.display.views[0] ? 'button button--primary' : 'button', type: 'button', text: view.toUpperCase(),
          onclick: () => { currentSpec.display.views = [view, ...currentSpec.display.views.filter((item) => item !== view)]; render() },
        }))),
        ...currentSpec.series.map(seriesEditor),
        currentSpec.series.length < 4 ? el('button', {
          class: 'button', type: 'button', text: '添加比较曲线',
          onclick: () => {
            const source = currentSpec.series[0]
            currentSpec.series.push({ series_id: `series_${currentSpec.series.length + 1}`, label: `${source.label} 比较`, distribution: source.distribution, parameters: clone(source.parameters) })
            render()
          },
        }) : null,
      ].filter(Boolean))
    }
    if (currentSpec.kind === 'bayes_update') {
      return el('div', { class: 'visualization-editor' }, currentSpec.parameters.hypotheses.map((hypothesis) => el('fieldset', { class: 'visualization-series' }, [
        el('legend', { text: hypothesis.label }),
        el('div', { class: 'visualization-fields' }, [
          numericField('先验', hypothesis.prior, (value) => { hypothesis.prior = value; scheduleChart() }, { min: 0, max: 1, step: 0.01 }),
          numericField('似然', hypothesis.likelihood, (value) => { hypothesis.likelihood = value; scheduleChart() }, { min: 0, max: 1, step: 0.01 }),
        ]),
      ])))
    }
    const params = currentSpec.parameters
    const distributionKey = currentSpec.kind === 'clt_sampling' ? 'base_distribution' : 'distribution'
    const dist = params[distributionKey]
    const select = el('select', {
      class: 'ui-input', onchange: (event) => {
        params[distributionKey] = event.currentTarget.value
        params.distribution_parameters = clone(DEFAULT_PARAMETERS[params[distributionKey]])
        render()
      },
    }, DISTRIBUTIONS.map((item) => el('option', { value: item.id, text: item.label, selected: item.id === dist })))
    return el('div', { class: 'visualization-editor' }, [
      formField({ label: '基础分布', control: select }),
      el('div', { class: 'visualization-fields' }, (DISTRIBUTION_BY_ID[dist]?.parameters || []).map((key) => paramField(key, params.distribution_parameters[key], (value) => { params.distribution_parameters[key] = value; scheduleChart() }))),
      el('div', { class: 'visualization-fields' }, [
        numericField('样本量', params.sample_size, (value) => { params.sample_size = value; scheduleChart() }, { min: 1, max: 100000, step: 1 }),
        numericField('重复次数', params.repetitions, (value) => { params.repetitions = value; scheduleChart() }, { min: 10, max: 100000, step: 1 }),
        numericField('seed', params.seed, (value) => { params.seed = value; scheduleChart() }, { min: 0, max: 2147483647, step: 1 }),
      ]),
    ])
  }

  const savePanel = () => {
    const title = el('input', { class: 'ui-input', type: 'text', value: currentAsset?.title || currentSpec.title, maxlength: '120' })
    const summary = el('textarea', { class: 'ui-input', rows: '2', maxlength: '500', text: currentAsset?.summary || '' })
    const tags = el('input', { class: 'ui-input', type: 'text', value: (currentAsset?.tags || []).join('，'), placeholder: '用逗号分隔' })
    const status = el('div', { class: 'visualization-note', role: 'status' })
    const save = el('button', {
      class: 'button button--primary', type: 'button', text: '另存为我的可视化',
      onclick: async () => {
        save.disabled = true
        try {
          await post('/api/me/visualizations', {
            spec: clone(currentSpec), title: title.value.trim(), summary: summary.value.trim(),
            tags: tags.value.split(/[，,]/).map((item) => item.trim()).filter(Boolean).slice(0, 10),
            source_kind: 'page_saved',
          })
          mount(status, notice({ message: '已保存到“我的可视化”。', tone: 'success' }))
        } catch (error) {
          mount(status, notice({ message: `保存失败：${error.message || '未知错误'}`, tone: 'danger' }))
        } finally { save.disabled = false }
      },
    })
    return el('details', { class: 'visualization-save' }, [
      el('summary', { text: '另存为我的可视化' }),
      formField({ label: '标题', control: title }), formField({ label: '摘要', control: summary }), formField({ label: '标签', control: tags }),
      el('div', { class: 'visualization-toolbar' }, [save]), status,
    ])
  }

  const formulaPanel = () => {
    const formulas = assetFormulaIds(currentAsset, currentSpec).map((id) => currentCatalog?.formulas?.[id]).filter(Boolean)
    if (!formulas.length) return null
    return el('div', { class: 'visualization-formulas' }, formulas.map((formula) => formulaSurface({
      title: formula.name, content: renderMixedMath(`$$${formula.latex}$$`), note: formula.conditions || '',
    })))
  }

  const evidencePanel = () => el('div', { class: 'visualization-evidence', 'data-sidebar-viz-evidence': '' }, [skeleton({ lines: 2 })])

  const syncControlDisclosure = () => {
    const details = qs('[data-viz-controls]', host)
    if (!details) return
    details.open = host.clientWidth >= 600
  }
  let controlsObserver = null
  if (typeof ResizeObserver === 'function') {
    controlsObserver = new ResizeObserver(syncControlDisclosure)
    controlsObserver.observe(host)
  }
  const render = () => {
    if (destroyed) return
    mount(host, el('section', { class: 'visualization-detail visualization-detail--embedded' }, [
      el('div', { class: 'visualization-detail__embedded-head' }, [
        el('div', {}, [el('h2', { text: currentAsset?.title || currentSpec.title }), el('p', { text: currentAsset?.summary || '参数化概率可视化' })]),
      ]),
      el('div', { class: 'visualization-layout visualization-layout--embedded' }, [
        el('div', { class: 'visualization-canvas', 'data-sidebar-viz-slot': '' }),
        el('details', { class: 'visualization-controls', open: true, 'data-viz-controls': '' }, [
          el('summary', { class: 'visualization-controls__summary', text: '调整参数' }),
          el('div', { class: 'visualization-controls__body' }, [editorControls()]),
        ]),
      ]),
      formulaPanel(), card({ title: '教材证据', body: evidencePanel() }), savePanel(),
    ].filter(Boolean)))
    drawChart()
    syncControlDisclosure()
    void loadEvidence()
  }

  async function loadEvidence() {
    if (evidenceStatus !== 'idle' && evidenceStatus !== 'error') return
    evidenceStatus = 'loading'
    try {
      const body = await get(`/api/knowledge/search?${new URLSearchParams({ query: currentAsset?.title || currentSpec.title, limit: '3' }).toString()}`, { silent: true })
      evidenceHits = Array.isArray(body?.hits) ? body.hits.slice(0, 3) : []
      evidenceStatus = body?.status === 'unavailable' ? 'unavailable' : evidenceHits.length ? 'ok' : 'empty'
    } catch {
      evidenceHits = []
      evidenceStatus = 'unavailable'
    }
    const slot = qs('[data-sidebar-viz-evidence]', host)
    if (!slot || destroyed) return
    if (evidenceHits.length) mount(slot, ...evidenceHits.map((hit) => evidenceCard(hit, { compact: true, collapsed: true })))
    else mount(slot, notice({ message: evidenceStatus === 'unavailable' ? '教材证据暂不可用；图表仍可使用。' : '未检索到对应教材证据。', tone: 'warn' }))
  }

  try {
    mount(host, skeleton({ lines: 4 }))
    await loadAsset()
    render()
  } catch (error) {
    mount(host, notice({ message: `可视化加载失败：${error.message || '未知错误'}`, tone: 'danger' }))
  }

  return { destroy() { destroyed = true; clearTimeout(chartTimer); controlsObserver?.disconnect() }, reload: () => createVisualizationRuntime({ host, asset: currentAsset, spec: currentSpec, catalog: currentCatalog, onComplete }) }
}