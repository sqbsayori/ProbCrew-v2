/** 可嵌入学习助手右栏的完整案例运行时；交互状态与独立案例页共用服务端接口。 */
import { el, mount, qs } from '../core/dom.js'
import { del, get, post, put } from '../core/api.js'
import {
  choiceGroup,
  evidenceCard,
  feedbackPanel,
  formulaSurface,
  miniBarChart,
  notice,
  parameterControl,
  probabilityTree,
  renderMixedMath,
  skeleton,
  stepProgress,
} from './index.js'

if (!document.querySelector('link[data-cases-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet', href: '/features/cases/styles.css', dataset: { casesStyle: 'true' },
  }))
}

const CONCEPT_LABELS = {
  kc_bayes_formula: '贝叶斯公式',
  kc_total_probability: '全概率公式',
  kc_conditional_probability: '条件概率',
}

function pct(value) {
  const number = Number(value)
  return Number.isFinite(number) ? `${(number * 100).toFixed(1)}%` : '—'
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

function progressPercent(caseDoc, browseState) {
  const total = caseDoc?.steps?.length || 1
  return Math.min(100, Math.round(((browseState?.visited_step_ids?.length || 0) / total) * 100))
}

function conceptLabels(item, limit = 3) {
  return (item.concept_ids || []).slice(0, limit).map((id) => CONCEPT_LABELS[id] || id.replace(/^kc_/, '').replaceAll('_', ' '))
}

function clone(value) { return JSON.parse(JSON.stringify(value)) }

function seededRandom(seed) {
  let value = seed >>> 0
  return () => {
    value = (1664525 * value + 1013904223) >>> 0
    return value / 4294967296
  }
}

export async function createCaseRuntime({ host, caseId, onComplete = () => {} }) {
  const state = {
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
    notice: null,
    resetting: false,
    scrollRestoreTarget: 0,
  }
  let interactionTimer = null
  let pendingInteractionSave = null
  const pendingBrowseWrites = new Set()
  let destroyed = false

  const currentStep = () => state.caseDoc?.steps?.[state.stepIndex] || null
  const isKnowledgeStep = () => currentStep()?.step_id === 'knowledge'

  function progressTrack() {
    const value = progressPercent(state.caseDoc, state.browseState)
    return el('div', { class: 'case-progress', role: 'progressbar', 'aria-label': '案例浏览覆盖', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(value) }, [
      el('span', { class: 'case-progress__fill', style: `width: ${value}%` }),
    ])
  }

  function caseHead() {
    return el('header', { class: 'case-detail-head case-detail-head--embedded' }, [
      el('div', {}, [
        el('p', { class: 'case-kicker', text: '教师案例' }),
        el('h2', { text: state.caseDoc.title }),
        el('p', { class: 'case-detail-head__meta', text: `${state.caseDoc.display_label || ''} · ${CONCEPT_LABELS[state.caseDoc.concept_ids?.[0]] || '概率论'}` }),
      ]),
      el('div', { class: 'case-detail-head__actions' }, [
        el('button', { class: 'button', type: 'button', text: '重置浏览', onclick: () => { void resetBrowseState() } }),
      ]),
    ])
  }

  function questionHero() {
    return el('section', { class: 'case-question-hero' }, [
      el('h2', { text: state.caseDoc.hook_question }),
      el('p', { text: state.caseDoc.summary }),
      el('div', { class: 'case-question-hero__progress' }, [progressTrack()]),
    ])
  }

  function stepRail() {
    const visited = new Set(state.browseState?.visited_step_ids || [])
    return stepProgress({
      label: '案例步骤', steps: state.caseDoc.steps, currentIndex: state.stepIndex,
      visitedIds: [...visited], canJump: (index) => index === 0 || visited.has(state.caseDoc.steps[index - 1].step_id),
      onSelect: (index) => { if (index !== state.stepIndex) void goToStep(index) },
    })
  }

  function narrativeBlock(block) {
    return el('section', { class: `case-copy case-copy--${block.style || 'text'}` }, [renderMixedMath(block.text)])
  }

  function predictionBlock(block) {
    return el('section', { class: 'case-interaction case-interaction--prediction' }, [
      el('p', { class: 'case-interaction__eyebrow', text: '先预测，再解释' }),
      el('h3', { text: block.prompt }),
      choiceGroup({
        label: block.prompt,
        options: block.options.map((option) => ({ id: option.option_id, label: option.label })),
        value: state.predictionChoice,
        onChange: (optionId) => {
          state.predictionChoice = optionId
          void markCurrentStepVisitedIfReady({ redraw: false })
          draw()
        },
      }),
      state.predictionChoice ? feedbackPanel({ title: '预测已记录', message: '先保留这个判断，继续观察人数和公式。', tone: 'info' }) : null,
    ].filter(Boolean))
  }

  function probabilityTreeBlock(block) {
    const data = counts(block)
    return el('section', { class: 'case-interaction case-interaction--tree' }, [
      el('h3', { text: block.title }),
      probabilityTree({
        ariaLabel: `${data.population} 人检测模型`,
        root: { label: '总人数', value: data.population },
        branches: [
          { tone: 'danger', nodes: [{ label: '患流感', value: data.sick }, { label: '检测阳性', value: data.truePositive }, { label: '检测阴性', value: data.falseNegative }] },
          { tone: 'success', nodes: [{ label: '未患流感', value: data.healthy }, { label: '假阳性', value: data.falsePositive }, { label: '检测阴性', value: data.trueNegative }] },
        ],
      }),
      feedbackPanel({
        title: `真正患病概率 ${pct(posterior(block.prevalence, block.sensitivity, block.false_positive_rate))}`,
        message: `阳性者合计 ${data.positiveTotal} 人；${data.truePositive} 名真阳性 ÷ ${data.positiveTotal} 名阳性者。`,
        tone: 'info',
      }),
    ])
  }

  function formulaRevealBlock(block) {
    let surface
    const button = el('button', {
      class: 'button', type: 'button', text: state.openFormula.has(block.block_id) ? '收起推导' : '展开推导',
      onclick: () => {
        const open = state.openFormula.has(block.block_id)
        if (open) state.openFormula.delete(block.block_id)
        else state.openFormula.add(block.block_id)
        surface.hidden = open
        button.textContent = open ? '展开推导' : '收起推导'
      },
    })
    surface = formulaSurface({
      title: block.formula_name || '公式',
      content: renderMixedMath(`$$${block.latex || ''}$$`),
      note: block.conditions || '', actions: [button], hidden: !state.openFormula.has(block.block_id),
    })
    return el('section', { class: 'case-interaction case-interaction--formula' }, [
      el('div', { class: 'case-interaction__head' }, [el('div', {}, [el('p', { class: 'case-interaction__eyebrow', text: '教材公式' }), el('h3', { text: block.title })]), button]),
      el('p', { class: 'case-inline-note', text: block.prompt }), surface,
    ])
  }

  function parameterExplorerBlock(block) {
    const values = { ...block.defaults, ...(state.parameterSnapshot || {}) }
    const output = el('div', { class: 'case-explorer__output' })
    const refresh = () => {
      const data = counts({ population: 1000, ...block, ...values })
      mount(output, el('strong', { text: pct(posterior(values.prevalence, values.sensitivity, values.false_positive_rate)) }), el('span', { text: `每 1000 人约有 ${data.positiveTotal} 人检测阳性` }), el('p', { text: `其中真阳性 ${data.truePositive} 人，假阳性 ${data.falsePositive} 人。` }))
    }
    const controls = [
      ['prevalence', '基础患病率'], ['sensitivity', '检测灵敏度'], ['false_positive_rate', '假阳性率'],
    ].map(([key, label]) => {
      const range = block.ranges[key]
      return parameterControl({
        label, min: range.min, max: range.max, step: range.step, value: values[key], format: pct,
        onInput: (next) => {
          values[key] = next
          state.parameterSnapshot = { ...values }
          refresh()
          clearTimeout(interactionTimer)
          interactionTimer = setTimeout(() => { void saveCurrentInteractionState() }, 450)
        },
      })
    })
    refresh()
    return el('section', { class: 'case-interaction case-interaction--explorer' }, [
      el('h3', { text: block.title }), el('p', { class: 'case-inline-note', text: '改变任一参数，观察后验概率如何变化。' }),
      el('div', { class: 'case-explorer' }, [el('div', { class: 'case-explorer__controls' }, controls), output]),
    ])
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
    return el('section', { class: 'case-interaction case-interaction--sampling' }, [
      el('h3', { text: block.title }), el('p', { class: 'case-inline-note', text: '每一根短线表示一次抽样得到的阳性者患病比例。' }),
      miniBarChart({ title: '重复抽样估计分布', meta: `${estimates.length} 次抽样 · 每次 ${block.population} 人`, values: estimates, mean: average, meanLabel: `均值 ${pct(average)}`, ariaLabel: '重复抽样得到的阳性者患病比例分布', format: pct }),
    ])
  }

  function checkpointBlock(block) {
    const feedback = state.checkFeedback.get(block.checkpoint_id)
    const states = feedback?.answer_id ? { [feedback.answer_id]: feedback.correct ? 'correct' : 'incorrect' } : {}
    async function submit(optionId) {
      try {
        const result = await post(`/api/me/cases/${encodeURIComponent(state.caseDoc.case_id)}/checkpoints/${encodeURIComponent(block.checkpoint_id)}/attempts`, { answer_id: optionId, hint_used: false })
        result.answer_id = optionId
        state.checkFeedback.set(block.checkpoint_id, result)
        if (result.correct) state.correctCheckpoints.add(block.checkpoint_id)
        if (result.correct) await markCurrentStepVisitedIfReady({ redraw: false })
        draw()
      } catch (error) {
        state.notice = { message: error.message || '提交失败，请稍后重试。', tone: 'danger' }
        draw()
      }
    }
    return el('section', { class: 'case-interaction case-interaction--check' }, [
      el('p', { class: 'case-interaction__eyebrow', text: block.type === 'misconception_feedback' ? '辨认常见误区' : '理解检查' }),
      el('h3', { text: block.prompt }),
      choiceGroup({
        label: block.prompt, options: block.options.map((option) => ({ id: option.option_id, label: option.label })),
        value: feedback?.answer_id || null, states, disabled: Boolean(feedback?.correct),
        onChange: (optionId) => { void submit(optionId) },
      }),
      feedback ? feedbackPanel({ title: feedback.feedback, message: renderMixedMath(feedback.explanation), tone: feedback.correct ? 'success' : 'danger' }) : null,
    ].filter(Boolean))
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

  function stepSatisfied(step) {
    if (!step) return false
    if ((state.browseState?.visited_step_ids || []).includes(step.step_id)) return true
    return step.blocks.every((block) => {
      if (block.type === 'prediction_choice') return Boolean(state.predictionChoice)
      if (block.type === 'step_check' || block.type === 'misconception_feedback') return state.correctCheckpoints.has(block.checkpoint_id)
      return true
    })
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
      if (!state.resetting) state.browseState = next
      return next
    } finally {
      pendingBrowseWrites.delete(request)
    }
  }

  async function saveCurrentInteractionState() {
    if (!state.caseDoc) return
    const task = (async () => {
      try { await persistBrowseState(); state.notice = null }
      catch (error) { state.notice = { message: `当前位置暂未保存：${error.message || '未知错误'}`, tone: 'warn' } }
    })()
    pendingInteractionSave = task
    await task
    if (pendingInteractionSave === task) pendingInteractionSave = null
  }

  async function markCurrentStepVisitedIfReady({ redraw = true } = {}) {
    const step = currentStep()
    const visited = state.browseState?.visited_step_ids || []
    if (!step || visited.includes(step.step_id) || !stepSatisfied(step)) return false
    try {
      state.browseState = await persistBrowseState({ visited_step_ids: [...visited, step.step_id] })
      state.notice = null
      if (redraw) draw()
      return true
    } catch (error) {
      state.notice = { message: `浏览状态保存失败：${error.message || '未知错误'}`, tone: 'warn' }
      if (redraw) draw()
      return false
    }
  }

  async function goToStep(index, { completeCurrent = false } = {}) {
    if (!state.caseDoc || index < 0 || index >= state.caseDoc.steps.length) return
    if (completeCurrent) await markCurrentStepVisitedIfReady({ redraw: false })
    const visited = new Set(state.browseState?.visited_step_ids || [])
    if (index > 0 && !visited.has(state.caseDoc.steps[index - 1].step_id)) return
    state.stepIndex = index
    await persistBrowseState({ current_step_id: state.caseDoc.steps[index].step_id })
    draw()
    if (currentStep()?.step_id === 'knowledge') await loadEvidence()
  }

  async function resetBrowseState() {
    if (!state.caseDoc || !window.confirm('重置本案例的浏览位置、选项、反馈和步骤完成状态？该案例的测验记录也会被删除。')) return
    state.resetting = true
    try {
      clearTimeout(interactionTimer)
      if (pendingInteractionSave) await pendingInteractionSave
      if (pendingBrowseWrites.size) await Promise.allSettled(Array.from(pendingBrowseWrites))
      await del(`/api/me/cases/${encodeURIComponent(state.caseDoc.case_id)}/browse-state`)
      state.browseState = { case_id: state.caseDoc.case_id, case_version: state.caseDoc.version, current_step_id: state.caseDoc.steps[0].step_id, visited_step_ids: [], prediction_choice: null, parameter_snapshot: {}, hint_count: 0, started_at: null, updated_at: null }
      state.stepIndex = 0
      state.predictionChoice = null
      state.parameterSnapshot = {}
      state.correctCheckpoints = new Set()
      state.checkFeedback = new Map()
      state.evidenceStatus = 'idle'
      state.evidenceHits = []
      state.openFormula = new Set()
      state.notice = null
      draw({ preserveScroll: false })
      host.scrollTo({ top: 0, behavior: 'auto' })
    } catch (error) {
      state.notice = { message: `重置失败：${error.message || '未知错误'}`, tone: 'danger' }
      draw()
    } finally {
      state.resetting = false
    }
  }

  function stepActions() {
    const step = currentStep()
    const atEnd = state.stepIndex === state.caseDoc.steps.length - 1
    const ready = stepSatisfied(step)
    return el('footer', { class: 'case-actions' }, [
      el('button', { class: 'button', type: 'button', text: '上一步', disabled: state.stepIndex === 0, onclick: () => { void goToStep(state.stepIndex - 1) } }),
      !ready ? el('span', { class: 'case-actions__hint', text: '完成本步交互后继续' }) : null,
      el('button', { class: 'button button--primary', type: 'button', disabled: !ready, text: atEnd ? '完成本例' : '下一步', onclick: () => {
        if (atEnd) { void markCurrentStepVisitedIfReady({ redraw: false }).then(() => onComplete()) }
        else void goToStep(state.stepIndex + 1, { completeCurrent: true })
      } }),
    ].filter(Boolean))
  }

  function evidenceSection() {
    const slot = el('div', { class: 'case-evidence__slot', 'data-case-evidence': '' })
    if (state.evidenceStatus === 'loading' || state.evidenceStatus === 'idle') slot.append(skeleton({ lines: 3 }))
    else if (state.evidenceHits.length) slot.append(...state.evidenceHits.map((hit) => evidenceCard(hit, { compact: true, collapsed: true })))
    else slot.append(notice({ message: state.evidenceStatus === 'unavailable' ? '教材证据暂不可用；案例交互和本地计算仍可使用。' : '未检索到本案例对应的教材证据。', tone: 'warn' }))
    return el('section', { class: 'case-evidence' }, [
      el('div', { class: 'case-evidence__head' }, [el('div', {}, [el('p', { class: 'case-kicker', text: '课程证据' }), el('h3', { text: '公式来自哪里' })]), el('span', { text: '与本轮案例查询相关' })]), slot,
    ])
  }

  function openStepFormulas() {
    if (!isKnowledgeStep()) return
    for (const block of currentStep().blocks) if (block.type === 'formula_reveal') state.openFormula.add(block.block_id)
  }

  function detailPage() {
    const step = currentStep()
    return el('section', { class: 'case-detail case-detail--embedded', dataset: { block: 'case-detail', caseId: state.caseDoc.case_id } }, [
      caseHead(), questionHero(), state.notice ? notice(state.notice) : null, stepRail(),
      el('article', { class: 'case-step-panel' }, [
        el('header', { class: 'case-step-panel__head' }, [el('span', { class: 'case-step-panel__index', text: `步骤 ${state.stepIndex + 1} / ${state.caseDoc.steps.length}` }), el('h2', { text: step.title })]),
        ...step.blocks.map(renderBlock), isKnowledgeStep() ? evidenceSection() : null, stepActions(),
      ].filter(Boolean)),
    ].filter(Boolean))
  }

  function draw({ preserveScroll = true } = {}) {
    if (destroyed || !state.caseDoc) return
    const main = host
    state.scrollRestoreTarget = preserveScroll ? main.scrollTop : 0
    mount(main, detailPage())
    window.requestAnimationFrame(() => {
      main.scrollTop = Math.min(state.scrollRestoreTarget, Math.max(0, main.scrollHeight - main.clientHeight))
      const rail = qs('.ui-step-progress', host)
      const active = qs('.ui-step.is-active', host)
      if (rail && active) {
        const target = active.offsetLeft - (rail.clientWidth - active.clientWidth) / 2
        rail.scrollTo({ left: Math.max(0, target), behavior: 'smooth' })
      }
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
    const slot = qs('[data-case-evidence]', host)
    if (!slot) return
    if (state.evidenceStatus === 'ok') mount(slot, ...state.evidenceHits.map((hit) => evidenceCard(hit, { compact: true, collapsed: true })))
    else mount(slot, notice({ message: state.evidenceStatus === 'unavailable' ? '教材证据暂不可用；案例交互和本地计算仍可使用。' : '未检索到本案例对应的教材证据。', tone: 'warn' }))
  }

  try {
    mount(host, skeleton({ lines: 4 }))
    const body = await get(`/api/cases/${encodeURIComponent(caseId)}`)
    state.caseDoc = body.case
    state.browseState = body.browse_state
    const visited = new Set(state.browseState?.visited_step_ids || [])
    const maxUnlocked = Math.min(visited.size, state.caseDoc.steps.length - 1)
    const storedIndex = state.caseDoc.steps.findIndex((step) => step.step_id === state.browseState?.current_step_id)
    state.stepIndex = storedIndex >= 0 && storedIndex <= maxUnlocked ? storedIndex : 0
    state.predictionChoice = state.browseState.prediction_choice || null
    state.parameterSnapshot = state.browseState.parameter_snapshot || {}
    const checkpointResults = Array.isArray(body.checkpoint_results) ? body.checkpoint_results : []
    state.correctCheckpoints = new Set(checkpointResults.filter((item) => item.correct).map((item) => item.checkpoint_id))
    state.checkFeedback = new Map(checkpointResults.map((item) => [item.checkpoint_id, item]))
    openStepFormulas()
    draw({ preserveScroll: false })
    if (isKnowledgeStep()) await loadEvidence()
    if (stepSatisfied(currentStep())) void markCurrentStepVisitedIfReady()
  } catch (error) {
    mount(host, el('div', { class: 'assistant-workspace__error' }, [
      notice({ message: `案例加载失败：${error.message || '未知错误'}`, tone: 'danger' }),
    ]))
  }

  return { destroy() { destroyed = true; clearTimeout(interactionTimer) }, reload: () => createCaseRuntime({ host, caseId, onComplete }) }
}