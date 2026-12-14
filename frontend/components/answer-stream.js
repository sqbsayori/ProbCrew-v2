/** 通用 SSE 回答事件渲染；只负责 DOM 与状态，不发起请求。 */
import { el } from '../core/dom.js'
import { renderMixedMath } from './evidence.js'

function compact(values) {
  return values.filter(Boolean)
}
export function renderAnswerFrame(frame, options = {}) {
  const prefix = typeof options.prefix === 'string' ? options.prefix : 'answer-stream'
  const payload = frame?.payload || {}
  const type = frame?.type || 'unknown'
  const body = []
  if (type === 'run.start') {
    body.push(el('span', { text: `讲解已开始（run_id：${payload.run_id || '—'}）` }))
  } else if (type === 'context.resolved') {
    body.push(el('span', { text: payload.context ? '已带入选中的课程证据。' : `未带入证据${payload.reason ? `：${payload.reason}` : ''}。` }))
  } else if (type === 'plan') {
    body.push(el('span', { text: `计划：${payload.intent || '—'}` }))
  } else if (type === 'node.start') {
    body.push(el('span', { text: `开始处理：${payload.label || payload.node || '—'}` }))
  } else if (type === 'node.delta') {
    body.push(el('p', { class: `${prefix}__delta`, text: payload.text || '' }))
  } else if (type === 'tool.call') {
    body.push(el('span', { text: `调用工具：${payload.tool || '—'}` }))
  } else if (type === 'tool.result') {
    body.push(el('span', { text: `工具 ${payload.tool || '—'}：${payload.ok ? '成功' : `失败${payload.reason ? `（${payload.reason}）` : ''}`}` }))
    if (payload.tool === 'retrieval' && Array.isArray(payload.data?.hits)) {
      body.push(el('span', { text: `命中课程证据 ${payload.data.hits.length} 条` }))
    }
  } else if (type === 'artifact') {
    const artifact = payload.payload || {}
    body.push(el('span', { text: `产物：${payload.kind || 'artifact'}${artifact.title ? ` · ${artifact.title}` : ''}` }))
    if (Array.isArray(artifact.steps)) {
      body.push(el('ol', { class: `${prefix}__steps` }, artifact.steps.map((step) => el('li', {}, compact([
        step.explanation ? el('span', { text: step.explanation }) : null,
        step.formula ? el('span', { class: `${prefix}__formula`, text: step.formula }) : null,
      ])))))
    }
    if (payload.kind === 'cite' && Array.isArray(artifact.items)) {
      body.push(el('ul', { class: `${prefix}__steps` }, artifact.items.map((item) => el('li', {}, compact([
        el('strong', { text: `课程来源 ${item.cite_id || '—'}` }),
        item.quote ? el('p', { class: `${prefix}__delta`, text: item.quote }) : null,
      ])))))
    }
  } else if (type === 'verification.report') {
    const report = payload.report || {}
    body.push(el('span', { text: `验证：${report.levelLabel || report.level || '未报告'}${payload.ok ? ' · 通过' : ' · 未通过'}` }))
  } else if (type === 'hitl.request') {
    body.push(el('span', { text: '本次讲解需要人工确认；请到练习页的答疑面板处理。' }))
  } else if (type === 'hitl.resolved') {
    body.push(el('span', { text: `人工确认：${payload.action || '已处理'}` }))
  } else if (type === 'done') {
    body.push(el('strong', { text: '讲解完成。' }))
    if (payload.final_answer) body.push(el('p', { class: `${prefix}__delta`, text: `最终回答：${payload.final_answer}` }))
  } else if (type === 'error') {
    body.push(el('strong', { text: `错误：${payload.code || 'error'}${payload.message ? ` · ${payload.message}` : ''}` }))
  } else {
    return null
  }
  return el('li', { class: `${prefix}__event`, dataset: { chatType: type } }, [
    el('span', { class: `${prefix}__type`, text: `#${frame?.seq ?? '—'} ${type}` }),
    ...body,
  ])
}

export function createAnswerState() {
  return {
    frames: [],
    status: 'idle',
    error: '',
    runId: '',
    body: '',
    steps: [],
    finalAnswer: '',
    citations: [],
    verification: null,
  }
}

export function recordAnswerFrame(answer, frame) {
  if (!answer || !frame) return answer
  answer.frames.push(frame)
  return absorbAnswerFrame(answer, frame)
}

/** 把事件写入回答状态；`recordAnswerFrame` 与自带事件收集的页面共用。 */
export function absorbAnswerFrame(answer, frame) {
  if (!answer || !frame) return answer
  const payload = frame.payload || {}
  if (frame.type === 'artifact') {
    const artifact = payload.payload || {}
    if (payload.kind === 'explanation') {
      const raw = String(artifact.body || '')
      try {
        const parsed = JSON.parse(raw)
        answer.body = String(parsed.answer || '')
        answer.steps = Array.isArray(parsed.steps) ? parsed.steps : []
      } catch {
        answer.body = raw
      }
    } else if (payload.kind === 'solution') {
      answer.body = String(artifact.title || '')
      answer.steps = Array.isArray(artifact.steps) ? artifact.steps : []
    } else if (payload.kind === 'cite') {
      answer.citations = Array.isArray(artifact.items) ? artifact.items : []
    }
  } else if (frame.type === 'verification.report') {
    answer.verification = payload.report || null
  }
  if (frame.type === 'run.start') answer.runId = String(frame.payload?.run_id || '')
  if (frame.type === 'done') {
    answer.status = 'done'
    answer.finalAnswer = String(frame.payload?.final_answer || '')
  } else if (frame.type === 'error') {
    answer.status = 'error'
    answer.error = String(frame.payload?.message || '讲解失败')
  }
  return answer
}

/** 最终回答优先；完整工作流收进默认折叠的“回答过程”。 */
export function renderAnswerResult(answer, options = {}) {
  const frames = Array.isArray(answer?.frames) ? answer.frames : []
  const status = String(answer?.status || 'idle')
  const finalText = String(answer?.finalAnswer || answer?.body || '').trim()
  const steps = Array.isArray(answer?.steps) ? answer.steps : []
  const citations = Array.isArray(answer?.citations) ? answer.citations : []
  const running = status === 'running'
  const frameRenderer = typeof options.renderFrame === 'function' ? options.renderFrame : renderAnswerFrame
  const processTitle = typeof options.processTitle === 'string' ? options.processTitle : '回答过程'
  const showError = options.showError !== false
  const nodes = []

  if (running && !finalText) {
    nodes.push(el('p', { class: 'answer-result__status', text: `正在生成模型回答…（已接收 ${frames.length} 个过程事件）` }))
  }
  if (showError && answer?.error) nodes.push(el('p', { class: 'answer-result__error', role: 'alert', text: answer.error }))
  if (finalText) nodes.push(el('div', { class: 'answer-result__body' }, [renderMixedMath(finalText)]))
  if (steps.length) {
    nodes.push(el('ol', { class: 'answer-result__steps' }, steps.map((step) => el('li', {}, compact([
      step.explanation ? el('span', { text: step.explanation }) : null,
      step.formula ? el('div', { class: 'answer-result__formula' }, [renderMixedMath(step.formula)]) : null,
    ])))))
  }
  if (citations.length) {
    nodes.push(el('section', { class: 'answer-result__citations' }, [
      el('h3', { text: '课程引用' }),
      el('ul', {}, citations.map((item) => el('li', {}, compact([
        el('strong', { text: item.cite_id || '—' }),
        item.quote ? el('blockquote', { text: item.quote }) : null,
      ])))),
    ]))
  }
  if (frames.length) {
    const events = frames.map((frame) => frameRenderer(frame)).filter(Boolean)
    nodes.push(el('details', { class: 'answer-result__process' }, [
      el('summary', {}, [
        el('strong', { text: processTitle }),
        el('span', { text: `${frames.length} 个事件` }),
      ]),
      el('ol', { class: 'answer-stream__events' }, events),
    ]))
  }
  return el('article', {
    class: 'answer-result',
    dataset: { answerStatus: status },
    'aria-live': 'polite',
  }, nodes)
}
