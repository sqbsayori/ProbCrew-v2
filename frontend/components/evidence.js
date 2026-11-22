/** 课程证据卡与混合数学渲染（知识页/学习助手共用）。 */
import { el, txt } from '../core/dom.js'
import { get } from '../core/api.js'
import katex from '../vendor/katex/katex.mjs'

if (!document.querySelector('link[data-katex-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet', href: '/vendor/katex/katex.min.css', dataset: { katexStyle: 'true' },
  }))
}

export function evidenceCard(hit, { collapsed = false } = {}) {
  const kind = { note: '笔记', exercise: '习题', document: '本地资料' }[hit?.source_kind] || '课程资料'
  const source = typeof hit?.source_url === 'string' && hit.source_url
    ? el('a', { href: hit.source_url, target: '_blank', rel: 'noopener noreferrer', text: '查看原始来源' })
    : hit?.open_url ? el('button', {
      class: 'button', type: 'button', text: '打开课程原文',
      onclick: async (event) => {
        const button = event.currentTarget
        button.disabled = true
        try {
          const response = await get(hit.open_url, { raw: true })
          const url = URL.createObjectURL(await response.blob())
          const link = el('a', { href: url, download: hit?.title || '课程资料' })
          link.click()
          setTimeout(() => URL.revokeObjectURL(url), 30_000)
        } finally {
          button.disabled = false
        }
      },
    }) : null
  const path = Array.isArray(hit?.heading_path) && hit.heading_path.length ? hit.heading_path.join(' / ') : hit?.section
  const printedPages = hit?.page_start
    ? `教材第 ${hit.page_start}${hit.page_end && hit.page_end !== hit.page_start ? `–${hit.page_end}` : ''} 页`
    : null
  const pdfPages = hit?.pdf_page_start && hit.pdf_page_start !== hit.page_start
    ? `PDF 第 ${hit.pdf_page_start}${hit.pdf_page_end && hit.pdf_page_end !== hit.pdf_page_start ? `–${hit.pdf_page_end}` : ''} 页`
    : null
  return el('details', { class: 'evidence-card', open: !collapsed }, [
    el('summary', { class: 'evidence-card__summary' }, [
      el('div', { class: 'evidence-card__head' }, [
        el('strong', { text: hit?.title || hit?.cite_id || '课程证据' }),
        el('span', { class: 'evidence-card__kind', text: kind }),
      ]),
      el('span', {
        class: 'evidence-card__summary-meta',
        text: [hit?.cite_id || '—', printedPages, path || '—'].filter(Boolean).join(' · '),
      }),
      el('span', { class: 'evidence-card__toggle', text: '原文与详情' }),
    ]),
    el('div', { class: 'evidence-card__details' }, [
      el('p', { class: 'evidence-card__meta', text: [hit?.cite_id || '—', printedPages, pdfPages, path || '—'].filter(Boolean).join(' · ') }),
      el('div', { class: 'evidence-card__body' }, [renderMixedMath(hit?.excerpt || hit?.snippet || '证据正文暂不可用')]),
      el('p', { class: 'evidence-card__source' }, [
        source,
        source ? ' · ' : null,
        `${hit?.license || '许可未知'} · ${hit?.source_path || hit?.source_rev || '路径未知'}`,
      ].filter(Boolean)),
    ]),
  ])
}

export function renderMixedMath(value) {
  const wrapper = el('div', { class: 'mixed-math' })
  const source = String(value || '')
  const pattern = /(\$\$[\s\S]*?\$\$|\$[^$\n]+?\$)/g
  let cursor = 0
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) wrapper.append(txt(source.slice(cursor, match.index)))
    const token = match[0]
    const display = token.startsWith('$$')
    const latex = token.slice(display ? 2 : 1, display ? -2 : -1)
    wrapper.append(renderMathSafe(latex, display))
    cursor = match.index + token.length
  }
  if (cursor < source.length) wrapper.append(txt(source.slice(cursor)))
  return wrapper
}

function renderMathSafe(latex, displayMode) {
  const normalized = String(latex || '')
    .replace(/\\_\{/g, '_{')
    .replace(/\\sum_\{j=1\}\^\{\*\}/g, '\\sum_{j=1}^{n}')
  const target = el(displayMode ? 'div' : 'span', { class: displayMode ? 'math-display' : 'math-inline' })
  try {
    katex.render(normalized, target, { throwOnError: true, strict: 'ignore', displayMode })
  } catch {
    const fallback = el(displayMode ? 'pre' : 'code', { class: 'math-fallback', text: normalized })
    fallback.title = 'OCR 公式无法解析，已显示原始 LaTeX'
    return fallback
  }
  return target
}
