/** 共享概率可视化渲染器：独立页面与学习助手使用同一实现。 */
import { el, mount, setText } from '../core/dom.js'
import {
  DISTRIBUTION_BY_ID,
  bayesPosterior,
  axisTicks,
  cdf,
  computeClt,
  computeDistributionSeries,
  computeDistributionExperiment,
  createRng,
  histogram,
  pdf,
  valueAt,
  validateSpec,
} from '../core/visualization.js'

const SVG_NS = ['http:', '', 'www.w3.org', '2000', 'svg'].join('/')
const WIDTH = 760
const HEIGHT = 360
const PAD = { left: 72, right: 24, top: 34, bottom: 58 }

function svg(tag, attrs = {}, children = []) {
  const node = document.createElementNS(SVG_NS, tag)
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue
    node.setAttribute(key, String(value))
  }
  for (const child of children) node.append(child)
  return node
}

function nice(value) {
  if (!Number.isFinite(value)) return '—'
  const abs = Math.abs(value)
  if (abs !== 0 && (abs < 0.001 || abs >= 10000)) return value.toExponential(3)
  return Number(value.toFixed(5)).toString()
}

function axes({ xDomain, yMax, xTicks, xLabel = 'x', yLabel = '概率' }) {
  const plotWidth = WIDTH - PAD.left - PAD.right
  const plotHeight = HEIGHT - PAD.top - PAD.bottom
  const nodes = []
  const horizontalTicks = xTicks ?? axisTicks(xDomain[0], xDomain[1], { maxTicks: 7 })
  for (const value of horizontalTicks) {
    const x = PAD.left + (value - xDomain[0]) / (xDomain[1] - xDomain[0]) * plotWidth
    nodes.push(svg('line', { x1: x, y1: PAD.top, x2: x, y2: PAD.top + plotHeight, class: 'viz-axis__grid' }))
    nodes.push(svg('text', { x, y: HEIGHT - 28, class: 'viz-axis__label', 'text-anchor': 'middle' }, [document.createTextNode(nice(value))]))
  }
  const safeMax = yMax > 0 ? yMax : 1
  for (const value of axisTicks(0, safeMax, { maxTicks: 6 })) {
    const y = PAD.top + plotHeight - value / safeMax * plotHeight
    nodes.push(svg('line', { x1: PAD.left, y1: y, x2: PAD.left + plotWidth, y2: y, class: 'viz-axis__grid' }))
    nodes.push(svg('text', { x: PAD.left - 10, y: y + 4, class: 'viz-axis__label', 'text-anchor': 'end' }, [document.createTextNode(nice(value))]))
  }
  nodes.push(svg('line', { x1: PAD.left, y1: PAD.top + plotHeight, x2: PAD.left + plotWidth, y2: PAD.top + plotHeight, class: 'viz-axis__line' }))
  nodes.push(svg('line', { x1: PAD.left, y1: PAD.top, x2: PAD.left, y2: PAD.top + plotHeight, class: 'viz-axis__line' }))
  nodes.push(svg('text', { x: PAD.left + plotWidth / 2, y: HEIGHT - 5, class: 'viz-axis__title', 'text-anchor': 'middle' }, [document.createTextNode(xLabel)]))
  nodes.push(svg('text', { x: 12, y: 18, class: 'viz-axis__title' }, [document.createTextNode(yLabel)]))
  return nodes
}

function stateReadout(initial) {
  const node = el('div', { class: 'viz-readout', role: 'status', 'aria-live': 'polite' })
  const update = (input) => {
    const rows = Array.isArray(input) ? input : (input ? [input] : [])
    const parts = rows.length ? rows.flatMap((row) => [
      `${row.label ? `${row.label} · ` : ''}x = ${nice(row.x)}`,
      row.mode === 'discrete' ? `P(X=x) = ${nice(row.y)}` : `f(x) = ${nice(row.y)}`,
      `F(x) = ${nice(row.cdf)}`,
    ]) : ['点击图形或使用左右方向键选择取值。']
    mount(node, ...parts.map((text) => el('span', { text })))
  }
  update(initial)
  return { node, update }
}

function drawPmf(spec, selectedView, onSelect) {
  const computed = spec.series.map((series) => ({
    series,
    data: computeDistributionSeries(series),
  }))
  const xDomain = [Math.min(...computed.map((item) => item.data.domain[0])), Math.max(...computed.map((item) => item.data.domain[1]))]
  const cdfMode = selectedView === 'cdf'
  const yMax = Math.max(...computed.flatMap((item) => item.data.points.map((point) => cdfMode ? point.cumulative : point.y)), 1e-9)
  const plotWidth = WIDTH - PAD.left - PAD.right
  const plotHeight = HEIGHT - PAD.top - PAD.bottom
  const toX = (value) => PAD.left + (value - xDomain[0]) / (xDomain[1] - xDomain[0]) * plotWidth
  const toY = (value) => PAD.top + plotHeight - value / yMax * plotHeight
  const node = svg('svg', {
    class: 'viz-svg', viewBox: `0 0 ${WIDTH} ${HEIGHT}`, role: 'img',
    'aria-label': `${spec.title}概率图，可按左右方向键选择取值`,
  })
  const discreteValues = computed[0].data.category === 'discrete'
    ? computed.flatMap((item) => item.data.points.map((point) => point.x))
    : []
  node.append(...axes({
    xDomain,
    yMax,
    xTicks: axisTicks(xDomain[0], xDomain[1], { discreteValues, maxTicks: 7 }),
    xLabel: 'x',
    yLabel: cdfMode ? 'F(x)' : (computed[0].data.category === 'discrete' ? 'P(X=x)' : 'f(x)'),
  }))
  const readout = stateReadout()
  const selection = svg('line', { x1: PAD.left, y1: PAD.top, x2: PAD.left, y2: PAD.top + plotHeight, class: 'viz-selection' })
  node.append(selection)
  const colors = ['viz-series--1', 'viz-series--2', 'viz-series--3', 'viz-series--4']
  computed.forEach((item, index) => {
    const color = colors[index]
    if (!cdfMode && item.data.category === 'discrete') {
      const barWidth = Math.max(1, Math.min(22, plotWidth / Math.max(1, item.data.points.length) * 0.72))
      item.data.points.forEach((point) => {
        if (point.y <= 0) return
        node.append(svg('rect', { x: toX(point.x) - barWidth / 2, y: toY(point.y), width: barWidth, height: toY(0) - toY(point.y), class: `viz-bar ${color}` }))
      })
    } else {
      let path = ''
      item.data.points.forEach((point, pointIndex) => {
        const value = cdfMode ? point.cumulative : point.y
        if (item.data.category === 'discrete') {
          if (pointIndex === 0) path += `M ${toX(point.x)} ${toY(value)}`
          else path += ` H ${toX(point.x)} V ${toY(value)}`
        } else path += `${pointIndex ? ' L' : 'M'} ${toX(point.x)} ${toY(value)}`
      })
      node.append(svg('path', { d: path, class: `viz-line ${color}` }))
    }
  })

  let selectedX = Number(spec.display?.selected_x ?? (xDomain[0] + xDomain[1]) / 2)
  const updateSelection = (rawX, emit = true) => {
    selectedX = Math.max(xDomain[0], Math.min(xDomain[1], Number(rawX)))
    selection.setAttribute('x1', toX(selectedX)); selection.setAttribute('x2', toX(selectedX))
    const rows = computed.map((item) => {
      const row = item.data.category === 'discrete'
        ? valueAt(item.data, selectedX)
        : {
          x: selectedX,
          y: selectedView === 'cdf' ? cdf(itemDistribution(item.series), selectedX, item.series.parameters) : pdf(itemDistribution(item.series), selectedX, item.series.parameters),
          cdf: cdf(itemDistribution(item.series), selectedX, item.series.parameters),
        }
      return { ...row, label: item.series.label, mode: item.data.category }
    })
    readout.update(rows)
    if (emit && typeof onSelect === 'function') onSelect(selectedX)
  }
  node.setAttribute('tabindex', '0')
  node.addEventListener('click', (event) => {
    const rect = node.getBoundingClientRect()
    const px = (event.clientX - rect.left) / rect.width * WIDTH
    const x = xDomain[0] + (px - PAD.left) / plotWidth * (xDomain[1] - xDomain[0])
    updateSelection(x)
  })
  node.addEventListener('keydown', (event) => {
    if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return
    event.preventDefault()
    const step = computed[0].data.category === 'discrete' ? 1 : (xDomain[1] - xDomain[0]) / 100
    updateSelection(selectedX + (event.key === 'ArrowLeft' ? -step : step))
  })
  updateSelection(selectedX, false)
  return el('div', { class: 'viz-stage' }, [
    el('div', { class: 'viz-legend' }, spec.series.map((series, index) => el('span', { class: 'viz-legend__item' }, [
      el('span', { class: `viz-legend__swatch ${colors[index]}` }), el('span', { text: series.label }),
    ]))),
    node,
    readout.node,
  ])
}

function itemDistribution(item) {
  return item.series.distribution
}

function drawBayes(spec, onSelect) {
  const { rows, evidence } = bayesPosterior(spec.parameters)
  const width = WIDTH - PAD.left - PAD.right
  const bar = width / Math.max(1, rows.length)
  const node = svg('svg', { class: 'viz-svg', viewBox: `0 0 ${WIDTH} ${HEIGHT}`, role: 'img', 'aria-label': `${spec.title}贝叶斯更新柱状图` })
  node.append(...axes({ xDomain: [0, rows.length], yMax: 1, xTicks: [], xLabel: '假设', yLabel: '概率' }))
  rows.forEach((row, index) => {
    const x = PAD.left + index * bar + bar * 0.18
    const h = `${Math.min(1, row.posterior)}` * (HEIGHT - PAD.top - PAD.bottom)
    node.append(svg('rect', { x, y: HEIGHT - PAD.bottom - h, width: bar * 0.64, height: h, class: `viz-bar viz-series--${(index % 4) + 1}` }))
    node.append(svg('text', { x: x + bar * 0.32, y: HEIGHT - 28, class: 'viz-axis__label', 'text-anchor': 'middle' }, [document.createTextNode(row.label)]))
  })
  const readout = stateReadout()
  readout.update({ label: rows[0].label, x: rows[0].posterior, y: rows[0].posterior, cdf: evidence, mode: 'continuous' })
  node.setAttribute('tabindex', '0')
  node.addEventListener('click', (event) => {
    const rect = node.getBoundingClientRect(); const px = (event.clientX - rect.left) / rect.width * WIDTH
    const index = Math.max(0, Math.min(rows.length - 1, Math.floor((px - PAD.left) / bar)))
    const row = rows[index]
    readout.update({ label: row.label, x: row.posterior, y: row.posterior, cdf: evidence, mode: 'continuous' })
    if (typeof onSelect === 'function') onSelect(index)
  })
  return el('div', { class: 'viz-stage' }, [node, readout.node, el('p', { class: 'viz-note', text: `P(证据) = ${nice(evidence)}` })])
}

function drawSampling(spec) {
  const params = spec.parameters
  const distribution = spec.kind === 'clt_sampling' ? params.base_distribution : params.distribution
  const distParams = params.distribution_parameters
  const computed = spec.kind === 'clt_sampling'
    ? computeClt(distribution, distParams, params.sample_size, params.repetitions, params.seed)
    : computeDistributionExperiment(distribution, distParams, params.sample_size, params.repetitions, params.seed)
  const values = spec.kind === 'clt_sampling' ? computed.means : computed.values
  const bins = histogram(values, Math.min(60, Math.max(20, Math.ceil(Math.sqrt(values.length)))))
  const xDomain = [Math.min(...bins.map((item) => item.x)), Math.max(...bins.map((item) => item.x))]
  const yMax = Math.max(...bins.map((item) => item.count), 1)
  const plotWidth = WIDTH - PAD.left - PAD.right
  const plotHeight = HEIGHT - PAD.top - PAD.bottom
  const barWidth = plotWidth / Math.max(1, bins.length)
  const node = svg('svg', { class: 'viz-svg', viewBox: `0 0 ${WIDTH} ${HEIGHT}`, role: 'img', 'aria-label': `${spec.title}抽样直方图` })
  node.append(...axes({ xDomain, yMax, xLabel: spec.kind === 'clt_sampling' ? '样本均值' : 'x', yLabel: '频数' }))
  bins.forEach((item, index) => {
    const h = item.count / yMax * plotHeight
    node.append(svg('rect', { x: PAD.left + index * barWidth, y: PAD.top + plotHeight - h, width: Math.max(1, barWidth - 1), height: h, class: 'viz-bar viz-series--1' }))
  })
  return el('div', { class: 'viz-stage' }, [node, el('div', { class: 'viz-metrics' }, [
    el('span', { text: `样本量 ${params.sample_size}` }), el('span', { text: `重复 ${params.repetitions}` }),
    el('span', { text: `均值 ${nice(computed.mean)}` }), el('span', { text: `方差 ${nice(computed.variance)}` }),
  ])])
}

export function visualizationChart(spec, { selectedView = '', onSelect } = {}) {
  const errors = validateSpec(spec)
  if (errors.length) return el('div', { class: 'viz-invalid', role: 'alert', text: `可视化参数无效：${errors.join('；')}` })
  if (spec.kind === 'pmf_pdf_cdf') {
    const view = selectedView || spec.display.views[0] || (DISTRIBUTION_BY_ID[spec.series[0].distribution].category === 'discrete' ? 'pmf' : 'pdf')
    return drawPmf(spec, view, onSelect)
  }
  if (spec.kind === 'bayes_update') return drawBayes(spec, onSelect)
  return drawSampling(spec)
}

export function visualizationReadoutSummary(spec) {
  if (spec.kind === 'pmf_pdf_cdf') return spec.series.map((series) => `${series.label}：${DISTRIBUTION_BY_ID[series.distribution]?.label || series.distribution}`).join('；')
  if (spec.kind === 'bayes_update') return `证据概率 ${nice(bayesPosterior(spec.parameters).evidence)}`
  return `样本 ${spec.parameters.sample_size} × ${spec.parameters.repetitions}`
}
