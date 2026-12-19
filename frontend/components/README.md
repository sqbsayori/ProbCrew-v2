# `frontend/components/` —— 复用 UI（域四直接用，不要改）

## 这一版有什么

`index.js` 是**唯一入口**（ESM，免构建，直接 `import`）：

| 工厂 | 作用 | 关键参数 |
|---|---|---|
| `card()` | 统一卡片：标题左上、状态右上、说明缩进、操作左下 | `{ title, badges, description, body, actions, footer }` |
| `table()` | 表格；外层自动提供局部横向滚动，**`rows` 为空时自动渲染空态** | `{ columns, rows, empty, caption }`，`columns[].render(row)` 可自定义单元格 |
| `emptyState()` | 空态 | `{ title, hint }` |
| `skeleton()` | 加载骨架 | `{ lines }` |
| `notice()` | 提示条（也用于 **F17/F18 的显式降级话术**） | `{ message, tone }`，`tone ∈ info/success/warn/danger` |
| `statusBadge()` | 适合卡片右上角的短状态胶囊 | `{ label, tone }`，`tone ∈ info/success/warn/danger/muted` |
| `resourceCard()` | 统一案例/可视化资源卡：标题左上、知识点右上、灰色简述、操作左下 | `{ title, knowledge, description, actions, dataset }` |
| `formField()` | 统一字段标签、控件和辅助说明 | `{ label, control, hint }` |
| `searchBar()` | 统一检索输入框和主操作按钮 | `{ input, action, onSubmit, className }` |
| `parameterControl()` | 统一参数滑块与实时数值输出 | `{ label, value, min, max, step, hint, format, onInput }` |
| `choiceGroup()` | 单选组；radio 语义，支持方向键、Home、End | `{ label, options, value, states, disabled, onChange }` |
| `feedbackPanel()` | 统一正确、警告、错误反馈；不渲染左侧符号 | `{ title, message, tone, role }` |
| `formulaSurface()` | 统一公式表面；标题为加粗大字，正文可横向滚动 | `{ title, content, note, actions, hidden }` |
| `stepProgress()` | 统一步骤进度与锁定状态 | `{ label, steps, currentIndex, visitedIds, canJump, onSelect }` |
| `miniBarChart()` | 迷你分布图：柱形、基线和均值标记 | `{ title, meta, values, mean, meanLabel, ariaLabel, format }` |
| `probabilityTree()` | 统一概率树：根节点、连接线和分支节点 | `{ ariaLabel, root, branches }` |
| `chart()` | ★ **占位**：渲染实现属后续工作包 | `{ title }` |
| `evidenceCard()` | 课程证据卡：来源、页码/标题路径、混合公式与受控原文入口 | `hit` · `{ collapsed, compact }`；`compact` 隐藏引用 ID、内部路径等助手不需要展示的技术信息 |
| `assistantArtifactList()` | 学习助手内嵌产物列表：evidence / case / visualization / table；只消费契约字段，不执行 HTML 或脚本 | `AssistantArtifact[]` · `{ onOpenEvidence?, onOpenArtifact? }` |
| `assistantArtifactCard()` | 单张学习助手内嵌产物卡 | `AssistantArtifact` · 同上 |
| `agentMessage()` | 学习助手消息气泡：用户右对齐、助手左对齐 | `{ role, meta, children, streaming }` |
| `agentToolTrace()` | 统一执行过程：按「规划 → 工具调用 → 重规划 → 后续工具 → 最终回答」分阶段；重规划展示原因与调整，思考步骤归属最终回答并在运行中显示 2 行滚动 ticker，结束后自动折叠 | `{ trace, plan, plans, running, streaming, failed, reasoning, open, reasoningOpen, showReasoning, onToggle, onReasoningToggle, renderReasoning }` |
| `createCaseRuntime()` | 可嵌入的完整五步案例运行时；复用案例浏览状态、检查题和重置接口 | `{ host, caseId, onComplete }` |
| `createVisualizationRuntime()` | 可嵌入的可编辑可视化运行时；支持参数、图表、公式和另存 | `{ host, asset, spec, catalog }` |
| `renderMixedMath()` | 安全渲染段落、标题、列表、引用、表格、代码及 `$...$` / `$$...$$` / `\\(...\\)` / `\\[...\\]` 公式；失败时显示原始 LaTeX | `string` |
| `renderAnswerResult()` | 最终回答、步骤、引用优先；完整 SSE 技术过程默认折叠 | `answer` · `{ renderFrame?, processTitle?, showError? }` |
| `absorbAnswerFrame()` | 把 SSE 帧累积为最终回答、步骤、引用与验证状态 | `answer` · `frame`；供自行管理帧列表的页面复用 |
| `visualizationChart()` | 确定性概率 SVG 渲染器；四类白名单、点击取值、多序列与键盘选择 | `spec` · `{ selectedView?, onSelect? }` |
| `visualizationReadoutSummary()` | 可视化的简短读数摘要 | `spec` |

`COMPONENTS` 导出这份清单本身（便于检索"这一版有什么"）。

## 怎么用（域四搭"用法与第一页"时）

```js
import { card, table, notice } from '../components/index.js'

main.append(
  notice({ message: '检索增强暂不可用，已降级为关键词匹配', tone: 'warn' }),
  card({
    title: '题目列表',
    body: table({
      columns: [
        { key: 'stem', label: '题干' },
        { key: 'kc', label: '知识点' },
        {
          key: 'difficulty',
          label: '难度',
          render: (row) => `${row.difficulty}/5`,
        },
      ],
      // ★ 假数据就用 contracts/*.schema.json 的 examples（docs/04 §4）
      rows: [{ stem: '贝叶斯公式的适用条件？', kc: 'kc_bayes', difficulty: 3 }],
      empty: '还没有题目',
    }),
  }),
)
```

## 两条不要踩的线

1. **不要改这里的实现** —— `frontend/components/**` 的写作用域是**架构与集成**（`docs/05 §3`）。
   需要新组件或改接口 ⇒ 找本域（走 `docs/05 §3` 规则 1 的记账）。
2. **不要在这里或你的页面里硬编码色值** —— 颜色/圆角/阴影只能来自 `styles/tokens.css`（**R-D**）；
   页面自有样式写进你自己的 `features/<x>/styles.css`；页面统一使用 `styles/pages.css` 的 `.page-shell`。

## 组装纪律

- 只用 `core/dom.js` 的 `el` / `text` 组装，**不要 `innerHTML`**（**R-E**：XSS 的唯一防线）。
- `components/` 不得 `import features/`；`features/` 之间也不得互相 import（只能经 `core/bus.js`）。
