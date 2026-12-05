/** 个人主页：只展示账号身份与确定性学习概览，设置保持独立。 */
import { el, mount, qs } from '../../core/dom.js'
import { get } from '../../core/api.js'
import { user, token } from '../../core/auth.js'
import { register } from '../../core/router.js'
import { card, emptyState, notice, skeleton, statusBadge } from '../../components/index.js'

if (!document.querySelector('link[data-profile-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/profile/styles.css',
    dataset: { profileStyle: 'true' },
  }))
}

let profileSeq = 0

const KC_LABELS = {
  kc_bayes: '贝叶斯公式',
  kc_conditional_prob: '条件概率',
  kc_random_variable: '随机变量',
  kc_expectation: '数学期望',
}

function topicLabel(topic) {
  return KC_LABELS[topic] || String(topic || '未标注知识点').replace(/^kc_/, '').replaceAll('_', ' ')
}

function metric(label, value, hint) {
  return el('article', { class: 'profile-metric' }, [
    el('span', { class: 'profile-metric__label', text: label }),
    el('strong', { class: 'profile-metric__value', text: value }),
    hint ? el('span', { class: 'profile-metric__hint', text: hint }) : null,
  ].filter(Boolean))
}

function learningSummary(progress) {
  const topics = Array.isArray(progress?.topics) ? progress.topics : []
  const attempts = topics.reduce((sum, item) => sum + (Number(item.attempts) || 0), 0)
  const correct = topics.reduce((sum, item) => sum + (Number(item.correct) || 0), 0)
  const practiced = topics.filter((item) => Number(item.attempts) > 0).length
  const accuracy = attempts ? `${Math.round((correct / attempts) * 100)}%` : '—'
  return el('div', { class: 'profile-summary' }, [
    metric('累计作答', String(progress?.total_attempts ?? attempts), '按提交记录统计'),
    metric('已练习知识点', String(practiced), `共 ${topics.length} 个记录节点`),
    metric('当前正确率', accuracy, '按知识点作答聚合'),
  ])
}

function topicCards(progress) {
  const topics = Array.isArray(progress?.topics) ? progress.topics : []
  if (!topics.length) return emptyState({ title: '还没有学习记录', hint: '完成一次练习后，这里会显示知识点概览。' })
  return el('div', { class: 'profile-topic-grid' }, topics.map((topic) => {
    const rate = topic.accuracy === null || topic.accuracy === undefined
      ? '未作答'
      : `正确率 ${Math.round(topic.accuracy * 100)}%`
    const tone = topic.accuracy === null || topic.accuracy === undefined
      ? 'muted'
      : topic.accuracy >= 0.8 ? 'success' : topic.accuracy < 0.6 ? 'warn' : 'info'
    return card({
      title: topicLabel(topic.topic),
      badges: [statusBadge({ label: rate, tone })],
      description: `累计作答 ${topic.attempts ?? 0} 次 · 答对 ${topic.correct ?? 0} 次`,
    })
  }))
}

function profilePage(progress) {
  const current = user()
  const displayName = current?.display_name || current?.username || '课程用户'
  const roleLabel = current?.role === 'admin' ? '管理员' : '学生'
  const weak = progress?.weak
  return el('section', { class: 'page profile-page', dataset: { block: 'profile' } }, [
    el('header', { class: 'profile-hero' }, [
      el('span', { class: 'profile-avatar', 'aria-hidden': 'true', text: displayName.slice(0, 1) }),
      el('div', { class: 'profile-hero__copy' }, [
        el('span', { class: 'profile-eyebrow', text: '个人主页' }),
        el('h1', { text: displayName }),
        el('p', { text: '账号信息与学习概览保持独立；模型、数据和可视化偏好进入设置。' }),
      ]),
      statusBadge({ label: roleLabel, tone: current?.role === 'admin' ? 'info' : 'muted' }),
    ]),
    card({
      title: '账号信息',
      badges: [statusBadge({ label: roleLabel, tone: 'muted' })],
      body: el('dl', { class: 'profile-account' }, [
        el('div', {}, [el('dt', { text: '显示名称' }), el('dd', { text: displayName })]),
        el('div', {}, [el('dt', { text: '登录账号' }), el('dd', { text: current?.username || '账号信息暂不可用' })]),
        el('div', {}, [el('dt', { text: '账号角色' }), el('dd', { text: roleLabel })]),
      ]),
    }),
    card({
      title: '学习概览',
      description: '只展示服务端可复算的学习记录，不使用猜测或模型推断。',
      body: learningSummary(progress),
    }),
    weak?.available
      ? notice({ message: weak.note || '存在待复习知识点。', tone: 'warn' })
      : null,
    card({ title: '知识点记录', description: '按当前学习进度展示。', body: topicCards(progress) }),
  ].filter(Boolean))
}

export async function renderProfile() {
  const main = qs('#app-main')
  if (!main) return
  const seq = ++profileSeq
  if (!token()) {
    mount(main, el('section', { class: 'page profile-page' }, [notice({ message: '请先登录后查看个人主页。', tone: 'warn' })]))
    return
  }
  mount(main, el('section', { class: 'page profile-page' }, [skeleton({ lines: 6 })]))
  try {
    const progress = await get('/api/me/progress')
    if (seq !== profileSeq) return
    mount(main, profilePage(progress))
  } catch (error) {
    if (seq !== profileSeq) return
    mount(main, el('section', { class: 'page profile-page' }, [
      profilePage({ topics: [], total_attempts: 0, weak: { available: false } }),
      notice({ message: `学习概览暂不可用：${error?.message || '未知错误'}`, tone: 'danger' }),
    ]))
  }
}

register('#/profile', renderProfile)
