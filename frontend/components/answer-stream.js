/** 通用 SSE 回答事件渲染；只负责 DOM 与状态，不发起请求。 */
import { el } from '../core/dom.js'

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
  return { frames: [], status: 'idle', error: '', runId: '', finalAnswer: '', citations: [] }
}

export function recordAnswerFrame(answer, frame) {
  if (!answer || !frame) return answer
  answer.frames.push(frame)
  if (frame.type === 'run.start') answer.runId = String(frame.payload?.run_id || '')
  if (frame.type === 'artifact' && frame.payload?.kind === 'cite') {
    answer.citations = Array.isArray(frame.payload?.payload?.items) ? frame.payload.payload.items : []
  }
  if (frame.type === 'done') {
    answer.status = 'done'
    answer.finalAnswer = String(frame.payload?.final_answer || '')
  } else if (frame.type === 'error') {
    answer.status = 'error'
    answer.error = String(frame.payload?.message || '讲解失败')
  }
  return answer
}
