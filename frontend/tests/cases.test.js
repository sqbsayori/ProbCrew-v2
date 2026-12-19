import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

const read = (path) => readFile(new URL(`../../${path}`, import.meta.url), 'utf8')

test('formal cases page is routed, navigable and uses the full-height page mode', async () => {
  const [html, appCss, feature] = await Promise.all([
    read('frontend/index.html'),
    read('frontend/styles/app.css'),
    read('frontend/features/cases/feature.json'),
  ])
  assert.match(html, /import '\.\/features\/cases\/index\.js'/)
  assert.match(html, /\{ href: '#\/cases', label: '案例库', icon: 'cases' \}/)
  assert.match(html, /route\.path === '\/cases' \? 'cases'/)
  assert.match(html, /document\.documentElement\.dataset\.pageMode = pageMode/)
  assert.match(appCss, /html\[data-page-mode="cases"\][\s\S]*?overflow: hidden/)
  assert.match(appCss, /body\[data-page-mode="cases"\][\s\S]*?overflow: hidden/)
  assert.match(appCss, /data-page-mode="cases"[\s\S]*?overflow-y: auto/)
  assert.equal(JSON.parse(feature).route, 'cases')
})

test('case cards reuse the unified resource card component', async () => {
  const source = await read('frontend/features/cases/index.js')
  assert.match(source, /function caseCard[\s\S]*?return resourceCard\(\{/)
  assert.match(source, /title: item\.display_label/)
  assert.match(source, /knowledge: conceptLabels\(item, 2\)/)
  assert.match(source, /description: item\.hook_question/)
  assert.match(source, /button button--soft/)
  assert.match(source, /searchBar\(/)
  assert.match(source, /searchBar\(/)
  assert.match(source, /function catalogTabs/)
  assert.match(source, /page-action-tabs cases-tabs/)
  assert.match(source, /tab\('course', '课程案例'\)/)
  assert.match(source, /tab\('mine', '我的案例'\)/)
  assert.match(source, /route\.query\?\.tab === 'mine' \? 'mine' : 'course'/)
  assert.match(source, /text: '打开案例'/)
  assert.doesNotMatch(source, /case-card__status|STATUS_LABELS/)
  assert.doesNotMatch(source, /case-card__/)
  assert.doesNotMatch(source, /innerHTML/)
})

test('teacher case contains all seven approved interaction forms', async () => {
  const content = JSON.parse(await read('content/cases/case_bayes_screening.json'))
  assert.equal(content.title, '贝叶斯公式')
  assert.equal(content.display_label, '患病检测')
  assert.equal(content.hook_question, '检测阳性，就一定患病吗？')
  assert.deepEqual(content.steps.map((step) => step.title), ['理解分析', '条件模型', '知识公式', '回顾测验', '迁移拓展'])
  const types = new Set(content.steps.flatMap((step) => step.blocks.map((block) => block.type)))
  for (const type of ['prediction_choice', 'probability_tree', 'parameter_explorer', 'distribution_demo', 'step_check', 'misconception_feedback', 'formula_reveal']) {
    assert.ok(types.has(type), `missing ${type}`)
  }
})

test('case detail is single-column and assistant case artifacts deep-link to it', async () => {
  const [css, pages, source, artifact] = await Promise.all([
    read('frontend/features/cases/styles.css'),
    read('frontend/styles/pages.css'),
    read('frontend/features/cases/index.js'),
    read('frontend/components/assistant-artifact.js'),
  ])
  assert.match(source, /case-detail page-shell/)
  assert.match(pages, /\.page-shell \{[\s\S]*?width: min\(var\(--layout-content-max\), calc\(100% - var\(--layout-page-gutter\) \* 2\)\)/)
  assert.match(css, /\.cases-page,\s*\.case-detail \{\s*min-width: 0;/)
  assert.match(css, /\.cases-head__copy p,\s*\.case-detail-head__copy p \{ margin-top: var\(--space-2\); \}/)
  assert.doesNotMatch(css, /case-detail[\s\S]{0,200}grid-template-columns: repeat\(2/)
  assert.match(artifact, /#\/cases\?case=\$\{encodeURIComponent\(payload\.case_id\)\}/)
})

test('case uses browse state, sequential locks, URL section and preserves scroll', async () => {
  const source = await read('frontend/features/cases/index.js')
  assert.match(source, /isKnowledgeStep\(\) \? evidenceSection\(\) : null/)
  assert.match(source, /if \(currentStep\(\)\?\.step_id === 'knowledge'\) await loadEvidence\(\)/)
  assert.match(source, /function stepUnlocked/)
  assert.match(source, /browse-state/)
  assert.match(source, /clearTimeout\(interactionTimer\)/)
  assert.match(source, /state\.correctCheckpoints = new Set\(\)/)
  assert.match(source, /state\.checkFeedback = new Map\(\)/)
  assert.doesNotMatch(source, /测验记录会保留/)
  assert.match(source, /updateSectionUrl/)
  assert.match(source, /text: atEnd \? '返回案例库' : '下一步'/)
  assert.doesNotMatch(source, /案例已完成|完成案例|STATUS_LABELS|completed_step_ids/)
  assert.match(source, /function drawDetail\(\{ preserveScroll = true \} = \{\}\)/)
  assert.doesNotMatch(source, /async function goToStep[\s\S]{0,900}scrollTo\(\{ top: 0/)
  assert.doesNotMatch(source, /completionCard/)
})

test('case learning records are explicitly separate from journey state', async () => {
  const source = await read('backend/app/learning/cases.py')
  assert.match(source, /student_case_progress/)
  assert.match(source, /student_case_attempt/)
  assert.match(source, /visited_step_ids/)
  assert.match(source, /reset_browse_state/)
  assert.doesNotMatch(source, /journey_stage|journey_plan/)
})
