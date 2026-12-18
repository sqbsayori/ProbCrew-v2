/** 正式前端界面偏好：只影响当前浏览器的字号、字重、侧栏、助手工作栏宽度与思考过程显示。 */

export const UI_PREFERENCES_KEY = 'probc v2.ui.preferences.v1'

export const UI_PREFERENCE_DEFAULTS = Object.freeze({
  fontScale: 1,
  fontWeight: 400,
  sidebarWidth: 232,
  sidebarCollapsed: false,
  assistantPanelWidth: 400,
  showReasoning: false,
})

const LIMITS = Object.freeze({
  fontScale: [0.9, 1.2],
  sidebarWidth: [200, 320],
  assistantPanelWidth: [320, 900],
})

function clamp(value, minimum, maximum) {
  return Math.min(maximum, Math.max(minimum, value))
}

function numberInRange(value, fallback, [minimum, maximum]) {
  const number = Number(value)
  return Number.isFinite(number) ? clamp(number, minimum, maximum) : fallback
}

function normalize(value = {}) {
  return {
    fontScale: numberInRange(value.fontScale, UI_PREFERENCE_DEFAULTS.fontScale, LIMITS.fontScale),
    fontWeight: Number(value.fontWeight) === 500 ? 500 : 400,
    sidebarWidth: Math.round(numberInRange(value.sidebarWidth, UI_PREFERENCE_DEFAULTS.sidebarWidth, LIMITS.sidebarWidth)),
    sidebarCollapsed: Boolean(value.sidebarCollapsed),
    assistantPanelWidth: Math.round(numberInRange(
      value.assistantPanelWidth,
      UI_PREFERENCE_DEFAULTS.assistantPanelWidth,
      LIMITS.assistantPanelWidth,
    )),
    showReasoning: value.showReasoning === true,
  }
}

export function readUiPreferences() {
  try {
    return normalize(JSON.parse(localStorage.getItem(UI_PREFERENCES_KEY) || '{}'))
  } catch {
    return { ...UI_PREFERENCE_DEFAULTS }
  }
}

export function applyUiPreferences(value, root = document.documentElement) {
  const preferences = normalize(value)
  root.style.setProperty('--font-scale', String(preferences.fontScale))
  root.style.setProperty('--body-weight', String(preferences.fontWeight))
  root.style.setProperty('--layout-sidebar-width', `${preferences.sidebarWidth}px`)
  root.style.setProperty('--layout-assistant-panel-width', `${preferences.assistantPanelWidth}px`)
  root.dataset.sidebarCollapsed = String(preferences.sidebarCollapsed)
  return preferences
}

export function writeUiPreferences(value) {
  const preferences = normalize(value)
  try {
    localStorage.setItem(UI_PREFERENCES_KEY, JSON.stringify(preferences))
  } catch {
    /* 隐私模式下偏好只在当前页面生效。 */
  }
  return applyUiPreferences(preferences)
}

export function patchUiPreferences(current, patch) {
  return writeUiPreferences({ ...normalize(current), ...patch })
}

export function resetUiPreferences() {
  try {
    localStorage.removeItem(UI_PREFERENCES_KEY)
  } catch {
    /* noop */
  }
  return applyUiPreferences(UI_PREFERENCE_DEFAULTS)
}
