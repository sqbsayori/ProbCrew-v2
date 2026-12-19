/** 学习助手消息、回答和历史记录渲染。 */
import { el } from '../../core/dom.js'
import { modelWarningMessage } from './model-status.js'
import { agentMessage, agentToolTrace } from '../../components/agent-chat.js'
import {
  assistantArtifactList,
  emptyState,
  notice,
  renderMixedMath,
  skeleton,
} from '../../components/index.js'

export const CITATION_REJECTED = '回答未通过课程引用校验，不能作为有依据的课程回答展示。'

function modelWarning(state) {
  const message = modelWarningMessage(state.modelStatus, state.modelError)
  if (!message) return null
  const box = notice({ message, tone: 'warn' })
  box.append(el('a', { class: 'assistant-model-warning__link', href: '#/settings?tab=model', text: '前往模型设置' }))
  return box
}

function answerBody(state) {
  const body = state.answer.body || state.answer.finalAnswer
  if (!body) return null
  return el('div', { class: 'assistant__answer-body' }, [renderMixedMath(body)])
}

function streamingBody(state) {
  return el('div', { class: 'assistant__answer-body assistant__answer-body--streaming' }, [
    el('span', {
      class: 'assistant__streaming-text',
      dataset: { streamingText: '' },
      text: state.answer.body || '',
    }),
  ])
}

function answerSteps(state) {
  if (!state.answer.steps.length) return null
  return el('ol', { class: 'assistant__steps' }, state.answer.steps.map((step, index) => el('li', {}, [
    el('strong', { text: `步骤 ${index + 1}` }),
    step.explanation ? el('p', { text: step.explanation }) : null,
    step.formula ? el('div', { class: 'assistant__formula' }, [renderMixedMath(step.formula)]) : null,
  ].filter(Boolean))))
}

export function renderAnswer(state) {
  if (state.phase === 'searching') return skeleton({ lines: 3 })
  if (state.phase === 'empty') {
    return el('div', { class: 'assistant__answer' }, [
      modelWarning(state),
      emptyState({
        title: '没有找到可核对的课程结果',
        hint: '本轮不生成课程事实；可以换一个更具体的定义、公式、定理或章节问题。',
      }),
    ].filter(Boolean))
  }
  if (state.phase === 'unavailable') {
    return el('div', { class: 'assistant__answer' }, [
      modelWarning(state),
      notice({ message: '课程语料暂不可用，暂时无法检索证据或生成课程回答。', tone: 'warn' }),
    ].filter(Boolean))
  }
  if (state.phase === 'evidence_only' || state.phase === 'partial') {
    return el('div', { class: 'assistant__answer' }, [
      modelWarning(state),
      notice({
        message: state.phase === 'evidence_only'
          ? '当前只展示可核对的工具结果。'
          : '本轮只完成了部分能力，请结合工具结果继续追问。',
        tone: 'info',
      }),
      answerBody(state),
    ].filter(Boolean))
  }
  if (state.phase === 'citation_rejected') {
    const detail = state.verification?.checks?.find((check) => check && check.passed === false)?.detail
    return notice({ message: detail || CITATION_REJECTED, tone: 'danger' })
  }
  if (state.phase === 'error') {
    return el('div', { class: 'assistant__answer' }, [
      modelWarning(state),
      notice({ message: state.answer.error || '学习助手回答失败，请稍后重试。', tone: 'danger' }),
    ].filter(Boolean))
  }
  if (state.phase === 'generating' && !state.answer.body && !state.answer.finalAnswer) {
    const waiting = state.reasoning?.status === 'thinking' ? '' : '正在使用工具结果生成回答…'
    return el('div', {}, [
      waiting ? el('p', { class: 'assistant__note', text: waiting }) : null,
      skeleton({ lines: 3 }),
    ].filter(Boolean))
  }
  if (state.phase === 'generating' && state.answer.streaming) {
    return el('div', { class: 'assistant__answer' }, [modelWarning(state), streamingBody(state)].filter(Boolean))
  }
  if (!['ok', 'generating'].includes(state.phase)) return null
  return el('div', { class: 'assistant__answer' }, [
    modelWarning(state),
    answerBody(state),
    answerSteps(state),
  ].filter(Boolean))
}

function visibleArtifacts(artifacts) {
  return (Array.isArray(artifacts) ? artifacts : []).filter((artifact) => artifact?.artifact_kind !== 'evidence')
}

function evidenceLink(artifacts, onOpenEvidence) {
  const evidence = (Array.isArray(artifacts) ? artifacts : []).filter((artifact) => artifact?.artifact_kind === 'evidence')
  if (!evidence.length) return null
  const count = evidence.reduce((total, artifact) => total + (Array.isArray(artifact?.payload?.items) ? artifact.payload.items.length : 0), 0)
  return el('button', {
    class: 'assistant__evidence-link',
    type: 'button',
    text: `查看引用证据（${count} 条）`,
    onclick: () => onOpenEvidence?.(evidence[0], evidence),
  })
}

export function renderAssistantTurn(state, {
  onOpenEvidence,
  onOpenArtifact,
  onProcessToggle,
  onReasoningToggle,
  showReasoning = true,
} = {}) {
  if (state.phase === 'idle') return null
  return agentMessage({
    role: 'assistant',
    meta: '学习助手 · 工具证据优先',
    streaming: state.answer.streaming,
    children: [
      agentToolTrace({
        trace: state.trace,
        plan: state.plan,
        plans: state.plans,
        running: state.phase === 'searching' || state.phase === 'generating',
        streaming: Boolean(state.answer.streaming),
        failed: ['error', 'citation_rejected', 'unavailable', 'empty'].includes(state.phase),
        reasoning: state.reasoning,
        open: state.processOpen,
        reasoningOpen: Boolean(state.reasoning?.open),
        showReasoning,
        onToggle: onProcessToggle,
        onReasoningToggle,
        renderReasoning: renderMixedMath,
      }),
      renderAnswer(state),
      assistantArtifactList(visibleArtifacts(state.artifacts), {
        onOpenEvidence: (artifact) => onOpenEvidence?.(artifact, state.artifacts),
        onOpenArtifact: (artifact, resource) => onOpenArtifact?.(artifact, state.artifacts, resource),
      }),
      evidenceLink(state.artifacts, onOpenEvidence),
    ],
  })
}

export function historyView(history, { onOpenEvidence, onOpenArtifact, showReasoning = true } = {}) {
  if (!history.length) return null
  return el('div', { class: 'assistant-thread__history' }, history.flatMap((turn) => [
    agentMessage({ role: 'user', children: [el('p', { text: turn.query })] }),
    agentMessage({
      role: 'assistant',
      meta: '学习助手',
      children: [
        modelWarning({ modelStatus: turn.modelStatus, modelError: turn.modelError }),
        agentToolTrace({
          trace: turn.trace,
          plan: turn.plan,
          plans: turn.plans,
          running: false,
          streaming: false,
          failed: ['error', 'citation_rejected', 'unavailable', 'empty'].includes(turn.status),
          reasoning: turn.reasoning,
          open: false,
          reasoningOpen: false,
          showReasoning,
          renderReasoning: renderMixedMath,
        }),
        turn.answer ? el('div', { class: 'assistant__answer-body' }, [renderMixedMath(turn.answer)]) : el('p', { text: historyFallback(turn.status) }),
        assistantArtifactList(visibleArtifacts(turn.artifacts), {
          onOpenEvidence: (artifact) => onOpenEvidence?.(artifact, turn.artifacts),
          onOpenArtifact: (artifact, resource) => onOpenArtifact?.(artifact, turn.artifacts, resource),
        }),
        evidenceLink(turn.artifacts, onOpenEvidence),
        el('p', { class: 'assistant__note', text: historyStatus(turn) }),
      ].filter(Boolean),
    }),
  ]))
}

function historyFallback(status) {
  if (status === 'evidence_only') return '本轮仅保留了课程证据。'
  if (status === 'empty') return '本轮没有找到可核对的课程结果。'
  if (status === 'unavailable') return '本轮课程语料暂不可用。'
  if (status === 'error') return '本轮请求失败，问题已保留。'
  if (status === 'citation_rejected') return '本轮回答未通过课程边界校验。'
  return '本轮课程问答记录。'
}

function historyStatus(turn) {
  if (turn.status === 'ok') return '回答完成'
  if (turn.status === 'partial') return '本轮部分完成'
  if (turn.status === 'evidence_only') return '仅保留工具结果'
  if (turn.status === 'empty') return '本轮未找到可核对结果'
  if (turn.status === 'unavailable') return '本轮课程语料暂不可用'
  if (turn.status === 'citation_rejected') return '本轮未通过课程边界校验'
  if (turn.status === 'error') return '本轮请求失败'
  return '本轮记录已保存'
}