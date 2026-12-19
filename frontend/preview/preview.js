import katex from '../vendor/katex/katex.mjs'

const STORAGE_KEY = 'probc v2.preview.preferences.v1'
const PANEL_BREAKPOINT = 1280
const root = document.documentElement
const TOAST_DURATION = Object.freeze({ info: 1500, success: 2000, warning: 3000, danger: 4000 })
const REASONING_PREVIEW_LINES = Object.freeze([
  '先确认用户需要学情诊断和可视化推荐。',
  '错题集中在条件概率与全概率公式。',
  '检查标准目录中是否有匹配的可视化。',
  '贝叶斯公式有案例和患病检测可视化。',
  '正文先概括薄弱点，再说明推荐理由。',
  '资源卡只展示建议，不自动打开右栏。',
])
const DEFAULT_PREFERENCES = Object.freeze({
  fontScale: 1,
  fontWeight: 400,
  sidebarWidth: 232,
  sidebarCollapsed: false,
  assistantPanelWidth: 400,
})

function clamp(value, minimum, maximum) {
  return Math.min(maximum, Math.max(minimum, value))
}

function numberInRange(value, fallback, minimum, maximum) {
  const number = Number(value)
  return Number.isFinite(number) ? clamp(number, minimum, maximum) : fallback
}

function loadPreferences() {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}')
    return {
      fontScale: numberInRange(parsed.fontScale, DEFAULT_PREFERENCES.fontScale, 0.9, 1.2),
      fontWeight: Number(parsed.fontWeight) === 500 ? 500 : 400,
      sidebarWidth: Math.round(numberInRange(parsed.sidebarWidth, DEFAULT_PREFERENCES.sidebarWidth, 200, 320)),
      sidebarCollapsed: parsed.sidebarCollapsed === true,
      assistantPanelWidth: Math.round(numberInRange(parsed.assistantPanelWidth, DEFAULT_PREFERENCES.assistantPanelWidth, 320, 520)),
    }
  } catch {
    return { ...DEFAULT_PREFERENCES }
  }
}

const storedPreferences = loadPreferences()
const state = {
  fontScale: storedPreferences.fontScale,
  weight: storedPreferences.fontWeight,
  sidebarWidth: storedPreferences.sidebarWidth,
  collapsed: storedPreferences.sidebarCollapsed,
  assistantPanelWidth: storedPreferences.assistantPanelWidth,
}

function persistPreferences() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      fontScale: state.fontScale,
      fontWeight: state.weight,
      sidebarWidth: state.sidebarWidth,
      sidebarCollapsed: state.collapsed,
      assistantPanelWidth: state.assistantPanelWidth,
    }))
  } catch {
    // 预览仍可使用，只是刷新后回到默认值。
  }
}

function applyDesignState() {
  root.style.setProperty('--pv-font-scale', String(state.fontScale))
  root.style.setProperty('--pv-body-weight', String(state.weight))
  root.style.setProperty('--pv-sidebar-width', `${state.sidebarWidth}px`)
  root.style.setProperty('--pv-assistant-panel-width', `${state.assistantPanelWidth}px`)

  const shell = document.querySelector('[data-shell-layout]')
  if (shell) shell.dataset.sidebarCollapsed = String(state.collapsed)

  for (const input of document.querySelectorAll('[data-font-scale]')) input.value = String(Math.round(state.fontScale * 100))
  for (const output of document.querySelectorAll('[data-font-scale-output]')) output.textContent = `${Math.round(state.fontScale * 100)}%`
  for (const button of document.querySelectorAll('[data-font-weight]')) {
    button.setAttribute('aria-pressed', String(Number(button.dataset.fontWeight) === state.weight))
  }
  for (const input of document.querySelectorAll('[data-sidebar-width-input]')) input.value = String(state.sidebarWidth)
  for (const output of document.querySelectorAll('[data-sidebar-width-output]')) output.textContent = state.collapsed ? '图标栏' : `${state.sidebarWidth} px`
  for (const button of document.querySelectorAll('[data-sidebar-toggle-label]')) {
    button.textContent = state.collapsed ? '展开侧栏' : '折叠侧栏'
  }
  for (const input of document.querySelectorAll('[data-assistant-panel-width]')) input.value = String(state.assistantPanelWidth)
  for (const output of document.querySelectorAll('[data-assistant-panel-width-output]')) output.textContent = `${state.assistantPanelWidth} px`
  syncSidebarToggle()
  positionToastRegion()
}

function commitPreferences() {
  applyDesignState()
  persistPreferences()
}

function resetDesignState() {
  Object.assign(state, {
    fontScale: DEFAULT_PREFERENCES.fontScale,
    weight: DEFAULT_PREFERENCES.fontWeight,
    sidebarWidth: DEFAULT_PREFERENCES.sidebarWidth,
    collapsed: DEFAULT_PREFERENCES.sidebarCollapsed,
    assistantPanelWidth: DEFAULT_PREFERENCES.assistantPanelWidth,
  })
  try { localStorage.removeItem(STORAGE_KEY) } catch { /* noop */ }
  closeWorkspacePanel({ restoreFocus: false })
  applyDesignState()
  showToast('已恢复默认字号、字重、栏宽与侧栏状态', 'success')
}

function ensureToastRegion() {
  let region = document.querySelector('[data-toast-region]')
  if (region) return region
  region = document.createElement('div')
  region.className = 'pv-toast-region'
  region.dataset.toastRegion = ''
  region.setAttribute('aria-live', 'polite')
  region.setAttribute('aria-atomic', 'false')
  document.body.append(region)
  positionToastRegion(region)
  return region
}

function positionToastRegion(existingRegion = document.querySelector('[data-toast-region]')) {
  const region = existingRegion
  if (!region) return
  const main = document.querySelector('.pv-shell-main, .pv-page')
  if (!main) return
  const mainRect = main.getBoundingClientRect()
  const topbar = document.querySelector('.pv-shell-topbar, .pv-preview-bar')
  const sidebar = document.querySelector('.pv-shell-sidebar')
  const topbarBottom = topbar?.getBoundingClientRect().bottom ?? 0
  const horizontalSidebar = sidebar && getComputedStyle(sidebar).position !== 'sticky'
  const sidebarBottom = horizontalSidebar ? sidebar.getBoundingClientRect().bottom : 0
  const top = Math.max(topbarBottom, sidebarBottom) + Number.parseFloat(getComputedStyle(root).getPropertyValue('--pv-toast-offset')) || 12
  region.style.top = `${top}px`
  region.style.left = `${mainRect.left + mainRect.width / 2}px`
  region.style.width = `${Math.max(0, Math.min(520, mainRect.width - 32))}px`
}

function dismissToast(node) {
  node.remove()
}

function showToast(message, tone = 'info') {
  const safeTone = Object.hasOwn(TOAST_DURATION, tone) ? tone : 'info'
  const region = ensureToastRegion()
  const toast = document.createElement('div')
  toast.className = `pv-toast pv-toast--${safeTone}`
  toast.setAttribute('role', safeTone === 'danger' ? 'alert' : 'status')
  const text = document.createElement('span')
  text.textContent = message
  toast.append(text)
  region.append(toast)
  window.setTimeout(() => dismissToast(toast), TOAST_DURATION[safeTone])
}

function openOverlay(node) {
  if (!node) return
  node.classList.add('is-open')
  node.setAttribute('aria-hidden', 'false')
  const focusTarget = node.querySelector('[data-autofocus], button, input, select, textarea, a[href]')
  focusTarget?.focus()
}

function openDrawer(drawerId) {
  const drawer = document.getElementById(drawerId)
  const backdrop = document.querySelector(`[data-drawer-backdrop="${drawerId}"]`)
  openOverlay(backdrop)
  openOverlay(drawer)
}

function closeOverlay(node) {
  if (!node) return
  node.classList.remove('is-open')
  node.setAttribute('aria-hidden', 'true')
}

function closeAccountMenu() {
  const menu = document.querySelector('[data-account-menu]')
  if (menu) menu.hidden = true
  document.querySelector('[data-action="toggle-account-menu"]')?.setAttribute('aria-expanded', 'false')
}

function closeAllOverlays() {
  for (const node of document.querySelectorAll('.pv-overlay.is-open, .pv-drawer.is-open, .pv-drawer-backdrop.is-open')) {
    closeOverlay(node)
  }
  for (const popover of document.querySelectorAll('.pv-popover')) popover.hidden = true
  closeAccountMenu()
  closeWorkspacePanel({ restoreFocus: false })
  setMobileSidebar(false)
}

function setFontScale(value) {
  state.fontScale = clamp(Number(value) / 100, 0.9, 1.2)
  commitPreferences()
}

function setFontWeight(weight) {
  state.weight = Number(weight) === 500 ? 500 : 400
  commitPreferences()
}

function setSidebarWidth(value) {
  const next = Number(value)
  if (!Number.isFinite(next)) return
  if (next < 180) {
    state.collapsed = true
  } else {
    state.collapsed = false
    state.sidebarWidth = clamp(next, 200, 320)
  }
  commitPreferences()
}

function toggleSidebar() {
  if (window.innerWidth <= 900) {
    setMobileSidebar(document.querySelector('[data-shell-layout]')?.dataset.sidebarDrawerOpen !== 'true')
    return
  }
  state.collapsed = !state.collapsed
  commitPreferences()
}

function setAssistantPanelWidth(value) {
  const next = Math.round(numberInRange(value, state.assistantPanelWidth, 320, 520))
  state.assistantPanelWidth = next
  commitPreferences()
}

function setMobileSidebar(open) {
  const shell = document.querySelector('[data-shell-layout]')
  const backdrop = document.querySelector('[data-sidebar-backdrop]')
  if (!shell) return
  shell.dataset.sidebarDrawerOpen = String(open)
  if (backdrop) backdrop.classList.toggle('is-open', open)
  syncSidebarToggle()
}

function syncSidebarToggle() {
  const trigger = document.querySelector('[data-shell-sidebar-toggle]')
  if (!trigger) return
  const mobile = window.innerWidth <= 900
  const drawerOpen = document.querySelector('[data-shell-layout]')?.dataset.sidebarDrawerOpen === 'true'
  const label = mobile
    ? (drawerOpen ? '关闭主导航' : '打开主导航')
    : (state.collapsed ? '展开侧栏' : '折叠侧栏')
  trigger.setAttribute('aria-label', label)
  trigger.setAttribute('title', label)
  trigger.setAttribute('aria-expanded', String(mobile ? drawerOpen : !state.collapsed))
}

function resetPreviewScroll(viewName = document.body.dataset.previewView) {
  document.querySelector('.pv-shell-main, .pv-page')?.scrollTo({ top: 0, behavior: 'auto' })
  const view = viewName ? document.querySelector(`[data-demo-view="${viewName}"]`) : null
  view?.querySelector('.pv-agent-thread')?.scrollTo({ top: 0, behavior: 'auto' })
  view?.querySelector('.pv-workspace-panel')?.scrollTo({ top: 0, behavior: 'auto' })
}

function syncAgentInsets() {
  const main = document.querySelector('.pv-agent-main')
  const head = main?.querySelector('.pv-agent-head')
  const composer = main?.querySelector('.pv-agent-composer')
  if (!main || !head || !composer) return
  const headHeight = head.getBoundingClientRect().height
  const composerHeight = composer.getBoundingClientRect().height
  if (!headHeight || !composerHeight) return
  const gutter = Number.parseFloat(getComputedStyle(root).getPropertyValue('--pv-page-gutter')) || 0
  main.style.setProperty('--pv-agent-head-inset', `${Math.ceil(headHeight)}px`)
  main.style.setProperty('--pv-agent-composer-inset', `${Math.ceil(composerHeight + gutter + 12)}px`)
}

function initializeAgentInsets() {
  const main = document.querySelector('.pv-agent-main')
  const head = main?.querySelector('.pv-agent-head')
  const composer = main?.querySelector('.pv-agent-composer')
  if (!main || !head || !composer) return
  if (typeof ResizeObserver === 'function') {
    const observer = new ResizeObserver(syncAgentInsets)
    observer.observe(head)
    observer.observe(composer)
  }
  syncAgentInsets()
}

function showView(name) {
  for (const view of document.querySelectorAll('[data-demo-view]')) {
    view.hidden = view.dataset.demoView !== name
  }
  const navByView = { home: '首页', assistant: '学习助手' }
  for (const link of document.querySelectorAll('.pv-nav-link')) {
    link.classList.toggle('is-active', link.dataset.navLabel === navByView[name])
  }
  if (name !== 'assistant') closeWorkspacePanel({ restoreFocus: false })
  document.body.dataset.previewView = name
  setMobileSidebar(false)
  resetPreviewScroll(name)
  if (name === 'assistant') window.requestAnimationFrame(syncAgentInsets)
}

const panelMeta = {
  rag: ['课程证据', '教材原文、页码与命中片段。'],
  visualization: ['贝叶斯后验更新', '大图、参数与选中上下文。'],
  case: ['医院检测案例', '背景、假设、步骤与证据。'],
}
let workspaceTrigger = null

function updateWorkspaceBackdrop() {
  const workspace = document.querySelector('[data-demo-view="assistant"]')
  const backdrop = document.querySelector('[data-workspace-backdrop]')
  if (!backdrop) return
  const open = workspace?.dataset.panelOpen === 'true'
  backdrop.hidden = !open || window.innerWidth >= PANEL_BREAKPOINT
}

function openWorkspacePanel(kind, trigger) {
  if (!panelMeta[kind]) return
  const workspace = document.querySelector('[data-demo-view="assistant"]')
  const panel = document.querySelector('[data-workspace-panel]')
  if (!workspace || !panel) return
  if (workspaceTrigger && workspaceTrigger !== trigger) workspaceTrigger.setAttribute('aria-expanded', 'false')
  workspaceTrigger = trigger
  workspace.dataset.panelOpen = 'true'
  panel.dataset.panelKind = kind
  panel.setAttribute('aria-hidden', 'false')
  trigger.setAttribute('aria-expanded', 'true')
  panel.querySelector('#workspace-panel-title').textContent = panelMeta[kind][0]
  panel.querySelector('[data-panel-subtitle]').textContent = panelMeta[kind][1]
  for (const content of panel.querySelectorAll('[data-panel-content]')) content.hidden = content.dataset.panelContent !== kind
  updateWorkspaceBackdrop()
}

function closeWorkspacePanel({ restoreFocus = true } = {}) {
  const workspace = document.querySelector('[data-demo-view="assistant"]')
  const panel = document.querySelector('[data-workspace-panel]')
  if (!workspace || !panel || workspace.dataset.panelOpen !== 'true') return
  workspace.dataset.panelOpen = 'false'
  panel.setAttribute('aria-hidden', 'true')
  workspaceTrigger?.setAttribute('aria-expanded', 'false')
  const previous = workspaceTrigger
  workspaceTrigger = null
  updateWorkspaceBackdrop()
  if (restoreFocus) previous?.focus()
}

function createMessage(text, user = false) {
  const row = document.createElement('div')
  row.className = user ? 'pv-message pv-message--user' : 'pv-message'
  const avatar = document.createElement('span')
  avatar.className = 'pv-message__avatar'
  avatar.textContent = user ? '你' : 'P'
  const body = document.createElement('div')
  body.className = 'pv-message__body'
  const paragraph = document.createElement('p')
  paragraph.textContent = text
  body.append(paragraph)
  row.append(avatar, body)
  return row
}

function handleAction(event) {
  const target = event.target.closest('[data-action]')
  if (!target) return
  const { action } = target.dataset
  if (action === 'replay-reasoning') {
    target.closest('[data-reasoning-demo]')?.dispatchEvent(new Event('reasoning-replay'))
  } else if (action === 'toggle-reasoning-process') {
    target.closest('[data-reasoning-demo]')?.dispatchEvent(new Event('reasoning-toggle'))
  } else if (action === 'toast') {
    event.preventDefault()
    showToast(target.dataset.message || '操作已完成', target.dataset.tone || 'info')
  } else if (action === 'simulate-loading') {
    target.classList.add('is-loading')
    target.disabled = true
    window.setTimeout(() => {
      target.classList.remove('is-loading')
      target.disabled = false
      showToast('模拟操作已完成', 'success')
    }, 900)
  } else if (action === 'open-modal') {
    openOverlay(document.getElementById(target.dataset.target))
  } else if (action === 'close-modal' || action === 'close-drawer') {
    const drawer = target.closest('.pv-drawer')
    closeOverlay(target.closest('.pv-overlay, .pv-drawer'))
    if (action === 'close-drawer') closeOverlay(document.querySelector(`[data-drawer-backdrop="${drawer?.id || ''}"]`))
    if (target.dataset.message) showToast(target.dataset.message, 'success')
  } else if (action === 'open-drawer') {
    openDrawer(target.dataset.target)
  } else if (action === 'toggle-popover') {
    const popover = document.getElementById(target.dataset.target)
    if (popover) popover.hidden = !popover.hidden
  } else if (action === 'toggle-account-menu') {
    const menu = document.querySelector('[data-account-menu]')
    if (menu) {
      menu.hidden = !menu.hidden
      target.setAttribute('aria-expanded', String(!menu.hidden))
    }
  } else if (action === 'account-option') {
    closeAccountMenu()
    showToast(target.dataset.message || '预览页未接入正式账号功能', 'info')
  } else if (action === 'toggle-sidebar') {
    toggleSidebar()
  } else if (action === 'show-home-view') {
    event.preventDefault()
    showView('home')
  } else if (action === 'show-assistant-view') {
    event.preventDefault()
    showView('assistant')
  } else if (action === 'show-profile-view') {
    closeAccountMenu()
    showView('profile')
  } else if (action === 'show-settings-view') {
    event.preventDefault()
    closeAccountMenu()
    showView('settings')
  } else if (action === 'new-agent-chat') {
    const thread = document.querySelector('[data-agent-thread]')
    const messages = document.querySelector('[data-agent-messages]')
    if (messages) messages.replaceChildren(createMessage('新对话已开始。你可以从课程总览、某个知识点或具体问题开始。'))
    thread?.scrollTo({ top: 0, behavior: 'auto' })
    closeWorkspacePanel({ restoreFocus: false })
    showToast('已创建新对话；当前草稿已清空', 'success')
  } else if (action === 'send-agent-message') {
    const composer = target.closest('.pv-agent-composer')
    const input = composer?.querySelector('textarea')
    const thread = document.querySelector('[data-agent-thread]')
    const messages = document.querySelector('[data-agent-messages]')
    const message = input?.value.trim()
    if (!message) {
      showToast('请输入问题后再发送', 'warning')
    } else if (messages) {
      messages.append(createMessage(message, true))
      input.value = ''
      thread.scrollTo({ top: thread.scrollHeight, behavior: 'smooth' })
      showToast('预览页仅展示发送后的界面，不调用真实 Agent', 'info')
    }
  } else if (action === 'open-workspace-panel') {
    openWorkspacePanel(target.dataset.panelKind, target)
  } else if (action === 'close-workspace-panel') {
    closeWorkspacePanel()
  } else if (action === 'reset-design') {
    resetDesignState()
  } else if (action === 'reset-sidebar') {
    state.collapsed = false
    state.sidebarWidth = DEFAULT_PREFERENCES.sidebarWidth
    commitPreferences()
  } else if (action === 'font-weight') {
    setFontWeight(target.dataset.fontWeight)
  } else if (action === 'tab') {
    const group = target.closest('[data-tabs]')
    if (!group) return
    for (const tab of group.querySelectorAll('[role="tab"]')) {
      const selected = tab === target
      tab.setAttribute('aria-selected', String(selected))
      tab.tabIndex = selected ? 0 : -1
    }
    for (const panel of group.querySelectorAll('[role="tabpanel"]')) panel.hidden = panel.id !== target.dataset.tabTarget
    resetPreviewScroll()
  } else if (action === 'segment') {
    const group = target.closest('[data-segment]')
    if (!group) return
    for (const button of group.querySelectorAll('button')) button.setAttribute('aria-pressed', String(button === target))
    showToast(`已切换到“${target.textContent.trim()}”`, 'info')
  } else if (action === 'choice-select') {
    const group = target.closest('[data-choice-group]')
    if (!group) return
    for (const button of group.querySelectorAll('[role="radio"]')) {
      const selected = button === target
      button.setAttribute('aria-checked', String(selected))
      button.tabIndex = selected ? 0 : -1
    }
    const output = group.closest('.pv-demo-block')?.querySelector('[data-choice-output]')
    if (output) output.textContent = `当前选择：${target.dataset.choiceLabel || target.textContent.trim()}`
  } else if (action === 'save-icon') {
    const saved = target.dataset.saved !== 'true'
    target.dataset.saved = String(saved)
    target.classList.toggle('is-saved', saved)
    target.textContent = saved ? '★' : '☆'
    target.setAttribute('aria-label', saved ? '取消保存' : '保存为我的可视化资产')
    showToast(saved ? '已保存为个人可视化资产' : '已取消保存', 'success')
  } else if (action === 'preview-nav') {
    event.preventDefault()
    for (const link of document.querySelectorAll('.pv-nav-link')) link.classList.toggle('is-active', link === target)
    showToast(`“${target.dataset.navLabel}”仅用于外壳预览`, 'info')
  }
}

function initializeTabKeyboard() {
  for (const group of document.querySelectorAll('[data-tabs]')) {
    const tabs = [...group.querySelectorAll('[role="tab"]')]
    if (!tabs.length) continue
    for (const [index, tab] of tabs.entries()) {
      tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1
      tab.addEventListener('keydown', (event) => {
        let nextIndex = null
        if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length
        else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length
        else if (event.key === 'Home') nextIndex = 0
        else if (event.key === 'End') nextIndex = tabs.length - 1
        if (nextIndex === null) return
        event.preventDefault()
        tabs[nextIndex].focus()
        tabs[nextIndex].click()
      })
    }
  }
}

function initializeChoiceGroups() {
  for (const group of document.querySelectorAll('[data-choice-group]')) {
    const choices = [...group.querySelectorAll('[role="radio"]')]
    for (const [index, choice] of choices.entries()) {
      choice.addEventListener('keydown', (event) => {
        let nextIndex = null
        if (event.key === 'ArrowRight' || event.key === 'ArrowDown') nextIndex = (index + 1) % choices.length
        else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') nextIndex = (index - 1 + choices.length) % choices.length
        else if (event.key === 'Home') nextIndex = 0
        else if (event.key === 'End') nextIndex = choices.length - 1
        if (nextIndex === null) return
        event.preventDefault()
        choices[nextIndex].focus()
        choices[nextIndex].click()
      })
    }
  }
}

function initializeParameterControls() {
  for (const control of document.querySelectorAll('[data-parameter-control]')) {
    const input = control.querySelector('[data-parameter-range]')
    const output = control.querySelector('[data-parameter-output]')
    if (!input || !output) continue
    const update = () => { output.value = `${input.value}%` }
    input.addEventListener('input', update)
    update()
  }
}

function initializeSearchFilter() {
  for (const input of document.querySelectorAll('[data-table-filter]')) {
    const table = document.getElementById(input.dataset.tableFilter)
    if (!table) continue
    const empty = document.querySelector(`[data-table-empty-for="${table.id}"]`)
    input.addEventListener('input', () => {
      const needle = input.value.trim().toLowerCase()
      let visible = 0
      for (const row of table.querySelectorAll('tbody tr')) {
        const match = row.textContent.toLowerCase().includes(needle)
        row.hidden = !match
        if (match) visible += 1
      }
      if (empty) empty.hidden = visible !== 0
      const count = document.querySelector('[data-table-count]')
      if (count) count.textContent = `共 ${visible} 项`
    })
  }
}

function initializeSidebarResize() {
  const handle = document.querySelector('[data-sidebar-resizer]')
  const shell = document.querySelector('[data-shell-layout]')
  if (!handle || !shell) return
  let dragging = false
  const move = (event) => {
    if (!dragging) return
    setSidebarWidth(event.clientX - shell.getBoundingClientRect().left)
  }
  const stop = () => {
    dragging = false
    document.body.style.cursor = ''
    window.removeEventListener('pointermove', move)
    window.removeEventListener('pointerup', stop)
  }
  handle.addEventListener('pointerdown', () => {
    dragging = true
    document.body.style.cursor = 'col-resize'
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', stop, { once: true })
  })
  handle.addEventListener('dblclick', () => {
    state.collapsed = false
    state.sidebarWidth = DEFAULT_PREFERENCES.sidebarWidth
    commitPreferences()
  })
  handle.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft') { event.preventDefault(); setSidebarWidth(state.sidebarWidth - 8) }
    if (event.key === 'ArrowRight') { event.preventDefault(); setSidebarWidth(state.sidebarWidth + 8) }
    if (event.key === 'Home') { event.preventDefault(); toggleSidebar() }
    if (event.key === 'End') { event.preventDefault(); state.collapsed = false; state.sidebarWidth = DEFAULT_PREFERENCES.sidebarWidth; commitPreferences() }
  })
}

function initializeWorkspacePanelResize() {
  const handle = document.querySelector('[data-panel-resizer]')
  const panel = document.querySelector('[data-workspace-panel]')
  if (!handle || !panel) return
  let dragging = false
  const move = (event) => {
    if (!dragging) return
    setAssistantPanelWidth(panel.getBoundingClientRect().right - event.clientX)
  }
  const stop = () => {
    dragging = false
    document.body.style.cursor = ''
    window.removeEventListener('pointermove', move)
    window.removeEventListener('pointerup', stop)
  }
  handle.addEventListener('pointerdown', () => {
    dragging = true
    document.body.style.cursor = 'col-resize'
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', stop, { once: true })
  })
  handle.addEventListener('dblclick', () => setAssistantPanelWidth(DEFAULT_PREFERENCES.assistantPanelWidth))
  handle.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft') { event.preventDefault(); setAssistantPanelWidth(state.assistantPanelWidth + 16) }
    if (event.key === 'ArrowRight') { event.preventDefault(); setAssistantPanelWidth(state.assistantPanelWidth - 16) }
    if (event.key === 'Home') { event.preventDefault(); setAssistantPanelWidth(320) }
    if (event.key === 'End') { event.preventDefault(); setAssistantPanelWidth(520) }
  })
}

function initializePreferenceControls() {
  for (const input of document.querySelectorAll('[data-font-scale]')) {
    input.addEventListener('input', () => setFontScale(input.value))
  }
  for (const input of document.querySelectorAll('[data-sidebar-width-input]')) {
    input.addEventListener('input', () => setSidebarWidth(input.value))
  }
  for (const input of document.querySelectorAll('[data-assistant-panel-width]')) {
    input.addEventListener('input', () => setAssistantPanelWidth(input.value))
  }
}

function initializeReasoningDemos() {
  const reducedMotion = typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  for (const root of document.querySelectorAll('[data-reasoning-demo]')) {
    const process = root.querySelector('[data-reasoning-process]')
    const summary = root.querySelector('[data-action="toggle-reasoning-process"]')
    const summaryText = root.querySelector('[data-process-summary]')
    const meta = root.querySelector('[data-process-meta]')
    const chevron = root.querySelector('[data-process-chevron]')
    const body = root.querySelector('[data-process-body]')
    const track = root.querySelector('[data-reasoning-track]')
    const ticker = root.querySelector('[data-reasoning-ticker]')
    const thinkingState = root.querySelector('[data-thinking-state]')
    const thinkingStep = root.querySelector('.pv-process__step--thinking')
    const answer = root.querySelector('[data-reasoning-answer]')
    const status = root.querySelector('[data-reasoning-status]')
    const statusDot = root.querySelector('[data-demo-status-dot]')
    if (!process || !summary || !body || !track || !ticker) continue

    let tickerTimer = null
    let scrollTimer = null
    let lineIndex = 2
    let started = false

    const createLine = (text) => {
      const line = document.createElement('span')
      line.className = 'pv-process__ticker-line'
      line.textContent = text
      return line
    }

    const setExpanded = (expanded) => {
      summary.setAttribute('aria-expanded', String(expanded))
      body.hidden = !expanded
      if (chevron) chevron.textContent = expanded ? '⌄' : '›'
    }

    const clearTimers = () => {
      if (tickerTimer !== null) window.clearInterval(tickerTimer)
      if (scrollTimer !== null) window.clearTimeout(scrollTimer)
      tickerTimer = null
      scrollTimer = null
    }

    const finish = () => {
      clearTimers()
      process.dataset.state = 'done'
      if (thinkingStep) thinkingStep.dataset.stepStatus = 'done'
      if (summaryText) summaryText.textContent = '过程 · 已完成'
      if (meta) meta.textContent = '2 个工具 + 思考'
      if (thinkingState) thinkingState.textContent = '思考已完成'
      if (status) status.textContent = '回答完成'
      if (statusDot) statusDot.dataset.state = 'done'
      if (answer) answer.hidden = false
      setExpanded(false)
    }

    const appendLine = (text) => {
      track.append(createLine(text))
      if (reducedMotion) {
        while (track.children.length > 2) track.firstElementChild?.remove()
        return
      }
      ticker.classList.add('is-scrolling')
      scrollTimer = window.setTimeout(() => {
        while (track.children.length > 2) track.firstElementChild?.remove()
        track.style.transition = 'none'
        ticker.classList.remove('is-scrolling')
        window.requestAnimationFrame(() => { track.style.transition = '' })
      }, 260)
    }

    const advance = () => {
      if (lineIndex >= REASONING_PREVIEW_LINES.length) {
        finish()
        return
      }
      appendLine(REASONING_PREVIEW_LINES[lineIndex])
      lineIndex += 1
    }

    const start = () => {
      clearTimers()
      started = true
      lineIndex = 2
      process.dataset.state = 'running'
      if (thinkingStep) thinkingStep.dataset.stepStatus = 'thinking'
      if (summaryText) summaryText.textContent = '过程 · 正在思考…'
      if (meta) meta.textContent = '2 个工具已完成'
      if (thinkingState) thinkingState.textContent = '正在思考…'
      if (status) status.textContent = '正在思考…'
      if (statusDot) statusDot.dataset.state = 'running'
      if (answer) answer.hidden = true
      ticker.classList.remove('is-scrolling')
      track.style.transition = ''
      track.replaceChildren(
        createLine(REASONING_PREVIEW_LINES[0]),
        createLine(REASONING_PREVIEW_LINES[1]),
      )
      setExpanded(true)
      tickerTimer = window.setInterval(advance, 900)
    }

    root.addEventListener('reasoning-replay', start)
    root.addEventListener('reasoning-toggle', () => {
      setExpanded(summary.getAttribute('aria-expanded') !== 'true')
    })

    if ('IntersectionObserver' in window) {
      const observer = new IntersectionObserver((entries) => {
        if (!started && entries.some((entry) => entry.isIntersecting)) {
          observer.disconnect()
          start()
        }
      }, { threshold: 0.35 })
      observer.observe(root)
    } else {
      start()
    }
  }
}

function renderFormulas() {
  for (const node of document.querySelectorAll('[data-katex]')) {
    try {
      katex.render(node.dataset.katex, node, {
        displayMode: node.dataset.display !== 'inline',
        throwOnError: false,
        strict: false,
        trust: false,
      })
    } catch {
      node.textContent = node.dataset.katex
      node.classList.add('pv-formula-fallback')
    }
  }
}

function initializeOverlayDismissal() {
  document.addEventListener('click', (event) => {
    const overlay = event.target.closest('.pv-overlay')
    if (overlay && event.target === overlay) closeOverlay(overlay)
    const backdrop = event.target.closest('[data-drawer-backdrop]')
    if (backdrop) {
      closeOverlay(document.getElementById(backdrop.dataset.drawerBackdrop))
      closeOverlay(backdrop)
    }
    const sidebarBackdrop = event.target.closest('[data-sidebar-backdrop]')
    if (sidebarBackdrop) setMobileSidebar(false)
    const workspaceBackdrop = event.target.closest('[data-workspace-backdrop]')
    if (workspaceBackdrop) closeWorkspacePanel()
    if (!event.target.closest('.pv-popover-wrap')) {
      for (const popover of document.querySelectorAll('.pv-popover')) popover.hidden = true
    }
    if (!event.target.closest('[data-account-menu-wrap]')) closeAccountMenu()
  })
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeAllOverlays()
  })
}

document.addEventListener('click', handleAction)
initializePreferenceControls()
initializeAgentInsets()
initializeTabKeyboard()
initializeChoiceGroups()
initializeParameterControls()
initializeReasoningDemos()
initializeSearchFilter()
initializeSidebarResize()
initializeWorkspacePanelResize()
initializeOverlayDismissal()
renderFormulas()
showView('home')
applyDesignState()
updateWorkspaceBackdrop()

const previewMain = document.querySelector('.pv-shell-main, .pv-page')
if (previewMain && typeof ResizeObserver === 'function') {
  new ResizeObserver(() => {
    positionToastRegion()
    updateWorkspaceBackdrop()
  }).observe(previewMain)
}
window.addEventListener('resize', () => {
  syncAgentInsets()
  positionToastRegion()
  updateWorkspaceBackdrop()
  syncSidebarToggle()
})
window.addEventListener('scroll', () => positionToastRegion(), { passive: true })

if (document.body.dataset.previewPage === 'components') {
  window.setTimeout(() => showToast('组件预览已就绪，所有控件均可交互', 'success'), 350)
}
