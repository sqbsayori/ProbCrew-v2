/** 独立案例库：教师案例目录、逐步交互详情与七种组件验收页。 */
import { el, mount, qs } from '../../core/dom.js'
import { del, get, post, put } from '../../core/api.js'
import { navigate, parse, register } from '../../core/router.js'
import {
  emptyState,
  evidenceCard,
  notice,
  renderMixedMath,
  skeleton,
} from '../../components/index.js'

if (!document.querySelector('link[data-cases-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet', href: '/features/cases/styles.css', dataset: { casesStyle: 'true' },
  }))
}

const DIFFICULTY_LABELS = { intro: '基础', intermediate: '进阶', advanced: '挑战' }
const CONCEPT_LABELS = {
  kc_bayes_formula: '贝叶斯公式',
  kc_total_probability: '全概率公式',
  kc_conditional_probability: '条件概率',
}
const state = {
  catalog: null,
  query: '',
  caseDoc: null,
  browseState: null,
  stepIndex: 0,
  predictionChoice: null,
  parameterSnapshot: {},
  correctCheckpoints: new Set(),
  checkFeedback: new Map(),
  evidenceStatus: 'idle',
  evidenceHits: [],
  openFormula: new Set(),
  labMode: false,
  notice: null,
  resetting: false,
  scrollRestoreTarget: null,
}

let interactionTimer = null
let pendingInteractionSave = null
const pendingBrowseWrites = new Set()

function currentMain() { return qs('#app-main') }

function pct(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  return `${(number * 100).toFixed(1)}%`
}

function posterior(prevalence, sensitivity, falsePositiveRate) {
  const truePositive = prevalence * sensitivity
  const falsePositive = (1 - prevalence) * falsePositiveRate
  return truePositive + falsePositive > 0 ? truePositive / (truePositive + falsePositive) : 0
}

function counts(block) {
  const population = Number(block.population)
  const sick = Math.round(population * Number(block.prevalence))
  const healthy = population - sick
  const truePositive = Math.round(sick * Number(block.sensitivity))
  const falseNegative = sick - truePositive
  const falsePositive = Math.round(healthy * Number(block.false_positive_rate))
  const trueNegative = healthy - falsePositive
  return { population, sick, healthy, truePositive, falseNegative, falsePositive, trueNegative, positiveTotal: truePositive + falsePositive }
}

function progressPercent(browseState) {
  const total = state.caseDoc?.steps?.length || 1
  return Math.min(100, Math.round(((browseState?.visited_step_ids?.length || 0) / total) * 100))
}

function conceptTags(item, limit = 2) {
  return el('div', { class: 'case-card__tags' }, [
    ...(item.concept_ids || []).slice(0, limit).map((id) => el('span', { class: 'case-tag', text: CONCEPT_LABELS[id] || id.replace(/^kc_/, '').replaceAll('_', ' ') })),
  ])
}

function progressTrack(browseState) {
  const value = progressPercent(browseState)
  return el('div', { class: 'case-progress', role: 'progressbar', 'aria-label': '案例浏览覆盖', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(value) }, [
    el('span', { class: 'case-progress__fill', style: `width: ${value}%` }),
  ])
}

function caseCard(item) {
  return el('article', { class: 'case-card', dataset: { caseId: item.case_id } }, [
    el('header', { class: 'case-card__head' }, [
      el('h2', { class: 'case-card__title', text: item.display_label }),
      conceptTags(item, 1),
    ]),
    el('p', { class: 'case-card__question', text: item.hook_question }),
    el('p', { class: 'case-card__summary', text: item.summary }),
    el('footer', { class: 'case-card__foot' }, [
      el('div', { class: 'case-card__action' }, [
        el('a', {
          class: 'button button--primary',
          href: `#/cases?case=${encodeURIComponent(item.case_id)}`,
          text: '打开案例',
        }),
      ]),
    ]),
  ])
}

function catalogHeader() {
  const input = el('input', {
    class: 'case-search__input', type: 'search', value: state.query,
    placeholder: '按标题、知识点或情境检索', 'aria-label': '检索案例',
  })
  const form = el('form', { class: 'case-search', role: 'search' }, [
    input,
    el('button', { class: 'button button--primary', type: 'submit', text: '检索' }),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    state.query = input.value.trim()
    const query = new URLSearchParams()
    if (state.query) query.set('q', state.query)
    navigate(`#/cases${query.size ? `?${query.toString()}` : ''}`)
  })
  return el('header', { class: 'cases-head app-sticky-head' }, [
    el('div', { class: 'cases-head__copy' }, [
      el('h1', { text: '案例库' }),
      el('p', { text: '用生活情境和多部分交互理解知识点；随时打开，浏览位置可保留并重置。' }),
    ]),
    form,
  ])
}

function catalogPage() {
  const items = state.catalog?.items || []
  return el('section', { class: 'cases-page', dataset: { block: 'cases' } }, [
    catalogHeader(),
    items.length
      ? el('div', { class: 'cases-grid' }, items.map(caseCard))
      : emptyState({ title: '没有匹配的案例', hint: '换一个知识点或关键词再试。' }),
  ])
}

function caseHead() {
  const knowledge = (state.caseDoc.concept_ids || []).map((id) => CONCEPT_LABELS[id] || id).join(' · ')
  const meta = [
    knowledge,
    ...(state.caseDoc.attributes || []),
    DIFFICULTY_LABELS[state.caseDoc.difficulty] || state.caseDoc.difficulty,
    `预计 ${state.caseDoc.estimated_minutes} 分钟`,
  ].filter(Boolean).join(' · ')
  const canReset = Boolean(state.browseState?.visited_step_ids?.length || state.stepIndex > 0)
  return el('header', { class: 'case-detail-head app-sticky-head' }, [
    el('div', { class: 'case-detail-head__row' }, [
      el('div', { class: 'case-detail-head__copy' }, [
        el('h1', { text: state.caseDoc.display_label }),
        el('p', { text: meta }),
      ]),
      el('div', { class: 'case-detail-head__actions' }, [
        canReset ? el('button', {
          class: 'button', type: 'button', text: '重置浏览',
          onclick: () => { void resetBrowseState() },
        }) : null,
        el('a', { class: 'button', href: '#/cases', text: '返回案例库' }),
      ].filter(Boolean)),
    ]),
  ])
}

function questionHero() {
  return el('section', { class: 'case-question-hero' }, [
    el('h2', { text: state.caseDoc.hook_question }),
    el('p', { text: state.caseDoc.summary }),
    el('div', { class: 'case-question-hero__progress' }, [progressTrack(state.browseState)]),
  ])
}

function stepRail() {
  const visited = new Set(state.browseState?.visited_step_ids || [])
  return el('nav', { class: 'case-steps', 'aria-label': '案例步骤' }, state.caseDoc.steps.map((step, index) => {
    const active = index === state.stepIndex
    const canJump = index === 0 || visited.has(state.caseDoc.steps[index - 1].step_id)
    return el('button', {
      class: `case-step ${active ? 'is-active' : ''} ${visited.has(step.step_id) ? 'is-visited' : ''}`,
      type: 'button', disabled: !canJump, 'aria-current': active ? 'step' : null,
      onclick: () => { if (canJump && !active) void goToStep(index) },
    }, [
      el('span', { class: 'case-step__number', text: String(index + 1) }),
      el('span', { class: 'case-step__label', text: step.title }),
    ])
  }))
}

function narrativeBlock(block) {
  return el('section', { class: `case-copy case-copy--${block.style || 'text'}` }, [renderMixedMath(block.text)])
}

async function choosePrediction(optionId) {
  state.predictionChoice = optionId
  await markCurrentStepVisitedIfReady()
}

function predictionBlock(block) {
  const selected = state.predictionChoice
  const options = block.options.map((option) => el('button', {
    class: `case-option ${selected === option.option_id ? 'is-selected' : ''}`,
    type: 'button', 'aria-pressed': selected === option.option_id,
    onclick: () => choosePrediction(option.option_id),
  }, [el('span', { text: option.label })]))
  const children = [
    el('p', { class: 'case-interaction__eyebrow', text: '先预测，再解释' }),
    el('h3', { text: block.prompt }),
    el('div', { class: 'case-options case-options--grid' }, options),
  ]
  if (selected) children.push(notice({ message: '预测已记录。先保留这个判断，继续观察人数和公式。', tone: 'info' }))
  return el('section', { class: 'case-interaction case-interaction--prediction' }, children)
}

function probabilityTreeBlock(block) {
  const data = counts(block)
  const post = posterior(block.prevalence, block.sensitivity, block.false_positive_rate)
  const branch = (label, value, tone) => el('div', { class: `case-tree__node case-tree__node--${tone}` }, [
    el('span', { text: label }), el('strong', { text: String(value) }),
  ])
  return el('section', { class: 'case-interaction case-interaction--tree' }, [
    el('h3', { text: block.title }),
    el('div', { class: 'case-tree' }, [
      branch(`总人数 ${data.population}`, data.population, 'root'),
      el('div', { class: 'case-tree__branch' }, [
        el('div', { class: 'case-tree__lane' }, [
          branch('患流感', data.sick, 'sick'),
          branch('检测阳性', data.truePositive, 'positive'),
          branch('检测阴性', data.falseNegative, 'negative'),
        ]),
        el('div', { class: 'case-tree__lane' }, [
          branch('未患流感', data.healthy, 'healthy'),
          branch('假阳性', data.falsePositive, 'false-positive'),
          branch('检测阴性', data.trueNegative, 'negative'),
        ]),
      ]),
    ]),
    el('div', { class: 'case-result-card' }, [
      el('span', { text: `阳性者合计 ${data.positiveTotal} 人` }),
      el('strong', { text: `真正患病概率 ${pct(post)}` }),
      el('p', { text: `${data.truePositive} 名真阳性 ÷ ${data.positiveTotal} 名阳性者。` }),
    ]),
  ])
}

function formulaRevealBlock(block) {
  const content = el('div', { class: 'case-formula', hidden: !state.openFormula.has(block.block_id) }, [
    el('strong', { text: block.formula_name || '公式' }),
    renderMixedMath(`$$${block.latex || ''}$$`),
    block.conditions ? el('div', { class: 'case-formula__conditions' }, [renderMixedMath(block.conditions)]) : null,
  ].filter(Boolean))
  const button = el('button', {
    class: 'button', type: 'button', text: state.openFormula.has(block.block_id) ? '收起推导' : '展开推导',
    onclick: () => {
      const open = state.openFormula.has(block.block_id)
      if (open) state.openFormula.delete(block.block_id)
      else state.openFormula.add(block.block_id)
      content.hidden = open
      button.textContent = open ? '展开推导' : '收起推导'
    },
  })
  return el('section', { class: 'case-interaction case-interaction--formula' }, [
    el('div', { class: 'case-interaction__head' }, [
      el('div', {}, [el('p', { class: 'case-interaction__eyebrow', text: '教材公式' }), el('h3', { text: block.title })]),
      button,
    ]),
    el('p', { class: 'case-inline-note', text: block.prompt }),
    content,
  ])
}

function parameterExplorerBlock(block) {
  const values = { ...block.defaults, ...(state.parameterSnapshot || {}) }
  const fields = [
    ['prevalence', '基础患病率', 'prevalence'],
    ['sensitivity', '检测灵敏度', 'sensitivity'],
    ['false_positive_rate', '假阳性率', 'false_positive_rate'],
  ]
  const output = el('div', { class: 'case-explorer__output' })
  const refresh = () => {
    const data = counts({ population: 1000, ...block, ...values })
    const post = posterior(values.prevalence, values.sensitivity, values.false_positive_rate)
    mount(output, el('strong', { text: pct(post) }), el('span', { text: `每 1000 人约有 ${data.positiveTotal} 人检测阳性` }), el('p', { text: `其中真阳性 ${data.truePositive} 人，假阳性 ${data.falsePositive} 人。` }))
  }
  const controls = fields.map(([key, label]) => {
    const range = block.ranges[key]
    const input = el('input', {
      type: 'range', min: range.min, max: range.max, step: range.step,
      value: values[key], 'aria-label': `${label} ${pct(values[key])}`,
    })
    const value = el('output', { text: pct(values[key]) })
    input.addEventListener('input', () => {
      values[key] = Number(input.value)
      value.textContent = pct(values[key])
      input.setAttribute('aria-label', `${label} ${value.textContent}`)
      state.parameterSnapshot = { ...values }
      refresh()
      clearTimeout(interactionTimer)
      interactionTimer = setTimeout(() => { void saveCurrentInteractionState() }, 450)
    })
    return el('label', { class: 'case-range' }, [el('span', { text: label }), value, input])
  })
  refresh()
  return el('section', { class: 'case-interaction case-interaction--explorer' }, [
    el('h3', { text: block.title }),
    el('p', { class: 'case-inline-note', text: '改变任一参数，观察后验概率如何变化。' }),
    el('div', { class: 'case-explorer' }, [el('div', { class: 'case-explorer__controls' }, controls), output]),
  ])
}

function seededRandom(seed) {
  let value = seed >>> 0
  return () => {
    value = (1664525 * value + 1013904223) >>> 0
    return value / 4294967296
  }
}

function distributionDemoBlock(block) {
  const random = seededRandom(block.seed)
  const estimates = []
  for (let round = 0; round < block.repetitions; round += 1) {
    let truePositive = 0
    let positiveTotal = 0
    for (let index = 0; index < block.population; index += 1) {
      const sick = random() < block.prevalence
      const positive = random() < (sick ? block.sensitivity : block.false_positive_rate)
      truePositive += sick && positive ? 1 : 0
      positiveTotal += positive ? 1 : 0
    }
    estimates.push(positiveTotal ? truePositive / positiveTotal : 0)
  }
  const average = estimates.reduce((sum, value) => sum + value, 0) / estimates.length
  const minimum = Math.min(...estimates)
  const maximum = Math.max(...estimates)
  return el('section', { class: 'case-interaction case-interaction--sampling' }, [
    el('h3', { text: block.title }),
    el('p', { class: 'case-inline-note', text: '每一根短线表示一次 1000 人抽样得到的阳性者患病比例。' }),
    el('div', { class: 'case-sample-bars', 'aria-label': '重复抽样估计分布' }, estimates.map((value, index) => el('span', {
      class: 'case-sample-bars__bar', style: `height:${Math.max(8, Math.round(value * 100))}%`,
      title: `第 ${index + 1} 次：${pct(value)}`,
    }))),
    el('div', { class: 'case-result-card' }, [
      el('strong', { text: `平均 ${pct(average)}` }),
      el('span', { text: `抽样范围 ${pct(minimum)}–${pct(maximum)}` }),
    ]),
  ])
}

function localLabResult(block, answerId) {
  const correct = answerId === block.correct_option_id
  return {
    correct,
    feedback: correct ? block.feedback_correct : block.feedback_incorrect,
    explanation: block.explanation,
  }
}

function checkpointBlock(block) {
  const feedback = state.checkFeedback.get(block.checkpoint_id)
  const slot = el('div', { class: 'case-check__feedback', 'aria-live': 'polite' })
  const renderFeedback = (result) => {
    mount(slot, el('div', { class: `case-check-result ${result.correct ? 'is-correct' : 'is-incorrect'}` }, [
      el('strong', { text: result.feedback }),
      renderMixedMath(result.explanation),
    ]))
  }
  if (feedback) renderFeedback(feedback)
  const options = el('div', { class: 'case-options' }, block.options.map((option) => el('button', {
    class: `case-option ${feedback?.answer_id === option.option_id ? (feedback.correct ? 'is-correct' : 'is-incorrect') : ''}`,
    type: 'button', onclick: async (event) => {
      const selectedButton = event.currentTarget
      const buttons = Array.from(options.querySelectorAll('button'))
      buttons.forEach((button) => { button.disabled = true })
      try {
        const result = state.labMode
          ? localLabResult(block, option.option_id)
          : await post(`/api/me/cases/${encodeURIComponent(state.caseDoc.case_id)}/checkpoints/${encodeURIComponent(block.checkpoint_id)}/attempts`, { answer_id: option.option_id, hint_used: false })
        result.answer_id = option.option_id
        state.checkFeedback.set(block.checkpoint_id, result)
        if (result.correct) state.correctCheckpoints.add(block.checkpoint_id)
        renderFeedback(result)
        selectedButton.classList.add(result.correct ? 'is-correct' : 'is-incorrect')
        if (state.labMode || !result.correct) buttons.forEach((button) => { button.disabled = false })
        if (!state.labMode && result.correct) await markCurrentStepVisitedIfReady()
      } catch (error) {
        renderFeedback({ correct: false, feedback: error.message || '提交失败，请稍后重试。', explanation: '' })
        buttons.forEach((button) => { button.disabled = false })
      }
    },
  }, [el('span', { text: option.label })])))
  return el('section', { class: `case-interaction case-interaction--check ${block.type === 'misconception_feedback' ? 'case-interaction--misconception' : ''}` }, [
    el('p', { class: 'case-interaction__eyebrow', text: block.type === 'misconception_feedback' ? '辨认常见误区' : '理解检查' }),
    el('h3', { text: block.prompt }),
    options,
    slot,
  ])
}

function renderBlock(block) {
  if (block.type === 'narrative') return narrativeBlock(block)
  if (block.type === 'prediction_choice') return predictionBlock(block)
  if (block.type === 'probability_tree') return probabilityTreeBlock(block)
  if (block.type === 'formula_reveal') return formulaRevealBlock(block)
  if (block.type === 'parameter_explorer') return parameterExplorerBlock(block)
  if (block.type === 'distribution_demo') return distributionDemoBlock(block)
  if (block.type === 'step_check' || block.type === 'misconception_feedback') return checkpointBlock(block)
  return notice({ message: `未知案例块：${String(block.type || '')}`, tone: 'warn' })
}

function currentStep() { return state.caseDoc?.steps?.[state.stepIndex] || null }

function stepSatisfied(step) {
  if (!step) return false
  if ((state.browseState?.visited_step_ids || []).includes(step.step_id)) return true
  return step.blocks.every((block) => {
    if (block.type === 'prediction_choice') return Boolean(state.predictionChoice)
    if (block.type === 'step_check' || block.type === 'misconception_feedback') return state.correctCheckpoints.has(block.checkpoint_id)
    return true
  })
}

function stepUnlocked(index) {
  if (index <= 0) return true
  return (state.browseState?.visited_step_ids || []).includes(state.caseDoc.steps[index - 1].step_id)
}

function updateSectionUrl(stepId) {
  if (!state.caseDoc || state.labMode) return
  const query = new URLSearchParams({ case: state.caseDoc.case_id, section: stepId })
  window.history.replaceState(null, '', `#/cases?${query.toString()}`)
}

async function persistBrowseState(payload = {}) {
  if (state.resetting) return state.browseState
  const body = {
    current_step_id: currentStep()?.step_id || state.caseDoc.steps[0].step_id,
    visited_step_ids: state.browseState?.visited_step_ids || [],
    prediction_choice: state.predictionChoice,
    parameter_snapshot: state.parameterSnapshot,
    hint_count: state.browseState?.hint_count || 0,
    ...payload,
  }
  const request = put(`/api/me/cases/${encodeURIComponent(state.caseDoc.case_id)}/browse-state`, body)
  pendingBrowseWrites.add(request)
  try {
    const next = await request
    if (state.resetting) return state.browseState
    state.browseState = next
    return next
  } finally {
    pendingBrowseWrites.delete(request)
  }
}

async function saveCurrentInteractionState() {
  if (state.labMode || !state.caseDoc) return
  const task = (async () => {
    try {
      await persistBrowseState()
      state.notice = null
    } catch (error) {
      state.notice = { message: `当前位置暂未保存：${error.message || '未知错误'}`, tone: 'warn' }
    }
  })()
  pendingInteractionSave = task
  await task
  if (pendingInteractionSave === task) pendingInteractionSave = null
}

async function markCurrentStepVisitedIfReady({ redraw = true } = {}) {
  if (state.labMode || !state.caseDoc) return false
  const step = currentStep()
  const visited = state.browseState?.visited_step_ids || []
  if (!step || visited.includes(step.step_id) || !stepSatisfied(step)) return false
  try {
    const nextVisited = [...visited, step.step_id]
    state.browseState = await persistBrowseState({ visited_step_ids: nextVisited })
    state.notice = null
    if (redraw) drawDetail()
    return true
  } catch (error) {
    state.notice = { message: `浏览状态保存失败：${error.message || '未知错误'}`, tone: 'warn' }
    if (redraw) drawDetail()
    return false
  }
}

async function resetBrowseState() {
  if (state.labMode || !state.caseDoc) return
  if (!window.confirm('重置本案例的浏览位置、选项、反馈和步骤完成状态？该案例的测验记录也会被删除。')) return
  state.resetting = true
  try {
    clearTimeout(interactionTimer)
    interactionTimer = null
    if (pendingInteractionSave) await pendingInteractionSave
    if (pendingBrowseWrites.size) await Promise.allSettled(Array.from(pendingBrowseWrites))
    await del(`/api/me/cases/${encodeURIComponent(state.caseDoc.case_id)}/browse-state`)
    state.browseState = {
      case_id: state.caseDoc.case_id,
      case_version: state.caseDoc.version,
      current_step_id: state.caseDoc.steps[0].step_id,
      visited_step_ids: [],
      prediction_choice: null,
      parameter_snapshot: {},
      hint_count: 0,
      started_at: null,
      updated_at: null,
    }
    state.stepIndex = 0
    state.predictionChoice = null
    state.parameterSnapshot = {}
    state.correctCheckpoints = new Set()
    state.checkFeedback = new Map()
    state.evidenceStatus = 'idle'
    state.evidenceHits = []
    state.openFormula = new Set()
    state.notice = null
    updateSectionUrl(state.caseDoc.steps[0].step_id)
    drawDetail({ preserveScroll: false })
    currentMain()?.scrollTo({ top: 0, behavior: 'auto' })
  } catch (error) {
    state.notice = { message: `重置失败：${error.message || '未知错误'}`, tone: 'danger' }
    drawDetail()
  } finally {
    state.resetting = false
  }
}

async function goToStep(index, { completeCurrent = false } = {}) {
  if (!state.caseDoc || index < 0 || index >= state.caseDoc.steps.length) return
  if (!stepUnlocked(index)) return
  const visited = new Set(state.browseState?.visited_step_ids || [])
  if (completeCurrent && stepSatisfied(currentStep())) visited.add(currentStep().step_id)
  state.stepIndex = index
  openStepFormulas()
  const next = state.caseDoc.steps[index]
  try {
    state.browseState = await persistBrowseState({
      current_step_id: next.step_id,
      visited_step_ids: Array.from(visited),
    })
    state.notice = null
  } catch (error) {
    state.notice = { message: `浏览状态保存失败：${error.message || '未知错误'}`, tone: 'warn' }
  }
  updateSectionUrl(next.step_id)
  drawDetail()
  if (currentStep()?.step_id === 'knowledge') await loadEvidence()
  if (stepSatisfied(currentStep())) void markCurrentStepVisitedIfReady()
}

function stepActions() {
  const step = currentStep()
  const atEnd = state.stepIndex === state.caseDoc.steps.length - 1
  const ready = stepSatisfied(step)
  return el('footer', { class: 'case-actions' }, [
    el('button', {
      class: 'button', type: 'button', text: '上一步', disabled: state.stepIndex === 0,
      onclick: () => { void goToStep(state.stepIndex - 1) },
    }),
    !ready ? el('span', { class: 'case-actions__hint', text: '完成本步交互后继续' }) : null,
    el('button', {
      class: 'button button--primary',
      type: 'button', disabled: !ready,
      text: atEnd ? '返回案例库' : '下一步',
      onclick: async () => {
        if (atEnd) {
          await markCurrentStepVisitedIfReady({ redraw: false })
          navigate('#/cases')
        } else {
          void goToStep(state.stepIndex + 1, { completeCurrent: true })
        }
      },
    }),
  ].filter(Boolean))
}

function evidenceSection() {
  const slot = el('div', { class: 'case-evidence__slot', 'data-case-evidence': '' })
  if (state.evidenceStatus === 'loading' || state.evidenceStatus === 'idle') {
    slot.append(skeleton({ lines: 3 }))
  } else if (state.evidenceHits.length) {
    slot.append(...state.evidenceHits.map((hit) => evidenceCard(hit, { compact: true, collapsed: true })))
  } else {
    slot.append(notice({
      message: state.evidenceStatus === 'unavailable' ? '教材证据暂不可用；案例交互和本地计算仍可使用。' : '未检索到本案例对应的教材证据。',
      tone: 'warn',
    }))
  }
  return el('section', { class: 'case-evidence' }, [
    el('div', { class: 'case-evidence__head' }, [
      el('div', {}, [el('p', { class: 'case-kicker', text: '课程证据' }), el('h3', { text: '公式来自哪里' })]),
      el('span', { text: '与本轮案例查询相关' }),
    ]),
    slot,
  ])
}

function isKnowledgeStep() { return currentStep()?.step_id === 'knowledge' }

function openStepFormulas() {
  if (!isKnowledgeStep()) return
  for (const block of currentStep().blocks) {
    if (block.type === 'formula_reveal') state.openFormula.add(block.block_id)
  }
}

function detailPage() {
  const step = currentStep()
  return el('section', { class: 'case-detail', dataset: { block: 'case-detail', caseId: state.caseDoc.case_id } }, [
    caseHead(),
    questionHero(),
    state.notice ? notice(state.notice) : null,
    stepRail(),
    el('article', { class: 'case-step-panel' }, [
      el('header', { class: 'case-step-panel__head' }, [
        el('span', { class: 'case-step-panel__index', text: `步骤 ${state.stepIndex + 1} / ${state.caseDoc.steps.length}` }),
        el('h2', { text: step.title }),
      ]),
      ...step.blocks.map(renderBlock),
      isKnowledgeStep() ? evidenceSection() : null,
      stepActions(),
    ].filter(Boolean)),
  ].filter(Boolean))
}

function drawDetail({ preserveScroll = true } = {}) {
  if (state.labMode || !state.caseDoc) return
  const main = currentMain()
  state.scrollRestoreTarget = preserveScroll ? main.scrollTop : 0
  mount(main, detailPage())
  restoreDetailScroll()
}

function restoreDetailScroll() {
  const main = currentMain()
  if (!main || state.scrollRestoreTarget === null) return
  const target = state.scrollRestoreTarget
  window.requestAnimationFrame(() => {
    main.scrollTop = Math.min(target, Math.max(0, main.scrollHeight - main.clientHeight))
  })
}

async function loadEvidence() {
  if (!state.caseDoc || state.evidenceStatus !== 'idle') return
  state.evidenceStatus = 'loading'
  const params = new URLSearchParams({ query: state.caseDoc.evidence_query, limit: '3' })
  try {
    const body = await get(`/api/knowledge/search?${params.toString()}`, { silent: true })
    state.evidenceHits = Array.isArray(body?.hits) ? body.hits.slice(0, 3) : []
    state.evidenceStatus = body?.status === 'unavailable' ? 'unavailable' : state.evidenceHits.length ? 'ok' : 'empty'
  } catch {
    state.evidenceHits = []
    state.evidenceStatus = 'unavailable'
  }
  const slot = qs('[data-case-evidence]', currentMain())
  if (!slot) return
  if (state.evidenceStatus === 'ok') mount(slot, ...state.evidenceHits.map((hit) => evidenceCard(hit, { compact: true, collapsed: true })))
  else mount(slot, notice({
    message: state.evidenceStatus === 'unavailable' ? '教材证据暂不可用；案例交互和本地计算仍可使用。' : '未检索到本案例对应的教材证据。',
    tone: 'warn',
  }))
  restoreDetailScroll()
}

const LAB_BLOCKS = [
  { type: 'prediction_choice', block_id: 'lab_prediction', prompt: '你认为检测阳性后真正患病的可能性有多大？', options: [{ option_id: 'low', label: '低于 50%' }, { option_id: 'high', label: '高于 50%' }] },
  { type: 'probability_tree', block_id: 'lab_tree', title: '1000 人概率树', population: 1000, prevalence: 0.1, sensitivity: 0.9, false_positive_rate: 0.05 },
  { type: 'parameter_explorer', block_id: 'lab_explorer', title: '参数探索', defaults: { prevalence: 0.1, sensitivity: 0.9, false_positive_rate: 0.05 }, ranges: { prevalence: { min: 0.01, max: 0.3, step: 0.01 }, sensitivity: { min: 0.7, max: 0.99, step: 0.01 }, false_positive_rate: { min: 0.01, max: 0.2, step: 0.01 } } },
  { type: 'distribution_demo', block_id: 'lab_sampling', title: '重复抽样', population: 1000, repetitions: 24, seed: 20261206, prevalence: 0.1, sensitivity: 0.9, false_positive_rate: 0.05 },
  { type: 'step_check', block_id: 'lab_check', checkpoint_id: 'lab_check', prompt: '90% 表示哪一个条件概率？', options: [{ option_id: 'positive_given_flu', label: 'P(阳性|流感)' }, { option_id: 'flu_given_positive', label: 'P(流感|阳性)' }], correct_option_id: 'positive_given_flu', feedback_correct: '方向正确。', feedback_incorrect: '再看一次条件的方向。', explanation: '检测灵敏度描述患病人群被检出的概率。' },
  { type: 'misconception_feedback', block_id: 'lab_misconception', checkpoint_id: 'lab_misconception', prompt: '哪种说法更准确？', options: [{ option_id: 'sensitivity', label: '灵敏度就是后验概率' }, { option_id: 'combined', label: '后验同时取决于先验和检测参数' }], correct_option_id: 'combined', feedback_correct: '正确。', feedback_incorrect: '先验信息仍然重要。', explanation: '同一个阳性结果在不同基础患病率下含义不同。' },
  { type: 'formula_reveal', block_id: 'lab_formula', title: '贝叶斯公式', formula_id: 'fm_bayes', formula_name: '贝叶斯公式', latex: 'P(A_i\\mid B)=\\frac{P(A_i)P(B\\mid A_i)}{\\sum_j P(A_j)P(B\\mid A_j)}', conditions: '分母大于 0，事件组构成划分。', prompt: '展开查看公式与适用条件。' },
]

function renderLab() {
  state.labMode = true
  state.predictionChoice = null
  state.correctCheckpoints = new Set()
  state.checkFeedback = new Map()
  const page = el('section', { class: 'cases-page case-lab', dataset: { block: 'case-lab' } }, [
    el('header', { class: 'cases-head app-sticky-head' }, [
      el('div', { class: 'cases-head__copy' }, [
        el('h1', { text: '案例交互形态验收' }),
        el('p', { text: '七种交互仅用于组件评审，不进入正式导航。' }),
      ]),
      el('a', { class: 'button', href: '#/cases', text: '返回案例库' }),
    ]),
    el('div', { class: 'case-lab__grid' }, LAB_BLOCKS.map((block, index) => el('section', { class: 'case-lab__item' }, [
      el('span', { class: 'case-lab__number', text: String(index + 1).padStart(2, '0') }),
      renderBlock(block),
    ]))),
  ])
  mount(currentMain(), page)
}

async function loadCase(caseId, requestedSection = '') {
  const body = await get(`/api/cases/${encodeURIComponent(caseId)}`)
  state.caseDoc = body.case
  state.browseState = body.browse_state
  const visited = new Set(state.browseState.visited_step_ids || [])
  const maxUnlocked = Math.min(visited.size, state.caseDoc.steps.length - 1)
  const requestedIndex = state.caseDoc.steps.findIndex((step) => step.step_id === requestedSection)
  const storedIndex = state.caseDoc.steps.findIndex((step) => step.step_id === state.browseState.current_step_id)
  state.stepIndex = requestedIndex >= 0 && requestedIndex <= maxUnlocked
    ? requestedIndex
    : storedIndex >= 0 && storedIndex <= maxUnlocked ? storedIndex : 0
  state.predictionChoice = state.browseState.prediction_choice || null
  state.parameterSnapshot = state.browseState.parameter_snapshot || {}
  const checkpointResults = Array.isArray(body.checkpoint_results) ? body.checkpoint_results : []
  state.correctCheckpoints = new Set(checkpointResults.filter((item) => item.correct).map((item) => item.checkpoint_id))
  state.checkFeedback = new Map(checkpointResults.map((item) => [item.checkpoint_id, item]))
  state.evidenceStatus = 'idle'
  state.evidenceHits = []
  state.openFormula = new Set()
  openStepFormulas()
  updateSectionUrl(currentStep().step_id)
  drawDetail({ preserveScroll: false })
  currentMain()?.scrollTo({ top: 0, behavior: 'auto' })
  if (isKnowledgeStep()) await loadEvidence()
  if (stepSatisfied(currentStep())) void markCurrentStepVisitedIfReady()
}

async function loadCatalog(route) {
  state.labMode = false
  state.query = String(route.query?.q || '')
  const params = new URLSearchParams()
  if (state.query) params.set('q', state.query)
  state.catalog = await get(`/api/cases/catalog${params.size ? `?${params.toString()}` : ''}`)
  mount(currentMain(), catalogPage())
}

export async function renderCases(route = parse()) {
  const main = currentMain()
  if (!main) return
  if (route.query?.lab === '1') {
    renderLab()
    return
  }
  state.labMode = false
  mount(main, skeleton({ lines: 5 }))
  try {
    if (route.query?.case) await loadCase(String(route.query.case), String(route.query.section || ''))
    else await loadCatalog(route)
  } catch (error) {
    state.labMode = false
    mount(main, el('section', { class: 'cases-page' }, [
      el('header', { class: 'cases-head' }, [el('h1', { text: '案例库' }), el('p', { text: '独立案例与逐步学习记录。' })]),
      notice({ message: `案例加载失败：${error.message || '未知错误'}`, tone: 'danger' }),
      el('a', { class: 'button', href: '#/cases', text: '返回案例库' }),
    ]))
  }
}

register('#/cases', renderCases)
