import { el, mount, qs, qsa } from '../core/dom.js'
import {
  agentMessage,
  assistantArtifactCard,
  assistantArtifactList,
  choiceGroup,
  emptyState,
  feedbackPanel,
  formulaSurface,
  miniBarChart,
  parameterControl,
  renderMixedMath,
  resourceCard,
  statusBadge,
} from '../components/index.js'

const STAGES = [
  {
    id: 'overview', label: '总览', kind: 'overview', title: '课程总览与目标路径',
    objective: '确认目标知识点、推荐前置关系，以及下一步从哪里开始。', actionLabel: '确认路径，开始导学',
    facts: [['目标知识点', '条件概率 · 全概率公式 · 贝叶斯公式'], ['学习路径', '7 个步骤，建议按前置顺序推进']],
  },
  {
    id: 'guide', label: '章节导学', kind: 'guide', title: '第一章 概率论的基本概念',
    objective: '先建立事件、条件概率和全概率公式之间的位置关系。', actionLabel: '完成导学，进入条件概率',
    facts: [['当前章节', '第一章 概率论的基本概念'], ['完成后', '条件概率']],
  },
  {
    id: 'conditional', label: '条件概率', kind: 'concept', title: '条件概率',
    objective: '理解在已知事件发生的条件下，样本空间如何缩小。', actionLabel: '我理解了，继续全概率公式',
    facts: [['前置知识', '事件运算、古典概型'], ['完成后', '全概率公式']],
  },
  {
    id: 'total', label: '全概率公式', kind: 'concept', title: '全概率公式',
    objective: '掌握通过互斥完备事件组拆分复杂事件的方法。', actionLabel: '我理解了，进入贝叶斯公式',
    facts: [['前置知识', '条件概率'], ['完成后', '贝叶斯公式']],
  },
  {
    id: 'bayes', label: '贝叶斯公式', kind: 'concept', title: '贝叶斯公式',
    objective: '理解先验概率、似然和证据如何共同决定后验概率。', actionLabel: '我已理解，建议下一步',
    facts: [['前置知识', '全概率公式'], ['完成后', '可视化实验 / 理解检查']],
    note: '先识别事件划分，再写出先验概率和似然；不要只记住公式形式。',
  },
  {
    id: 'visualization', label: '可视化实验', kind: 'visualization', title: '可视化实验：贝叶斯更新',
    objective: '改变患病先验和检测灵敏度，观察后验概率如何变化。', actionLabel: '完成实验，进入理解检查',
    facts: [['关联知识点', '贝叶斯公式'], ['完成后', '理解检查']],
  },
  {
    id: 'checkpoint', label: '理解检查', kind: 'checkpoint', title: '理解检查',
    objective: '用一道短题确认你能区分先验、似然与后验。',
    facts: [['检查范围', '条件概率 · 全概率公式 · 贝叶斯公式'], ['完成条件', '选择正确并提交检查']],
  },
]

const CHECKPOINT_OPTIONS = [
  { id: 'prior', label: '提高先验概率 P(H) 本身', detail: '先验是检测前已有的信息，检测结果不会直接修改它。' },
  { id: 'posterior', label: '更新后验概率 P(H | +)', detail: '检测结果改变了我们对“患病”的置信程度。' },
  { id: 'joint', label: '只计算联合概率 P(H ∩ +)', detail: '联合概率是中间量，不是检测后的最终判断。' },
]

const EVIDENCE_ARTIFACT = {
  contract_type: 'assistant_artifact',
  artifact_id: 'preview-evidence-bayes',
  artifact_kind: 'evidence',
  payload: {
    title: 'RAG · 课程证据',
    items: [{
      cite_id: 'local-ec1651fc0692-7d96-c0034',
      title: '概率论与数理统计（OCR 全书）',
      page_start: 18,
      page_end: 19,
      heading_path: ['第一章 概率论的基本概念', '条件概率'],
      section: '贝叶斯公式',
      quote: '贝叶斯公式把先验概率与证据的似然联系起来，用来更新后验概率。',
    }],
  },
}

const RESOURCES = {
  'evidence-bayes': {
    id: 'evidence-bayes', kind: 'evidence', title: 'RAG 证据',
    render: () => el('div', { class: 'assistant-workspace__content' }, [
      assistantArtifactCard(EVIDENCE_ARTIFACT),
      el('p', { class: 'assistant-artifact__meta', text: '教材第 18–19 页 · 本地 OCR 课程资料' }),
    ]),
  },
  'case-medical': {
    id: 'case-medical', kind: 'case', title: '案例 · 医院检测',
    render: () => el('div', { class: 'assistant-workspace__content' }, [
      resourceCard({
        title: '医院检测', knowledge: ['贝叶斯公式'],
        description: '一名患者检测结果为阳性，但疾病患病率只有 1%。如何解释检测结果？',
        actions: [el('button', { class: 'button button--soft', type: 'button', text: '打开完整案例', onclick: () => showToast('正式系统会在这里打开完整案例。', 'info') })],
      }),
    ]),
  },
  'visualization-bayes': {
    id: 'visualization-bayes', kind: 'visualization', title: '可视化 · 贝叶斯更新',
    render: () => renderBayesVisualization(),
  },
}

const state = {
  mode: 'active', currentIndex: 4, expanded: window.innerWidth > 900, goalText: '条件概率与贝叶斯公式', draftGoal: '',
  scrollToBottom: false, scrollToTop: false, proposal: null, checkpointSelected: '', checkpointSubmitted: false, checkpointCorrect: false,
  priorPercent: 1,
  messages: [
    { role: 'user', text: '我想把条件概率和贝叶斯公式学扎实。' },
    { role: 'assistant', text: '我按课程 DAG 和教材章节整理了 7 个步骤。前 4 步已完成，现在继续第 5 步：贝叶斯公式。' },
  ],
  openTabIds: [], activeTabId: '', workspaceOpen: false,
}

const main = qs('#app-main')
const shell = qs('.app-shell')
const sidebarToggle = qs('#app-sidebar-toggle')
const sidebarFab = qs('#app-sidebar-fab')
const sidebarBackdrop = qs('#app-sidebar-backdrop')
const accountButton = qs('#app-account-button')
const accountMenu = qs('#app-account-menu')
const toastRegion = qs('#app-toast-region')
const mobileShell = window.matchMedia('(max-width: 900px)')
let sidebarCollapsed = false

function showToast(message, tone = 'info') {
  const node = el('div', { class: `toast toast--${tone}`, role: tone === 'danger' ? 'alert' : 'status', text: message })
  toastRegion.append(node)
  window.setTimeout(() => node.remove(), 2400)
}

function syncSidebar() {
  shell.dataset.sidebarCollapsed = String(sidebarCollapsed)
  const drawerOpen = shell.dataset.sidebarDrawerOpen === 'true'
  const expanded = mobileShell.matches ? drawerOpen : !sidebarCollapsed
  sidebarToggle.setAttribute('aria-expanded', String(expanded))
  sidebarToggle.setAttribute('aria-label', expanded ? '收起侧栏' : '展开侧栏')
  sidebarToggle.title = expanded ? '收起侧栏' : '展开侧栏'
  if (sidebarFab) {
    sidebarFab.setAttribute('aria-expanded', String(drawerOpen))
    sidebarFab.setAttribute('aria-label', drawerOpen ? '关闭主导航' : '打开主导航')
    sidebarFab.title = drawerOpen ? '关闭主导航' : '打开主导航'
  }
}

function toggleSidebar() {
  if (mobileShell.matches) {
    const open = shell.dataset.sidebarDrawerOpen !== 'true'
    shell.dataset.sidebarDrawerOpen = String(open)
    sidebarBackdrop.classList.toggle('is-open', open)
    sidebarBackdrop.setAttribute('aria-hidden', String(!open))
  } else {
    sidebarCollapsed = !sidebarCollapsed
  }
  syncSidebar()
}

function closeAccountMenu() {
  accountMenu.hidden = true
  accountButton.setAttribute('aria-expanded', 'false')
}

sidebarToggle.addEventListener('click', toggleSidebar)
sidebarFab?.addEventListener('click', () => { if (mobileShell.matches) toggleSidebar() })
sidebarBackdrop.addEventListener('click', () => {
  shell.dataset.sidebarDrawerOpen = 'false'
  sidebarBackdrop.classList.remove('is-open')
  sidebarBackdrop.setAttribute('aria-hidden', 'true')
  syncSidebar()
})
accountButton.addEventListener('click', (event) => {
  event.stopPropagation()
  const next = accountMenu.hidden
  accountMenu.hidden = !next
  accountButton.setAttribute('aria-expanded', String(next))
})
document.addEventListener('click', (event) => { if (!event.target.closest('#app-account-wrap')) closeAccountMenu() })
for (const link of qsa('a.app-nav__link')) {
  link.addEventListener('click', (event) => { event.preventDefault(); showToast('当前预览只展示学习助手页面。', 'info') })
}
for (const link of qsa('.app-account-menu__item, #app-logout')) {
  link.addEventListener('click', (event) => { event.preventDefault(); closeAccountMenu(); showToast('预览页不执行账号操作。', 'info') })
}

function completedStageIds() {
  if (state.mode === 'completed') return new Set(STAGES.map((stage) => stage.id))
  return new Set(STAGES.slice(0, state.currentIndex).map((stage) => stage.id))
}

function stageStatus(index) {
  if (state.mode === 'completed') return 'completed'
  if (index < state.currentIndex) return 'completed'
  if (index === state.currentIndex) return 'active'
  return 'pending'
}

function currentStage() { return STAGES[Math.min(state.currentIndex, STAGES.length - 1)] }

function stageFactGrid(stage) {
  return el('div', { class: 'assistant-journey-stage__facts' }, (stage.facts || []).map(([label, value]) => (
    el('div', { class: 'assistant-journey-stage__fact' }, [el('span', { text: label }), el('strong', { text: value })])
  )))
}

function statusLabelForStage(stage) {
  if (stage.kind === 'visualization') return '可选'
  if (stage.kind === 'checkpoint') return '检查'
  return '当前步骤'
}

function journeySteps() {
  return el('ol', { class: 'assistant-journey__steps', 'aria-label': '学习路径步骤' }, STAGES.map((stage, index) => {
    const status = stageStatus(index)
    return el('li', {}, [el('button', {
      class: 'assistant-journey__step', type: 'button', dataset: { status },
      'aria-current': status === 'active' ? 'step' : null,
      disabled: status === 'pending' && state.mode !== 'completed',
      onclick: () => { if (status === 'completed') showToast(`已完成：${stage.title}`, 'info') },
    }, [
      el('span', { class: 'assistant-journey__step-index', text: status === 'completed' ? '✓' : String(index + 1) }),
      el('span', { class: 'assistant-journey__step-label', text: stage.label }),
    ])])
  }))
}

function buildJourneyBar() {
  const completed = completedStageIds().size
  const stage = currentStage()
  const progress = state.mode === 'completed' ? `${STAGES.length} / ${STAGES.length} 已完成` : `${completed} / ${STAGES.length} 已完成 · 当前：${stage.label}`
  const editGoal = el('button', {
    class: 'assistant-journey__toggle', type: 'button', text: '调整目标',
    onclick: () => {
      state.draftGoal = state.goalText
      state.mode = 'empty'
      state.messages = []
      state.proposal = null
      render()
      qs('.assistant-journey-start__input')?.focus()
    },
  })
  const endPath = el('button', {
    class: 'assistant-journey__toggle', type: 'button', text: '结束路径',
    onclick: () => {
      state.mode = 'empty'
      state.messages = []
      state.proposal = null
      render()
      showToast('已结束当前学习路径（预览）', 'info')
    },
  })
  return el('div', { class: 'assistant-journey', dataset: { expanded: String(state.expanded) } }, [
    el('div', { class: 'assistant-journey__bar' }, [
      el('div', { class: 'assistant-journey__summary' }, [
        el('span', { class: 'assistant-journey__eyebrow', text: '学习路径' }),
        el('button', { class: 'assistant-journey__title', type: 'button', text: state.goalText, 'aria-expanded': String(state.expanded), onclick: () => { state.expanded = !state.expanded; render() } }),
        el('span', { class: 'assistant-journey__progress', text: progress }),
      ]),
      el('div', { class: 'assistant-journey__tools' }, [
        el('button', { class: 'assistant-journey__toggle', type: 'button', text: state.expanded ? '收起路径' : '展开路径', 'aria-expanded': String(state.expanded), onclick: () => { state.expanded = !state.expanded; render() } }),
        editGoal,
        endPath,
      ]),
    ]),
    journeySteps(),
  ])
}
function stageCard(stage) {
  const head = el('header', { class: 'assistant-journey-stage__head' }, [
    el('div', {}, [
      el('span', { class: 'assistant-journey-stage__eyebrow', text: `第 ${state.currentIndex + 1} / ${STAGES.length} 步` }),
      el('strong', { class: 'assistant-journey-stage__title', text: stage.title }),
    ]),
    statusBadge({ label: statusLabelForStage(stage), tone: stage.kind === 'visualization' ? 'muted' : 'info' }),
  ])
  const actions = []
  if (stage.kind !== 'checkpoint') {
    actions.push(el('button', { class: 'button button--primary', type: 'button', text: stage.actionLabel, onclick: () => proposeAdvance(state.currentIndex + 1) }))
    if (['conditional', 'total', 'bayes', 'visualization'].includes(stage.id)) {
      actions.push(el('button', { class: 'button button--soft', type: 'button', text: stage.id === 'visualization' ? '打开可视化实验' : '查看相关可视化', onclick: () => openResource('visualization-bayes') }))
    }
    if (stage.id === 'bayes') {
      actions.push(el('button', { class: 'button button--ghost', type: 'button', text: '再举一个例子', onclick: () => showToast('正式系统会结合课程证据再举一个例子。', 'info') }))
    }
  }
  return el('article', { class: 'assistant-artifact assistant-journey-stage' }, [
    head,
    el('p', { class: 'assistant-journey-stage__objective', text: stage.objective }),
    stageFactGrid(stage),
    stage.note ? el('p', { class: 'assistant-journey-stage__note', text: stage.note }) : null,
    actions.length ? el('div', { class: 'assistant-journey-stage__actions' }, actions) : null,
  ].filter(Boolean))
}

function formulaForBayes() {
  return formulaSurface({
    title: '贝叶斯公式',
    content: renderMixedMath(String.raw`$$P(A_i \mid B)=\frac{P(B \mid A_i)P(A_i)}{\sum_{j=1}^{n}P(B \mid A_j)P(A_j)}$$`),
    note: '先验与似然共同决定后验；分母是证据 B 的总概率。',
  })
}

function evidenceForBayes() {
  return assistantArtifactList([EVIDENCE_ARTIFACT], { onOpenEvidence: () => openResource('evidence-bayes') })
}

function proposalCard() {
  const proposal = state.proposal
  if (!proposal) return null
  return el('article', { class: 'assistant-artifact assistant-journey-proposal' }, [
    el('header', { class: 'assistant-journey-proposal__head' }, [
      el('strong', { class: 'assistant-journey-proposal__title', text: proposal.title }),
      statusBadge({ label: '待确认', tone: 'warn' }),
    ]),
    el('p', { class: 'assistant-journey-proposal__reason', text: proposal.reason }),
    el('div', { class: 'assistant-journey-proposal__actions' }, [
      el('button', { class: 'button button--primary', type: 'button', text: proposal.confirmLabel || '确认进入', onclick: applyProposal }),
      el('button', { class: 'button button--ghost', type: 'button', text: '暂不调整', onclick: () => { state.proposal = null; render() } }),
    ]),
  ])
}

function checkpointCard() {
  const checkpoint = state.checkpointSubmitted
  const feedback = checkpoint ? feedbackPanel({
    title: state.checkpointCorrect ? '回答正确' : '需要再看一下',
    message: state.checkpointCorrect
      ? '检测结果更新的是后验概率。先验概率来自检测前，联合概率只是计算过程中的中间量。'
      : '检测结果不会直接改变先验概率；它通过似然改变的是后验概率。建议回看全概率公式。',
    tone: state.checkpointCorrect ? 'success' : 'danger',
  }) : null
  const choice = choiceGroup({
    label: '理解检查题目', options: CHECKPOINT_OPTIONS, value: state.checkpointSelected,
    states: checkpoint ? { posterior: 'correct', prior: 'incorrect', joint: 'incorrect' } : {},
    disabled: checkpoint,
    onChange: (id) => { state.checkpointSelected = id; render() },
  })
  const actions = checkpoint
    ? (state.checkpointCorrect ? [] : [
      el('button', { class: 'button button--primary', type: 'button', text: '再试一次', onclick: () => {
        state.checkpointSelected = ''; state.checkpointSubmitted = false; state.checkpointCorrect = false; render()
      } }),
      el('button', { class: 'button button--soft', type: 'button', text: '查看全概率公式', onclick: () => openResource('evidence-bayes') }),
    ])
    : [el('button', { class: 'button button--primary', type: 'button', text: '提交检查', disabled: !state.checkpointSelected, onclick: () => {
      state.checkpointSubmitted = true
      state.checkpointCorrect = state.checkpointSelected === 'posterior'
      if (state.checkpointCorrect) {
        state.proposal = { action: 'complete', title: '完成学习路径', reason: '你已完成当前路径的全部步骤。查看总结后，可以开始新的学习目标。', confirmLabel: '查看完成总结' }
        state.scrollToBottom = true
      }
      render()
    } })]
  return el('article', { class: 'assistant-artifact assistant-journey-checkpoint' }, [
    el('p', { class: 'assistant-journey-checkpoint__question', text: '检测结果为阳性时，贝叶斯公式最直接更新的是哪一个量？' }),
    el('p', { class: 'assistant-journey-checkpoint__hint', text: '请选择最符合贝叶斯公式含义的一项。' }),
    choice, feedback,
    actions.length ? el('div', { class: 'assistant-journey-checkpoint__actions' }, actions) : null,
  ].filter(Boolean))
}

function completedCard() {
  return el('article', { class: 'assistant-artifact assistant-journey-summary' }, [
    el('header', { class: 'assistant-journey-summary__head' }, [
      el('div', {}, [
        el('span', { class: 'assistant-journey-stage__eyebrow', text: '学习路径完成' }),
        el('strong', { class: 'assistant-journey-summary__title', text: state.goalText }),
      ]),
      statusBadge({ label: '已完成', tone: 'success' }),
    ]),
    el('p', { class: 'assistant-journey-summary__description', text: '你已经完成目标路径的全部步骤，并完成了一次理解检查。' }),
    el('div', { class: 'assistant-journey-summary__facts' }, [
      el('div', { class: 'assistant-journey-summary__fact' }, [el('strong', { text: String(STAGES.length) }), el('span', { text: '完成步骤' })]),
      el('div', { class: 'assistant-journey-summary__fact' }, [el('strong', { text: '1' }), el('span', { text: '理解检查' })]),
      el('div', { class: 'assistant-journey-summary__fact' }, [el('strong', { text: '3' }), el('span', { text: '核心知识点' })]),
    ]),
    el('div', { class: 'assistant-journey-summary__actions' }, [
      el('button', { class: 'button button--primary', type: 'button', text: '开始新的学习路径', onclick: () => resetToEmpty() }),
      el('button', { class: 'button button--soft', type: 'button', text: '回看检查结果', onclick: () => showToast('检查结果已保存在你的学习路径中。', 'info') }),
    ]),
  ])
}

function startCard() {
  const inputNode = el('textarea', { class: 'ui-input assistant-journey-start__input', rows: '3', maxlength: '200', placeholder: '例如：我想先掌握条件概率和贝叶斯公式', 'aria-label': '学习目标' })
  inputNode.value = state.draftGoal || ''
  const presets = ['条件概率与贝叶斯公式', '随机变量的数字特征', '假设检验入门'].map((text) => el('button', {
    class: 'button button--soft assistant-journey-start__preset', type: 'button', text,
    onclick: () => { inputNode.value = text; inputNode.focus() },
  }))
  const form = el('form', { class: 'assistant-journey-start__form' }, [
    inputNode,
    el('div', { class: 'assistant-journey-start__presets' }, presets),
    el('button', { class: 'button button--primary assistant-journey-start__submit', type: 'submit', text: '生成学习路径' }),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    const goal = inputNode.value.trim()
    if (!goal) { showToast('请先输入学习目标。', 'warn'); inputNode.focus(); return }
    startJourney(goal)
  })
  return el('article', { class: 'assistant-artifact assistant-journey-start' }, [
    el('header', { class: 'assistant-journey-start__head' }, [el('div', {}, [
      el('span', { class: 'assistant-journey-stage__eyebrow', text: '学习路径' }),
      el('strong', { class: 'assistant-journey-start__title', text: '从目标开始' }),
    ])]),
    el('p', { class: 'assistant-journey-start__description', text: '告诉我你想学什么，我会根据课程 DAG 和教材章节整理一条可执行的学习路径。' }),
    form,
    el('p', { class: 'assistant-journey-start__hint', text: '也可以继续使用下方输入框直接提问；生成路径前不会写入正式学习画像。' }),
  ])
}

function startJourney(goal) {
  state.mode = 'active'; state.goalText = goal; state.currentIndex = 0; state.expanded = window.innerWidth > 900
  state.proposal = null; state.checkpointSelected = ''; state.checkpointSubmitted = false; state.checkpointCorrect = false
  state.messages = [
    { role: 'user', text: goal },
    { role: 'assistant', text: '我先根据课程 DAG 生成了一条建议路径。请从课程总览开始，确认每一步的目标和前置关系。' },
  ]
  state.scrollToBottom = false
  state.scrollToTop = true
  render()
}

function resetToEmpty() {
  state.mode = 'empty'; state.draftGoal = ''; state.messages = []; state.proposal = null
  state.scrollToTop = true
  render()
  qs('.assistant-journey-start__input')?.focus()
}

function proposeAdvance(nextIndex) {
  if (nextIndex >= STAGES.length) return
  const next = STAGES[nextIndex]
  state.proposal = {
    action: 'advance', nextIndex, title: `下一步建议：${next.title}`,
    reason: next.id === 'visualization'
      ? '你已理解贝叶斯公式，先用可视化观察先验、似然和后验的变化，再进入理解检查。'
      : `当前步骤已经完成。建议按推荐路径进入「${next.title}」，继续保持在课程 DAG 的主线上。`,
    confirmLabel: '确认进入',
  }
  state.scrollToBottom = true
  render()
}

function applyProposal() {
  const proposal = state.proposal
  if (!proposal) return
  state.proposal = null
  if (proposal.action === 'complete') { state.mode = 'completed'; state.scrollToBottom = true; render(); return }
  if (Number.isInteger(proposal.nextIndex)) {
    state.currentIndex = Math.min(proposal.nextIndex, STAGES.length - 1)
    state.checkpointSelected = ''; state.checkpointSubmitted = false; state.checkpointCorrect = false
    state.scrollToTop = true
    render()
  }
}

function renderBayesVisualization() {
  const chartHost = el('div')
  const chart = () => {
    const prior = state.priorPercent / 100
    const posterior = (prior * 0.95) / (prior * 0.95 + (1 - prior) * 0.05)
    return miniBarChart({
      title: '贝叶斯后验更新', meta: `先验 ${state.priorPercent}% · 灵敏度 95% · 假阳性率 5%`,
      values: [prior, 0.95, posterior], mean: posterior, meanLabel: `后验 ${(posterior * 100).toFixed(1)}%`,
      ariaLabel: '先验、灵敏度和后验概率的对比图',
    })
  }
  const updateChart = () => mount(chartHost, chart())
  const control = parameterControl({
    label: '患病先验', value: state.priorPercent, min: 1, max: 20, step: 1, format: (value) => `${value}%`,
    hint: '拖动滑块观察检测结果为阳性后，后验概率如何变化。',
    onInput: (value) => { state.priorPercent = value; updateChart() },
  })
  updateChart()
  return el('div', { class: 'assistant-workspace__content' }, [
    control, chartHost,
    el('p', { class: 'assistant-artifact__meta', text: '这里展示的是交互预览，不写入个人可视化资产。' }),
  ])
}let workspace = null
let panel = null
let panelContent = null
let panelTabs = null
let panelLabel = null
let workspaceButton = null
let panelExpand = null
let panelBackdrop = null
let thread = null
let messages = null
let input = null
let journeyHost = null
let head = null
let historySlot = null
let answerSlot = null
let composer = null
let workspaceMain = null

function activeTab() {
  return state.openTabIds.find((id) => id === state.activeTabId) || null
}

function browserTabs() {
  if (!state.openTabIds.length) return null
  return el('div', { class: 'assistant-workspace__browser-tabs', role: 'tablist', 'aria-label': '已打开资源' }, state.openTabIds.map((id) => {
    const resource = RESOURCES[id]
    if (!resource) return null
    return el('div', {
      class: 'assistant-workspace__browser-tab',
      dataset: { active: String(id === state.activeTabId) },
      role: 'presentation',
    }, [
      el('button', {
        class: 'assistant-workspace__browser-tab-main', type: 'button', role: 'tab',
        'aria-selected': String(id === state.activeTabId), title: resource.title, text: resource.title,
        onclick: () => { state.activeTabId = id; state.workspaceOpen = true; renderWorkspace() },
      }),
      el('button', {
        class: 'assistant-workspace__browser-tab-close', type: 'button',
        'aria-label': `关闭 ${resource.title}`, title: '关闭', text: '×',
        onclick: (event) => { event.stopPropagation(); closeResource(id) },
      }),
    ])
  }).filter(Boolean))
}

function renderWorkspace() {
  if (!workspace) return
  workspace.dataset.panelOpen = String(state.workspaceOpen)
  panel.setAttribute('aria-hidden', String(!state.workspaceOpen))
  panelBackdrop.classList.toggle('is-open', state.workspaceOpen)
  workspaceButton.textContent = state.openTabIds.length ? `资源工作区 ${state.openTabIds.length}` : '资源工作区'
  workspaceButton.setAttribute('aria-expanded', String(state.workspaceOpen))
  const tab = activeTab()
  const resource = tab ? RESOURCES[tab] : null
  panelLabel.textContent = resource ? ({ evidence: 'RAG 证据', case: '案例', visualization: '可视化' }[resource.kind] || '资源工作区') : '资源工作区'
  const tabs = browserTabs()
  mount(panelTabs, ...(tabs ? [tabs] : []))
  if (!resource) {
    mount(panelContent, emptyState({ title: '当前暂无资源', hint: '从对话中的证据、案例或可视化卡点击“在右栏显示”。' }))
  } else {
    mount(panelContent, resource.render())
  }
}

function openResource(id) {
  const resource = RESOURCES[id]
  if (!resource) return
  if (!state.openTabIds.includes(id)) state.openTabIds = [...state.openTabIds, id].slice(-20)
  state.activeTabId = id
  state.workspaceOpen = true
  renderWorkspace()
}

function closeResource(id) {
  state.openTabIds = state.openTabIds.filter((item) => item !== id)
  if (!state.openTabIds.length) {
    state.activeTabId = ''
    state.workspaceOpen = false
  } else if (state.activeTabId === id) {
    state.activeTabId = state.openTabIds[state.openTabIds.length - 1]
  }
  renderWorkspace()
}

function renderConversation() {
  if (state.mode === 'empty') {
    mount(historySlot)
    mount(answerSlot, startCard())
    return
  }
  if (state.messages.length) {
    mount(historySlot, el('div', { class: 'assistant-thread__history' }, state.messages.map((message) => (
      agentMessage({ role: message.role, children: [el('p', { text: message.text })] })
    ))))
  } else {
    mount(historySlot)
  }
  if (state.mode === 'completed') {
    mount(answerSlot, agentMessage({
      role: 'assistant',
      meta: '学习助手 · 学习路径',
      children: [completedCard()],
    }))
    return
  }
  const stage = currentStage()
  const content = [
    stageCard(stage),
    ...(stage.id === 'bayes' ? [formulaForBayes(), evidenceForBayes()] : []),
    stage.kind === 'checkpoint' ? checkpointCard() : null,
    state.proposal ? proposalCard() : null,
  ].filter(Boolean)
  mount(answerSlot, agentMessage({
    role: 'assistant',
    meta: '学习助手 · 学习路径',
    children: content,
  }))
}

function renderJourney() {
  const visible = state.mode !== 'empty'
  journeyHost.hidden = !visible
  head.classList.toggle('assistant-head--journey', visible)
  mount(journeyHost, ...(visible ? [buildJourneyBar()] : []))
}

function syncInsets() {
  if (!composer || !workspaceMain) return
  const composerHeight = composer.getBoundingClientRect().height
  if (!composerHeight) return
  const gutter = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--layout-page-gutter')) || 0
  workspaceMain.style.setProperty('--assistant-composer-inset', `${Math.ceil(composerHeight + gutter + 12)}px`)
}

function render() {
  const previousScroll = thread ? thread.scrollTop : 0
  renderJourney()
  renderConversation()
  renderWorkspace()
  input.placeholder = state.mode === 'active'
    ? '围绕当前步骤继续提问，或让我开始下一步……'
    : '告诉我学习目标，或直接提问……'
  window.requestAnimationFrame(() => {
    syncInsets()
    if (!thread) return
    if (state.scrollToBottom) thread.scrollTo({ top: thread.scrollHeight, behavior: 'smooth' })
    else if (state.scrollToTop) thread.scrollTo({ top: 0, behavior: 'auto' })
    else thread.scrollTop = previousScroll
    state.scrollToBottom = false
    state.scrollToTop = false
  })
}

function buildAssistantWorkspace() {
  workspace = el('div', { class: 'assistant-workspace', 'data-panel-open': 'false' })
  input = el('textarea', {
    class: 'assistant__input', rows: '3', maxlength: '4000',
    placeholder: '围绕当前步骤继续提问，或让我开始下一步……', 'aria-label': '课程学习问题',
  })
  const submit = el('button', {
    class: 'assistant-composer__send', type: 'submit', text: '↑', 'aria-label': '发送课程问题', title: '发送',
  })
  const status = el('div', { class: 'assistant__status', role: 'status', 'aria-live': 'polite' }, [
    el('span', { class: 'assistant-status-spinner', 'aria-hidden': 'true', hidden: true }),
    el('span', { class: 'assistant-status-text', text: '尚未提问' }),
  ])
  const contextValue = el('span', { text: '32%' })
  const contextTip = el('div', { class: 'assistant-context-tip', id: 'assistant-context-tip', role: 'tooltip' }, [
    el('strong', { text: '当前上下文预算' }),
    el('br'),
    '模型窗口约 16,000 tokens · 本轮估算 5,120 / 16,000',
    el('br'),
    '当前问题 240 · 证据/工具 2,100 · 最近对话 1,800 · 摘要 980',
  ])
  const contextRing = el('button', {
    class: 'assistant-context-ring', type: 'button', style: '--context-progress: 0.32',
    'aria-label': '查看本轮上下文使用情况', 'aria-describedby': 'assistant-context-tip', title: '本轮上下文使用估算',
  }, [contextValue])
  const contextWrap = el('div', { class: 'assistant-context-wrap' }, [contextRing, contextTip])
  const modelName = el('span', { class: 'assistant-model-name', text: 'deepseek-chat' })
  const form = el('form', { class: 'assistant__form' }, [
    input,
    el('div', { class: 'assistant-composer__foot' }, [
      el('div', { class: 'assistant-composer__status-group' }, [status]),
      el('div', { class: 'assistant-composer__controls' }, [contextWrap, modelName, submit]),
    ]),
  ])
  form.addEventListener('submit', (event) => {
    event.preventDefault()
    const query = input.value.trim()
    if (!query) return
    input.value = ''
    if (state.mode === 'empty') { startJourney(query); return }
    state.messages.push({ role: 'user', text: query })
    state.messages.push({
      role: 'assistant',
      text: '这是 Journey 预览：正式系统会在当前步骤内结合课程证据继续回答，并保持当前学习路径。',
    })
    state.scrollToBottom = true
    render()
  })
  composer = el('div', { class: 'assistant-composer' }, [form])

  workspaceButton = el('button', {
    class: 'button button--soft', type: 'button', text: '资源工作区',
    'aria-controls': 'assistant-resource-panel', 'aria-expanded': 'false',
    onclick: () => { state.workspaceOpen = !state.workspaceOpen; renderWorkspace() },
  })
  const clear = el('button', {
    class: 'button button--primary', type: 'button', text: '＋ 新对话',
    onclick: () => {
      state.messages = []; state.proposal = null; state.scrollToBottom = false; state.scrollToTop = true
      render()
      showToast('已开始新对话；当前学习路径保持。', 'success')
    },
  })
  head = el('header', { class: 'assistant-head app-sticky-head' }, [
    el('div', { class: 'assistant-head__copy' }, [
      el('h1', { text: '学习助手' }),
      el('p', { text: '当前课程上下文会随每轮请求最小化发送。' }),
    ]),
    el('div', { class: 'assistant-head__actions' }, [workspaceButton, clear]),
  ])
  journeyHost = el('div', { class: 'assistant-journey-host' })
  head.append(journeyHost)

  historySlot = el('div', { class: 'assistant__history-slot' })
  answerSlot = el('div', { class: 'assistant__answer-slot' })
  messages = el('div', { class: 'assistant-thread__content' }, [historySlot, answerSlot])
  const messageLog = el('div', {
    class: 'assistant-thread__messages', role: 'log', 'aria-live': 'polite', 'aria-label': '课程问答记录',
  }, [messages])
  thread = el('div', { class: 'assistant-thread' }, [head, messageLog])
  workspaceMain = el('div', { class: 'assistant-workspace__main' }, [thread, composer])

  panelLabel = el('h2', { class: 'assistant-workspace__toolbar-label', text: '资源工作区' })
  panelTabs = el('div', { class: 'assistant-workspace__tabs-slot' })
  panelContent = el('div', { class: 'assistant-workspace__panel-body' })
  const panelScroll = el('div', { class: 'assistant-workspace__scroll' }, [panelContent])
  panelExpand = el('button', {
    class: 'app-icon-button', type: 'button', text: '⤢', 'aria-label': '展开本轮产物', title: '展开工作区',
    onclick: () => {
      const expanded = workspace.dataset.panelExpanded === 'true'
      workspace.dataset.panelExpanded = String(!expanded)
      panelExpand.textContent = expanded ? '⤢' : '↙'
      panelExpand.setAttribute('aria-label', expanded ? '展开本轮产物' : '恢复侧栏')
      window.requestAnimationFrame(syncInsets)
    },
  })
  const panelCollapse = el('button', {
    class: 'app-icon-button', type: 'button', text: '›', 'aria-label': '折叠资源工作区', title: '折叠工作区',
    onclick: () => { state.workspaceOpen = false; renderWorkspace(); input.focus() },
  })
  const panelResizer = el('button', {
    class: 'assistant-workspace__resizer', type: 'button', role: 'separator',
    'aria-label': '调整本轮产物栏宽度', 'aria-orientation': 'vertical',
  })
  let resizing = false
  const stopResize = () => {
    if (!resizing) return
    resizing = false
    document.body.style.cursor = ''
    window.removeEventListener('pointermove', resizePanel)
    window.removeEventListener('pointerup', stopResize)
    window.removeEventListener('pointercancel', stopResize)
  }
  const resizePanel = (event) => {
    if (!resizing) return
    event.preventDefault()
    const width = Math.min(900, Math.max(320, workspace.getBoundingClientRect().right - event.clientX))
    document.documentElement.style.setProperty('--layout-assistant-panel-width', `${Math.round(width)}px`)
  }
  panelResizer.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'mouse' && event.button !== 0) return
    resizing = true
    document.body.style.cursor = 'col-resize'
    window.addEventListener('pointermove', resizePanel)
    window.addEventListener('pointerup', stopResize)
    window.addEventListener('pointercancel', stopResize)
  })
  panel = el('aside', {
    class: 'assistant-workspace__panel', id: 'assistant-resource-panel', 'aria-label': '本轮产物', 'aria-hidden': 'true',
  }, [
    panelResizer,
    el('div', { class: 'assistant-workspace__toolbar' }, [
      el('div', { class: 'assistant-workspace__toolbar-head' }, [
        el('div', { class: 'assistant-workspace__toolbar-copy' }, [panelLabel]),
        el('div', { class: 'assistant-workspace__panel-actions' }, [panelExpand, panelCollapse]),
      ]),
      panelTabs,
    ]),
    panelScroll,
  ])
  panelBackdrop = el('div', { class: 'assistant-workspace__backdrop' })
  panelBackdrop.addEventListener('click', () => { state.workspaceOpen = false; renderWorkspace(); input.focus() })

  workspace.append(workspaceMain, panel)
  if (typeof ResizeObserver === 'function') new ResizeObserver(syncInsets).observe(composer)
  window.addEventListener('resize', syncInsets)
}

function renderFullPage() {
  buildAssistantWorkspace()
  mount(main, el('section', { class: 'assistant-page', dataset: { block: 'assistant' } }, [workspace, panelBackdrop]))
  render()
  window.requestAnimationFrame(syncInsets)
}

syncSidebar()
renderFullPage()