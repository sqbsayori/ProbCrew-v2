import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, '..')

async function read(path) {
  return readFile(join(root, path), 'utf8')
}

test('formal shell loads KaTeX once and exposes the account/profile flow', async () => {
  const html = await read('index.html')
  assert.match(html, /vendor\/katex\/katex\.min\.css[^>]*data-katex-style="true"/)
  assert.match(html, /id="app-toast-region"/)
  assert.match(html, /href="#\/profile">个人主页/)
  assert.match(html, /href="#\/settings">设置/)
  assert.match(html, /features\/profile\/index\.js/)
  assert.doesNotMatch(html, /href="[^"]*preview\//)
})

test('formal UI preferences are isolated from preview preferences', async () => {
  const ui = await read('core/ui-preferences.js')
  const preview = await read('preview/preview.js')
  assert.match(ui, /probc v2\.ui\.preferences\.v1/)
  assert.match(preview, /probc v2\.preview\.preferences\.v1/)
  assert.match(ui, /sidebarWidth: \[200, 320\]/)
  assert.match(ui, /assistantPanelWidth: \[320, 900\]/)
})

test('shared component and responsive rules cover the approved card system', async () => {
  const components = await read('components/index.js')
  const css = await read('styles/components.css')
  const app = await read('styles/app.css')
  const tokens = await read('styles/tokens.css')
  assert.match(components, /badges = \[\]/)
  assert.match(components, /description = ''/)
  assert.match(components, /class: `notice notice--\$\{tone\}`/)
  assert.match(components, /function resourceCard/)
  assert.match(components, /function formField/)
  assert.match(components, /function searchBar/)
  assert.match(components, /function parameterControl/)
  assert.match(components, /function choiceGroup/)
  assert.match(components, /function feedbackPanel/)
  assert.match(components, /function formulaSurface/)
  assert.match(components, /function stepProgress/)
  assert.match(components, /function miniBarChart/)
  assert.match(components, /function probabilityTree/)
  assert.match(components, /table-wrap/)
  assert.match(css, /\.card__badges/)
  assert.match(css, /\.card__actions/)
  assert.match(css, /border-left-width: 1px/)
  assert.match(css, /\.table-wrap/)
  assert.match(css, /\.katex-display/)
  assert.match(css, /\.ui-resource-card \{/)
  assert.match(css, /\.ui-choice\[aria-checked="true"\]/)
  assert.match(css, /\.ui-feedback--danger/)
  assert.match(css, /\.ui-step-progress \{/)
  assert.match(app, /@media \(max-width: 900px\)/)
  assert.match(tokens, /--layout-assistant-panel-width/)
})

test('model settings exposes an optional context window', async () => {
  const settings = await read('features/settings/index.js')
  assert.match(settings, /settings-context-window/)
  assert.match(settings, /context_window/)
  assert.match(settings, /1048576/)
})
test('profile page stays independent from settings', async () => {
  const profile = await read('features/profile/index.js')
  assert.match(profile, /register\('#\/profile'/)
  assert.match(profile, /\/api\/me\/progress/)
  assert.doesNotMatch(profile, /模型端点|修改密码|设置页/)
})

test('rich table cells render inline math delimiters and keep identifier underscores literal', async () => {
  const evidence = await read('components/evidence.js')
  const fn = evidence.slice(evidence.indexOf('function renderTableCell'))
  assert.match(fn, /function renderTableCell\(value\) \{/)
  assert.ok(fn.includes('return renderMathFragment(source)'), 'table cell must route inline code/math through rich inline renderer')
  assert.ok(fn.includes('\\(') && fn.includes('\\['), 'table cell must recognise \\(...\\) and \\[...\\] delimiters')
  assert.ok(!fn.includes('[=^_\\\\{}]'), 'plain identifier cells with underscores must not be routed to KaTeX as math')
})

test('evidence artifacts stay internal behind a citation link while resource cards remain visible', async () => {
  const conversation = await read('features/assistant/conversation.js')
  const index = await read('features/assistant/index.js')
  const css = await read('features/assistant/styles.css')
  assert.match(conversation, /function visibleArtifacts/)
  assert.match(conversation, /artifact\?\.artifact_kind !== 'evidence'/)
  assert.match(conversation, /查看引用证据（\$\{count\} 条）/)
  assert.match(conversation, /evidenceLink\(state\.artifacts, onOpenEvidence\)/)
  assert.match(conversation, /evidenceLink\(turn\.artifacts, onOpenEvidence\)/)
  assert.match(index, /const openEvidence = \(artifact, evidenceArtifacts = null\)/)
  assert.match(index, /for \(const item of list\)/)
  assert.match(css, /\.assistant__evidence-link/)
})

