/** 课程证据卡与混合数学渲染（知识页/学习助手共用）。 */
import { el, txt } from '../core/dom.js'
import { get } from '../core/api.js'
import katex from '../vendor/katex/katex.mjs'

if (!document.querySelector('link[data-katex-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet', href: '/vendor/katex/katex.min.css', dataset: { katexStyle: 'true' },
  }))
}

export function evidenceCard(hit, { collapsed = false, compact = false } = {}) {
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
  const sourceMeta = compact
    ? null
    : `${hit?.license || '许可未知'} · ${hit?.source_path || hit?.source_rev || '路径未知'}`
  return el('details', { class: 'evidence-card', open: !collapsed }, [
    el('summary', { class: 'evidence-card__summary' }, [
      el('div', { class: 'evidence-card__head' }, [
        el('strong', { text: hit?.title || (compact ? '课程证据' : hit?.cite_id) || '课程证据' }),
        compact ? null : el('span', { class: 'evidence-card__kind', text: kind }),
      ].filter(Boolean)),
      el('span', {
        class: 'evidence-card__summary-meta',
        text: [compact ? null : hit?.cite_id || '—', printedPages, path || '—'].filter(Boolean).join(' · '),
      }),
      el('span', { class: 'evidence-card__toggle', text: '原文与详情' }),
    ]),
    el('div', { class: 'evidence-card__details' }, [
      el('p', {
        class: 'evidence-card__meta',
        text: [compact ? null : hit?.cite_id || '—', printedPages, pdfPages, path || '—'].filter(Boolean).join(' · '),
      }),
      el('div', { class: 'evidence-card__body' }, [renderMixedMath(hit?.excerpt || hit?.snippet || '证据正文暂不可用')]),
      el('p', { class: 'evidence-card__source' }, [
        source,
        source && sourceMeta ? ' · ' : null,
        sourceMeta,
      ].filter(Boolean)),
    ]),
  ])
}

export function renderMixedMath(value) {
  const wrapper = el('div', { class: 'mixed-math' })
  const lines = String(value || '').replace(/\r\n?/g, '\n').split('\n')
  let paragraph = []

  const flushParagraph = () => {
    if (!paragraph.length) return
    wrapper.append(el('div', { class: 'mixed-math__paragraph' }, [renderMathFragment(paragraph.join('\n'))]))
    paragraph = []
  }

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]
    if (!line.trim()) {
      flushParagraph()
      continue
    }
    const fence = line.match(/^\s*```([\w-]*)\s*$/)
    if (fence) {
      flushParagraph()
      const code = []
      index += 1
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) {
        code.push(lines[index])
        index += 1
      }
      wrapper.append(el('pre', { class: 'mixed-math__code' }, [el('code', { text: code.join('\n') })]))
      continue
    }
    const heading = line.match(/^\s*(#{1,6})\s+(.+)$/)
    if (heading) {
      flushParagraph()
      const level = Math.min(6, heading[1].length)
      wrapper.append(el(`h${level}`, { class: 'mixed-math__heading' }, [renderMathFragment(heading[2])]))
      continue
    }
    const quote = line.match(/^\s*>\s?(.*)$/)
    if (quote) {
      flushParagraph()
      const quoteLines = [quote[1]]
      while (index + 1 < lines.length && /^\s*>\s?/.test(lines[index + 1])) {
        index += 1
        quoteLines.push(lines[index].replace(/^\s*>\s?/, ''))
      }
      wrapper.append(el('blockquote', { class: 'mixed-math__quote' }, [renderMathFragment(quoteLines.join('\n'))]))
      continue
    }
    const unordered = line.match(/^\s*[-*+]\s+(.+)$/)
    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/)
    if (unordered || ordered) {
      flushParagraph()
      const orderedList = Boolean(ordered)
      const items = []
      while (index < lines.length) {
        const match = orderedList
          ? lines[index].match(/^\s*\d+[.)]\s+(.+)$/)
          : lines[index].match(/^\s*[-*+]\s+(.+)$/)
        if (!match) break
        items.push(el('li', {}, [renderMathFragment(match[1])]))
        index += 1
      }
      index -= 1
      wrapper.append(el(orderedList ? 'ol' : 'ul', { class: 'mixed-math__list' }, items))
      continue
    }
    const rows = []
    let cursor = index
    while (cursor < lines.length && isTableLine(lines[cursor])) {
      rows.push(lines[cursor])
      cursor += 1
    }
    if (rows.length >= 2 && isTableRows(rows)) {
      flushParagraph()
      wrapper.append(renderMarkdownTable(rows))
      index = cursor - 1
    } else {
      paragraph.push(line)
    }
  }
  flushParagraph()
  return wrapper
}

function appendFormattedText(wrapper, value) {
  const source = String(value || '')
  const pattern = /(\*\*[^*\n]+\*\*|`[^`\n]+`)/g
  let cursor = 0
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) wrapper.append(txt(source.slice(cursor, match.index)))
    const token = match[0]
    if (token.startsWith('**')) wrapper.append(el('strong', { text: token.slice(2, -2) }))
    else wrapper.append(el('code', { class: 'mixed-math__inline-code', text: token.slice(1, -1) }))
    cursor = match.index + token.length
  }
  if (cursor < source.length) wrapper.append(txt(source.slice(cursor)))
}

function renderMathFragment(value) {
  const wrapper = el('span', { class: 'mixed-math__text' })
  const source = String(value || '')
  const pattern = /(\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$[^$\n]+?\$)/g
  let cursor = 0
  for (const match of source.matchAll(pattern)) {
    if (match.index > cursor) appendFormattedText(wrapper, source.slice(cursor, match.index))
    const token = match[0]
    let display = false
    let latex = ''
    if (token.startsWith('$$')) {
      display = true
      latex = token.slice(2, -2)
    } else if (token.startsWith('\\[')) {
      display = true
      latex = token.slice(2, -2)
    } else if (token.startsWith('\\(')) {
      latex = token.slice(2, -2)
    } else {
      latex = token.slice(1, -1)
    }
    wrapper.append(renderMathSafe(latex, display))
    cursor = match.index + token.length
  }
  if (cursor < source.length) appendFormattedText(wrapper, source.slice(cursor))
  return wrapper
}
function isTableLine(line) {
  const trimmed = String(line || '').trim()
  return trimmed.startsWith('|') || trimmed.startsWith('\\|')
}

function splitTableRow(line) {
  const normalized = String(line || '').trim()
    .replaceAll('\\|', '|')
    .replace(/\\+$/, '')
    .replace(/^\|/, '')
    .replace(/\|$/, '')
  return normalized.split('|').map((cell) => cell.trim())
}

function isSeparatorRow(line) {
  const cells = splitTableRow(line)
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell))
}

function isTableRows(rows) {
  if (!isSeparatorRow(rows[1])) return false
  const width = splitTableRow(rows[0]).length
  return width > 0 && rows.slice(2).every((row) => splitTableRow(row).length > 0)
}

function renderMarkdownTable(rows) {
  const header = splitTableRow(rows[0])
  const body = rows.slice(2).map(splitTableRow)
  const width = header.length
  const normalizeCells = (cells) => Array.from({ length: width }, (_, index) => cells[index] || '')
  return el('div', { class: 'rich-table-wrap', role: 'region', 'aria-label': '课程表格，可横向滚动', tabindex: '0' }, [
    el('table', { class: 'rich-table' }, [
      el('thead', {}, [
        el('tr', {}, normalizeCells(header).map((cell) => el('th', { scope: 'col' }, [renderTableCell(cell)]))),
      ]),
      el('tbody', {}, body.map((row) => el('tr', {}, normalizeCells(row).map((cell) => el('td', {}, [renderTableCell(cell)]))))),
    ]),
  ])
}

function renderTableCell(value) {
  const source = String(value || '')
  // 行内代码、加粗或任意数学分隔符（$…$ / \(...\) / \[...\]）都交给行内富文本渲染；
  // 否则纯 ID 里的下划线（如 prob_classical_dice_002）会被误当成数学下标，反引号也会被当成引号。
  if (/`|\*\*|\$|\\\(|\\\[/.test(source)) return renderMathFragment(source)
  const compact = source.replace(/\s+/g, ' ').trim()
  if (compact && !/[\u3400-\u4dbf\u4e00-\u9fff]/.test(compact) && /[=^\\]|\\frac|\\sum|\\int|\\sqrt|\\text/.test(compact)) {
    return renderMathSafe(compact, false)
  }
  return txt(source)
}

function renderMathSafe(latex, displayMode) {
  const original = String(latex || '')
  let normalized = original
    .replace(/\\_\{/g, '_{')
    .replace(/\\sum_\{j=1\}\^\{\*\}/g, '\\sum_{j=1}^{n}')
    .replace(/\\begin\{tabular\}/g, '\\begin{array}')
    .replace(/\\end\{tabular\}/g, '\\end{array}')
    .replace(/\\makebox\{([^{}]*)\}/g, '\\text{$1}')
    .replace(/\\(?:B)(?![A-Za-z])/g, 'B')
    .replace(/(\\lambda\^\{k\})\s*\^\{-k\}/g, '$1 e^{-k}')
    .replace(/(\\lambda\^\{k\})\s*\^\{-\\lambda\}/g, '$1 e^{-\\lambda}')
  normalized = normalized.replace(/(\\int_(?:\{[^{}]*\}|[^\s^{}]+)\^(?:\{[^{}]*\}|[^\s^{}]+))\s*\^\{/g, '$1 e^{')
  const target = el('span', { class: displayMode ? 'math-display' : 'math-inline' })
  if (normalized !== original) {
    target.dataset.mathNormalized = 'true'
    target.title = 'OCR 公式已按已知模式修正显示'
  }
  try {
    katex.render(normalized, target, { throwOnError: true, strict: 'ignore', displayMode })
  } catch {
    const fallback = el('code', { class: displayMode ? 'math-fallback math-display' : 'math-fallback', text: original })
    fallback.title = 'OCR 公式无法解析，已显示原始 LaTeX'
    return fallback
  }
  return target
}
