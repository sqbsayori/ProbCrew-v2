# 修改记录

## 2026-12-07 19:32:17 +08:00 · 案例重置语义修正

- 修改位置：`backend/app/learning/cases.py`、`frontend/features/cases/index.js`、`contracts/case.schema.json`、`backend/tests/test_cases.py`、`frontend/tests/cases.test.js`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`
- 修改原因：原“重置浏览”只清除浏览状态，检查题最新作答仍被恢复，导致选项、反馈和步骤完成状态在重置后继续保留。
- 修改内容：重置接口同时删除该案例的检查尝试；前端重置时取消待执行的交互保存，等待在途浏览写入结束并阻止重置期间的新写入，同时清空选项、反馈、步骤完成依据和证据状态；同步更新契约、接口说明、阶段文档和测试。

## 2026-12-07 20:15:01 +08:00 · 新增统一组件预览候选

- 修改位置：`frontend/preview/components.html`、`frontend/preview/preview.js`、`frontend/preview/styles/preview.css`、`frontend/preview/README.md`、`frontend/tests/preview-static.test.js`
- 修改原因：案例、可视化、证据和学习助手存在多套相似的卡片、徽章、选项、反馈、字段、公式和数据展示样式，需要先在预览页统一视觉口径。
- 修改内容：新增 `ui-*` 候选组件，包括资源卡、状态徽章、字段与参数、反馈面板、公式表面、单选组、步骤进度、迷你分布图和概率树；增加单选键盘交互、参数滑块输出和静态测试。本轮只修改预览页，不迁移正式系统。

## 2026-12-07 20:46:18 +08:00 · 统一组件预览视觉修订

- 修改位置：`frontend/preview/components.html`、`frontend/preview/styles/preview.css`、`frontend/preview/README.md`、`frontend/tests/preview-static.test.js`
- 修改原因：根据预览截图反馈，资源卡信息层级偏多、类型胶囊重复，公式名与反馈图标不符合统一口径。
- 修改内容：资源卡移除类型胶囊、辅助说明、元信息和更新时间，标题移到左上，知识点胶囊放到右上，简述改为灰色小字，按钮固定左下；案例卡与可视化卡采用同一结构；公式名改为大号加粗文本；反馈面板移除左侧符号。

## 2026-12-07 21:52:43 +08:00 · 统一组件迁入正式系统

- 修改位置：`frontend/components/index.js`、`frontend/components/README.md`、`frontend/styles/components.css`、`frontend/styles/pages.css`、`frontend/styles/app.css`、`frontend/index.html`、`frontend/features/cases/index.js`、`frontend/features/cases/styles.css`、`frontend/features/visualizations/index.js`、`frontend/features/visualizations/styles.css`、`frontend/tests/cases.test.js`、`frontend/tests/formal-pages.test.js`、`frontend/tests/ui-foundation.test.js`、`frontend/preview/README.md`
- 修改原因：预览稿已确认，需要把资源卡、字段、参数、单选、反馈、公式、步骤进度、迷你图表和概率树统一复用，并消除案例页与可视化页各自维护的重复样式和边距规则。
- 修改内容：在正式组件层新增 `resourceCard`、`formField`、`parameterControl`、`choiceGroup`、`feedbackPanel`、`formulaSurface`、`stepProgress`、`miniBarChart`、`probabilityTree`；案例页和可视化页改用公共组件；新增 `.page-shell` 统一内容宽度、页边距和卡片间距；可视化页采用与案例页一致的全高页面模式和吸顶标题；同步更新组件文档与前端测试。

## 2026-12-08 00:21:30 +08:00 · 可视化与学习助手缺陷修复

- 修改位置：`frontend/components/index.js`、`frontend/components/visualization.js`、`frontend/components/README.md`、`frontend/styles/components.css`、`frontend/features/cases/index.js`、`frontend/features/cases/styles.css`、`frontend/features/visualizations/index.js`、`frontend/features/visualizations/styles.css`、`frontend/features/assistant/index.js`、`frontend/tests/cases.test.js`、`frontend/tests/formal-pages.test.js`、`frontend/tests/ui-foundation.test.js`
- 修改原因：概率可视化标题层级偏小；案例与可视化检索栏实现不一致；连续分布绘图错误读取 series 导致 t、χ²、F 等分布无法打开；学习助手历史与空态同时显示，且空证据、语料不可用和错误结果未写入历史。
- 修改内容：新增并复用 `searchBar`，统一两页检索框与按钮；可视化列表与详情标题统一使用正式页面的 `--font-size-xl` 标题层级；修正连续分布绘图对 `series` 的解析；学习助手仅在无历史时显示引导空态，并将成功、仅证据、空证据、语料不可用、引用拒绝和请求失败结果统一写入按用户隔离的本地历史；同步补充测试。

## 2026-12-08 15:59:44 +08:00 · 前端基线收口与教师演示门通过

- 修改位置：`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：教师确认七种案例交互形态全部合格，需要关闭教师演示门并将前端改造固化为后续 B4～B9 的稳定基线。
- 修改内容：记录教师验收通过结论，确认七种交互形态全部保留；更新阶段状态与教师演示门结论；写入前端 `30 passed`、后端 `410 passed`、官方门禁 `29/0/0` 的收口读数。

## 2026-12-08 16:33:43 +08:00 · Agent 能力先行计划调整

- 修改位置：`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：学习画像和持久化缺少真实 Agent 工具、状态图和 Journey 作为生产者与消费者，原 B4 数据先行顺序会产生空壳数据。
- 修改内容：将实施优先级调整为 B5 工具层与 B6 LangGraph 运行时先行，B7 Journey 最小闭环随后，B4 持久化后移，B8 个性化最后融合，B9 最终收口；补充双路径、SSE、StateGraph、工具最小集、TutorState、预算限制和首个用户验收切片设计。

## 2026-12-08 19:58:54 +08:00 · B5 工具契约与实施计划收口

- 修改位置：`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：契约 `assistant.schema.json` 已冻结 18 个工具，但计划文档仍写 15 个，并缺少案例目录、单案例和可视化目录三个工具的能力说明；B5 尚未区分首批可读工具与后续提案/产物工具。
- 修改内容：将白名单计数统一为 18；补齐 `query_case_catalog`、`get_case`、`query_visualization_catalog` 的输入、输出和权限；按只读 13、提案 2、产物生成 3 分类；增加 B5.0～B5.4 分批实施计划、首轮 11 个只读工具的启用边界和首个垂直切片所需 5 个工具；本次不修改 schema 字段、不新增依赖、不开始运行时实现。

## 2026-12-08 22:37:19 +08:00 · Agent 工具白名单收敛

- 修改位置：`contracts/assistant.schema.json`、`backend/tests/test_assistant_contract.py`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：原 18 个细分工具会让 Agent 为同一轮课程上下文或学情连续调用多个工具，增加模型规划、延迟和失败面。
- 修改内容：契约升至 v1.4，将工具白名单收敛为 12 个；`get_course_context` 合并课程节点、前置关系和公式读取，`get_learning_snapshot` 合并掌握度、错题、最近会话摘要和当前 Journey；保留目录、提案、产物工具；首轮只启用 7 个只读工具，首个垂直切片压到 3 个工具，默认规划预算不超过 3 次工具调用；同步更新契约测试、C16 状态和 B5 计划。
- 验证：assistant 契约测试 9 passed；后端完整回归 410 passed；官方门禁 29 / 0 / 0。

## 2026-12-08 22:57:33 +08:00 · Agent 工具上下文投影收口

- 修改位置：`contracts/assistant.schema.json`、`backend/tests/test_assistant_contract.py`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：12 个复合工具虽然减少调用次数，但单次返回内容过宽会把无关上下文带入模型；需要在契约层冻结字段投影和上下文预算。
- 修改内容：契约升至 v1.5；`get_course_context` 增加 `include` / `max_items`，`get_learning_snapshot` 增加 `include`；新增 `x-tool-policy`，限制单工具 1,500 字、单轮合计 3,000 字、证据 3/5 条、目录 5 条、薄弱点 3 个；明确 `raw_result` 与 `ObservationPack` 分离，模型只消费投影摘要；同步测试、C16 状态和 B5 计划。
- 验证：assistant 契约测试 10 passed；后端完整回归 411 passed；官方门禁 29 / 0 / 0。

## 2026-12-08 23:40:55 +08:00 · B5.0～B5.2 Agent 只读工具层实施

- 修改位置：`backend/app/tools/agent.py`、`backend/app/domain/dag.py`、`backend/app/learning/catalog.py`、`backend/app/graph/agent_tools/`、`backend/tests/test_agent_tools.py`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：Agent 需要真实、可校验、可审计的只读工具与 ObservationPack 上下文投影，先于学习画像 LangGraph 运行时落地。
- 修改内容：新增统一 ToolSpec、ToolPayload、ObservationPack、ToolExecution、AgentToolRegistry、ObservationBudget 和审计接口；加入 DAG 纯函数遍历与按知识点读取公式；实现 7 个只读工具并对搜索概念过滤、课程上下文、学情隔离、案例摘要、可视化授权执行投影；落实固定错误码、3/8 秒超时、1,500 字单工具预算和 3,000 字单轮预算。未新增 HTTP API、未修改契约 v1.5、未接 LangGraph、未实现提案或写操作。
- 验证：新增工具测试 14 passed；后端完整回归 425 passed；官方门禁 29 / 0 / 0。

## 2026-12-09 01:37:30 +08:00 · B6 LangGraph Agent 运行时与前端双模式

- 修改位置：`contracts/assistant.schema.json`、`contracts/events.schema.json`、`backend/app/core/config.py`、`backend/app/api/assistant.py`、`backend/app/api/model_access.py`、`backend/app/graph/assistant_graph.py`、`backend/app/graph/assistant_runner.py`、`frontend/features/assistant/index.js`、`backend/tests/test_api_assistant.py`、`docs/02-系统设计.md`、`docs/03-架构总览.md`、`docs/04-契约层说明.md`、`docs/06-开发计划与阶段门.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：B5 只读工具已可用，但缺少真实 Agent 入口、动态规划、有界 LangGraph 循环、引用验证和前端模式切换。
- 修改内容：assistant 契约升至 v1.6，请求复用用户 ChatEndpoint + X-Model-Key，新增 assistantRuntimeConfig 并对齐 TutorState phase；events 契约升至 v1.4，仍保持 14 类事件，扩展 Agent 意图、done 终态、可选 call_id 和 assistant_artifact；新增 GET /api/assistant/config 与 POST /api/assistant/turn；实现 LangGraph 有界状态图、进程内 checkpointer、最近 6 轮会话、确定性规划兜底、ObservationPack 工具循环、D 级引用验证和 qa_log；前端学习助手按 legacy/agent 模式切换，agent 模式直接消费 SSE，新对话重置 session_id。路由计数更新为 41 条唯一 path / 49 个 method+path。
- 验证：完整后端回归 433 passed；前端 node --check 通过；官方门禁 29 / 0 / 0。
## 2026-12-09 02:18:23 +08:00 · Agent 工具调用稳定性加固

- 修改位置：`backend/app/graph/agent_tools/learning.py`、`backend/app/graph/assistant_graph.py`、`frontend/components/assistant-artifact.js`、`backend/tests/test_agent_tools.py`、`backend/tests/test_api_assistant.py`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：案例和可视化目录把完整自然语言问句作为精确子串查询，明明存在标准资源却返回 empty；同时所有高置信度问题仍依赖 LLM 规划器，导致工具选择不稳定。
- 修改内容：增加分布名称、知识点和清洗查询词提取；高置信度的问候、课程问题、学情、计划、案例和可视化问题改走确定性规划；目录结果生成 `tool_result` Assistant Artifact；前端新增案例/可视化资源卡渲染；模型不可用时目录问题仍可通过工具与资源卡完成。
- 验证：新增自然语言目录和模型不可用资源查询回归；完整后端回归 435 passed；前端 `node --check` 通过；官方门禁 29 / 0 / 0。
## 2026-12-09 12:54:13 +08:00 · B6.5 Agent 自主性增强计划提案

- 修改位置：`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：当前确定性路由保证稳定，但限制模型处理混合意图、多步工具链和 ObservationPack 驱动规划的能力，需要在进入 B7 前定义受控自主性升级路径。
- 修改内容：将 B6.5 插入 B6 与 B7 之间；定义 `ASSISTANT_PLANNER_MODE=strict|guided|adaptive`、规则候选集与模型组合、ObservationPack 驱动的继续补证、目录到详情链路、混合意图组合、四组提示词、Agent trace 和固定评测集；明确不引入自由多 Agent、无限循环或直接写操作。

## 2026-12-09 13:38:58 +08:00 · B6.6 Agent 前端工作区收口计划提案

- 修改位置：`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：B6 已完成 Agent 运行时和最小 SSE 消费，但正式学习助手仍与组件预览页结构分裂，工具调用过程不可见，右栏只支持证据，回答没有真正流式显示，聊天公式排版不统一，且 `frontend/features/assistant/index.js` 已堆积为单文件实现；需要先把前端收口定义成独立实施包，再进入 B7。
- 修改内容：在 B6.5 与 B7 之间新增 B6.6“Agent 前端工作区收口”计划，并允许零行为变更的 B6.6.0 结构盘点先于 B6.5 执行；定义 AgentChatShell、AgentMessage、AgentToolTrace、AgentArtifactList、AgentWorkspacePanel、AgentComposer、FormulaContent 组件边界；要求正式页复用预览页聊天结构，拆分 assistant feature 状态/事件/会话/工作区；补充默认折叠的可审计工具轨迹、通用 Artifact 侧栏、复用 `node.delta` 的流式回答、取消/断流/引用拒绝终态、公式分隔符与统一排版、1280/900/390 响应式和回归验收；同步更新优先级、测试计划和最近修订。
- 验证：计划文档结构检索通过；本次仅修改计划与修改记录，未改业务代码、契约或运行行为。

## 2026-12-09 17:05:40 +08:00 · B6.6 Agent 前端工作区收口首版

- 修改位置：`contracts/assistant.schema.json`、`contracts/events.schema.json`、`backend/app/api/assistant.py`、`backend/app/api/schemas.py`、`backend/app/graph/assistant_artifacts.py`、`backend/app/graph/assistant_graph.py`、`backend/app/graph/assistant_runner.py`、`backend/app/graph/events.py`、`backend/app/tools/llm.py`、`frontend/components/agent-chat.js`、`frontend/components/evidence.js`、`frontend/components/index.js`、`frontend/components/README.md`、`frontend/features/assistant/index.js`、`frontend/features/assistant/state.js`、`frontend/features/assistant/events.js`、`frontend/features/assistant/conversation.js`、`frontend/features/assistant/workspace.js`、`frontend/features/assistant/styles.css`、`frontend/preview/shell.html`、`backend/tests/test_api_assistant.py`、`backend/tests/test_assistant_contract.py`、`frontend/tests/formal-pages.test.js`、`docs/02-系统设计.md`、`docs/03-架构总览.md`、`docs/04-契约层说明.md`、`docs/06-开发计划与阶段门.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：正式学习助手与组件预览页结构分裂，工具调用过程不可见，右侧栏只支持证据，模型回答没有真正流式，聊天公式排版不统一，且单文件前端状态、事件和渲染难以维护；同时无模型时需要通过同一 Agent 端点直接执行确定性工具检索。
- 修改内容：assistant 契约升至 v1.7，endpoint 改为可选；events 契约升至 v1.5，done 增加 model_status/model_error；新增工具结果到 Artifact 的确定性投影并让 evidence/case/catalog 卡在工具执行后立即出现；Agent compose 改为流式 Markdown，复用 node.delta，支持模型不可用、流式不支持和流式中断；正式页拆为 state/events/conversation/workspace 模块，新增 Agent 消息、工具轨迹、安全 Markdown/KaTeX 和动态 Artifact 标签页，删除正文引用校验清单，保留后端证据边界检查；无模型时显示持久提示并直接检索，不写模型问答流水；同步更新 preview 示例、组件说明、系统/架构/契约/阶段门文档和回归测试。
- 验证：完整后端 436 passed；前端 30 passed；前端相关文件 `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-09 18:31:53 +08:00 · 学习助手右栏、卡片与流式体验修正

- 修改位置：`frontend/components/agent-chat.js`、`frontend/components/assistant-artifact.js`、`frontend/components/evidence.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/conversation.js`、`frontend/features/assistant/styles.css`、`backend/app/graph/assistant_artifacts.py`、`backend/tests/test_api_assistant.py`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：右栏只按当前轮 `state.artifacts` 判断，导致历史轮次和刷新后的卡片无法打开；资源目录按钮引用了未定义的 `artifact`；工具轨迹显示原始字段名，案例知识标签显示英文 slug；目录卡在单卡时保留空网格；SSE 每个 delta 都触发整页重绘，造成卡顿。
- 修改内容：让右栏接收被点击 Artifact 所属的产物列表，当前轮和历史轮次分别传入自己的 Artifact；修复目录卡右栏按钮参数；工具轨迹改为中文动作名（英文工具名）；资源卡优先使用后端 `knowledge_labels` 并回退到共享知识点名称，案例角标最多展示 3 个中文知识点；新增 assistant 专用卡片变体和单卡铺满/多卡响应式布局；流式阶段约每 100ms 更新纯文本尾部，完成后一次性渲染 Markdown/KaTeX，并保留取消、断流和模型状态。
- 验证：新增案例中文标签回归；后端完整回归 437 passed；前端 30 passed；前端相关 `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-09 19:32:39 +08:00 · 学习助手会话模块字面量换行修复

- 修改位置：`frontend/features/assistant/conversation.js`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：`conversation.js` 的 `assistantArtifactList` 回调中存在字面量 `\n`，浏览器加载 ESM 时会报 `Uncaught SyntaxError: Invalid or unexpected token`，导致学习助手整页无法正常渲染。
- 修改内容：将当前轮和历史轮次中 `assistantArtifactList` 的两处字面量 `\n` 改为真实换行；增加静态回归断言，禁止该文件再次出现字面量 `\n`。
- 验证：`conversation.js` 与相关前端文件 `node --check` 通过；前端 30 passed；建议浏览器使用 `Ctrl+F5` 强制刷新以清除旧 ESM 缓存。

## 2026-12-09 20:35:09 +08:00 · 右栏可操作案例与可视化及全屏工作区

- 修改位置：`frontend/components/case-runtime.js`、`frontend/components/visualization-runtime.js`、`frontend/components/assistant-artifact.js`、`frontend/components/README.md`、`frontend/features/assistant/workspace.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/core/ui-preferences.js`、`frontend/tests/ui-foundation.test.js`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：右栏此前只能查看案例摘要和静态图表，不能直接完成案例交互或调整可视化参数；需要把右栏升级为可操作工作区，并允许复杂内容扩展到覆盖主区。
- 修改内容：新增可嵌入完整案例运行时，支持五步顺序、预测、概率树、公式、参数探索、抽样、检查题、误区反馈和迁移检查，并复用案例浏览状态、检查题和重置接口；新增可编辑可视化运行时，支持分布/视图/参数/抽样编辑、图表重绘、公式依据、教材证据和另存为个人可视化；右栏支持 320–900px 调宽及覆盖主区的全屏切换，异步加载资源时保留摘要和错误降级；资源目录卡把具体资源上下文传入运行时。
- 验证：前端 31 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-09 21:14:02 +08:00 · 工作区容器响应式排版

- 修改位置：`frontend/features/assistant/styles.css`、`frontend/components/case-runtime.js`、`frontend/components/visualization-runtime.js`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：展开工作区需要接近正式页面排版，压缩侧栏需要避免卡片、参数和步骤条互相挤压；此前布局主要受视口宽度影响，不能准确响应右栏自身宽度。
- 修改内容：为右栏运行时增加 inline-size 容器查询；压缩状态使用横向自动定位步骤条、紧凑案例头部和折叠式可视化参数区；900px 以上恢复正式页内容宽度与 gutter，1150px 以上可视化恢复图表/控制双栏；全屏和调宽时保持运行时状态。
- 验证：前端 31 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-09 21:36:39 +08:00 · 案例展开状态头部割裂修复

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：展开案例时，外层“本轮产物”工具栏保持全宽，而案例运行时按正式页内容宽度居中，导致两层标题左右错位并出现割裂；嵌入案例标题使用 h2 时还继承了浏览器默认外边距。
- 修改内容：为工作区增加 `runtimeOpen` 状态；展开且运行案例/可视化时隐藏外层通用标题，仅保留右侧工作区操作；展开态外层工具栏与 tabs 对齐到正式页 1040px 内容边界；统一嵌入案例标题的字号和外边距。
- 验证：前端 31 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-10 00:43:17 +08:00 · 工作区固定工具栏与资源导航修正

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/workspace.js`、`frontend/features/assistant/styles.css`、`frontend/components/assistant-artifact.js`、`frontend/components/case-runtime.js`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：右栏工具栏和案例头部同时处于滚动容器内，向上滚动时案例头部可能覆盖展开/关闭按钮；具体资源从 catalog 打开后再次点击“资源”标签会清空 activeResource 并回退为旧资源卡列表。
- 修改内容：将右栏拆为固定 toolbar 和独立 scroll 区；嵌入案例头部移除 sticky；资源目录态与具体案例/可视化运行时态分离，具体资源打开时显示动态标题和“返回资源列表”，资源列表仍保留独立 tab；工具栏固定显示循环、展开和关闭操作。
- 验证：前端 31 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-10 01:24:28 +08:00 · 学习助手浏览器式资源工作区

- 修改位置：`frontend/features/assistant/workspace-state.js`、`frontend/features/assistant/workspace.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/components/assistant-artifact.js`、`frontend/features/assistant/conversation.js`、`frontend/components/case-runtime.js`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：右栏仍按对话轮次和资源类型组织，缺少浏览器式多资源 tab、单 tab 关闭和跨轮次持久化；侧栏关闭会清除资源，且历史资源上下文容易回退到旧资源卡。
- 修改内容：新增按用户持久化的 workspace tabs 状态，支持同资源复用、单 tab 关闭、关闭最后一个自动折叠、折叠保留 tabs、学习助手页“资源工作区”入口和空工作区提示；移除资源目录页式入口；对话证据/案例/可视化/表格统一打开浏览器式 tab；右栏改为固定工具栏与独立滚动区；案例运行时移除吸顶头部，工具栏按钮不会被覆盖。
- 验证：前端 34 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-10 01:43:08 +08:00 · 资源工作区动态类型标题

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：展开工作区左上角仍显示通用“资源工作区”，与实际页面类型不符，且标题字号小于学习助手主标题；用户希望保留原气泡式目录栏，当前页面类型以正式标题字号显示。
- 修改内容：工作区标题根据当前激活 tab 动态显示“RAG 证据 / 案例 / 可视化 / 表格”；无激活资源时显示“资源工作区”；标题元素改为 h2 并使用与学习助手标题相同的 `--font-size-xl`、700 字重；目录栏 tabs 保留原胶囊关闭样式。
- 验证：前端 34 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-10 01:51:22 +08:00 · 资源工作区文字 tab 与左边距对齐

- 修改位置：`frontend/features/assistant/styles.css`、`frontend/features/assistant/index.js`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：资源工作区标题和胶囊 tabs 的位置向右偏移，与其他页面内容边界不一致；胶囊式 tabs 也不符合正式页的文字 tab 视觉。
- 修改内容：展开状态工具栏改为全宽并使用与运行时内容一致的左右页边距；tabs 改为正式页文字 tab 样式，当前项使用底部蓝色下划线，保留右侧关闭按钮；工作区左上角继续按当前资源显示“RAG 证据 / 案例 / 可视化 / 表格”。
- 验证：前端 34 passed；相关 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-13 21:44:35 +08:00 · 资源工作区操作按钮与统一内容框对齐

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：资源工作区展开与收起时，右上角操作按钮会随工具栏内容框宽度变化而跳动；展开后标题、文字 tabs 和案例/可视化/RAG 内容存在多层左右 padding 与居中规则叠加，导致左边界不一致。
- 修改内容：给工作区标题增加稳定容器；将展开与折叠按钮绝对锚定在资源面板右上角，位置只取决于面板右边界和页面 gutter；标题、tabs 与正文统一使用 `min(layout-content-max, 100% - 2 * layout-page-gutter)` 居中内容框；移除展开态 toolbar 二次居中、tabs-slot 重复 padding、panel-body 重复 padding 和嵌入运行时二次限宽；保留文字 tabs、关闭按钮、案例/可视化和响应式行为。
- 验证：前端 34 passed；全部非 vendor 前端 JS `node --check` 通过；完整后端回归 437 passed；官方门禁 29 / 0 / 0。按用户要求未自动截图，需手动检查 1280 / 900 / 390px 下按钮坐标稳定、标题/tab/内容同边界及无横向溢出。

## 2026-12-14 01:41:59 +08:00 · B6.5 Agent 受控自主性增强

- 修改位置：`backend/app/core/config.py`、`backend/app/api/assistant.py`、`backend/app/graph/assistant_graph.py`、`backend/app/graph/assistant_planning.py`、`backend/app/graph/events.py`、`contracts/assistant.schema.json`、`contracts/events.schema.json`、`frontend/components/agent-chat.js`、`frontend/features/assistant/events.js`、`frontend/features/assistant/state.js`、`frontend/features/assistant/conversation.js`、`frontend/features/assistant/index.js`、`backend/tests/test_api_assistant.py`、`backend/tests/test_assistant_contract.py`、`backend/tests/test_assistant_planning.py`、`frontend/tests/formal-pages.test.js`、`docs/02-系统设计.md`、`docs/03-架构总览.md`、`docs/04-契约层说明.md`、`docs/06-开发计划与阶段门.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：原图只识别单一关键词意图，重规划仅处理工具全部失败，无法基于观察继续读取案例详情或组合混合任务；规划模型只能看到完整输入 schema，工具结果与 evidence 重复进入上下文，缺少任务摘要、规划调用预算和固定评测。
- 修改内容：新增 `ASSISTANT_PLANNER_MODE=strict|guided|adaptive`，Agent 默认 guided；实现独立意图候选、主/子意图、高置信度规则组合、guided 候选工具硬边界、adaptive 全只读工具、最多 3 次规划模型调用和首次非法计划修复；新增 ObservationPack 驱动的规则续规划与模型补证，支持案例目录唯一命中后读取详情、混合任务和部分失败 partial；观察合并为不超过 3,000 字的紧凑包并去重 evidence；回答增加 cite_id 与案例/可视化资源 ID 边界校验；新增不含内容的结构化 Agent trace 日志；前端工具轨迹显示确定性任务摘要并随本地历史保存。`assistant.schema.json` 升至 v1.8，`events.schema.json` 升至 v1.6，事件仍为 14 类，未新增 HTTP path、数据库表或写工具。
- 验证：完整后端 478 passed；固定规划评测 39 passed；前端 34 passed；全部非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-14 12:10:51 +08:00 · B6.7 上下文管理与界面微调

- 修改位置：`backend/app/graph/context_manager.py`、`backend/app/graph/assistant_graph.py`、`backend/app/graph/assistant_runner.py`、`backend/app/graph/events.py`、`backend/app/api/assistant.py`、`backend/app/api/schemas.py`、`backend/app/core/db.py`、`backend/app/learning/store.py`、`backend/app/tools/endpoint.py`、`contracts/chat.schema.json`、`contracts/events.schema.json`、`contracts/user.schema.json`、`frontend/features/assistant/index.js`、`frontend/features/assistant/events.js`、`frontend/features/assistant/state.js`、`frontend/features/settings/index.js`、`frontend/core/auth.js`、`backend/tests/test_context_manager.py`、`backend/tests/test_api_assistant.py`、`frontend/tests/formal-pages.test.js`、`frontend/tests/ui-foundation.test.js`、`docs/02-系统设计.md`、`docs/03-架构总览.md`、`docs/04-契约层说明.md`、`docs/06-开发计划与阶段门.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：学习助手此前固定按少量最近消息拼接上下文，缺少统一 token 预算、模型窗口配置、滚动摘要、可恢复会话和上下文使用状态；长会话会丢失学习目标、未解决问题和资源引用，前端上下文环只显示固定轮数。
- 修改内容：新增 Context Manager，按当前问题、页面上下文、Evidence、工具观察、动态最近原文和结构化摘要组装上下文；默认 128K 窗口下普通任务 32K、复杂任务最高 64K，未配置窗口使用 16K 回退，达到 70% 时允许模型摘要且失败保留确定性摘要；采用保守字符估算并在 UI 标记估算。新增 SQLite `student_assistant_session` 保存结构化摘要、最近 24 条消息和最后 turn，纳入用户删除读回；`endpoint` 增加可选 `context_window`，设置页增加上下文窗口字段；`done` SSE 增加 `context_usage`，前端上下文环和浮层显示预算、来源、摘要和截断状态，并增加摘要提示。更新 chat/events/user 契约版本和项目文档。
- 验证：完整后端 485 passed；上下文专项测试 6 passed；前端 35 passed；全部非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0。按用户要求未自动截图，需手动检查上下文环浮层、设置页窗口字段、摘要提示和 1280 / 900 / 390px 响应式布局。

## 2026-12-14 14:45:39 +08:00 · 上下文环可见性与口语化对话修正

- 修改位置：`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_graph.py`、`backend/tests/test_assistant_planning.py`、`backend/tests/test_api_assistant.py`、`backend/tests/test_graph.py`、`contracts/assistant.schema.json`、`contracts/events.schema.json`、`frontend/features/assistant/index.js`、`frontend/tests/formal-pages.test.js`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：短上下文本轮实际用量低于 1% 时 UI 显示为 0%，看起来像没有更新；未知口语化表达被兜底为 clarification 或课程外，导致正常追问和闲聊也被严格课程事实边界拦截。
- 修改内容：上下文环在用量大于 0 且低于 1% 时显示 `<1%`，环进度至少显示 1%；新增 conversation 意图并覆盖“继续、再简单、随便聊聊、今天、谢谢、好的”等口语表达；conversation 不调用课程工具、不触发课程事实校验，模型不可用时返回友好降级文案；同步 assistant/events 契约和前端/后端回归。
- 验证：完整后端 486 passed；前端 35 passed；非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-14 16:03:05 +08:00 · 移除上下文环固定 6 轮语义

- 修改位置：`frontend/features/assistant/index.js`、`frontend/tests/formal-pages.test.js`、`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_graph.py`、`contracts/assistant.schema.json`、`contracts/events.schema.json`、`data.md`
- 修改原因：截图中的上下文环仍显示 `0/6`，说明前端没有真正切换到 B6.7 的上下文用量状态；同时部分口语化追问仍落入 clarification/课程边界处理。
- 修改内容：上下文环无 usage 时显示 `—`，有 usage 时显示估算百分比，低于 1% 显示 `<1%`，不再读取或展示固定 6 轮；新增 `conversation` 意图覆盖继续、再简单、随便聊聊等表达，不触发课程工具和课程事实校验；同步契约版本和回归断言。
- 验证：完整后端 486 passed；前端 35 passed；非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0；服务已重启，未截图。

## 2026-12-14 16:14:44 +08:00 · 上下文浮层与输入框底栏布局调整

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：上下文浮层会遮挡输入框正文；底栏把加载状态和上下文控制混在一起，操作顺序不符合使用习惯。
- 修改内容：底栏改为左侧加载状态，右侧从左到右为上下文环、模型名称、发送按钮；上下文浮层改为对话框右上方右对齐浮层，增加最大高度和滚动，不再覆盖输入框正文；前端历史由 6 轮扩展为 24 轮。
- 验证：后端完整回归 486 passed；前端 35 passed；非 vendor 前端 JS 检查通过；官方门禁 29 / 0 / 0；正式服务已重启，当前监听进程 57592。

## 2026-12-14 16:26:09 +08:00 · 上下文浮层回退到环形旁

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：上一版浮层虽然避开输入框，但位置偏离上下文环；首轮尚未产生 usage 时仍可能出现空浮层。
- 修改内容：浮层回退到上下文环旁，首轮无 `contextUsage` 时设置 `hidden` 且不显示提示文本；有 usage 后才允许点击/悬停展示；底栏保持左侧加载状态，右侧为上下文环、模型名、发送按钮。
- 验证：前端 35 passed；非 vendor 前端 JS `node --check` 通过；正式服务健康接口 200。

## 2026-12-14 16:32:29 +08:00 · 上下文环空状态修正

- 修改位置：`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：历史本地记录会把上一轮 contextUsage 带回当前页面，导致首轮未发送时仍显示浮层；圆环内部无数据时仍显示破折号。
- 修改内容：上下文环只读取当前 state.contextUsage，不再回退历史；无数据时圆环内部为空，title 为空，浮层 hidden 且强制 display:none；首次产生 contextUsage 时恢复浮层显示能力。
- 验证：前端 35 passed；非 vendor 前端 JS `node --check` 通过；正式服务健康接口保持 200。

## 2026-12-14 17:19:08 +08:00 · CI 七项失败修复

- 修改位置：`requirements.txt`、`backend/app/core/logging.py`、`backend/tests/conftest.py`、`backend/tests/test_api_chat.py`、`backend/tests/test_api_knowledge.py`、`backend/tests/test_logging.py`、`data.md`
- 修改原因：PR #47 的 Ubuntu / Python 3.11 门禁中，`backend/tests` 共有 7 项失败：PDF/DOCX 解析依赖未安装 3 项、审计日志切换临时目录后仍写旧 handler 1 项、API 测试依赖本机被忽略的 `backend/data/corpus` 3 项。
- 修改内容：在运行时依赖中钉住 `pypdf==6.18.1` 与 `python-docx==1.2.0`；`setup_logging` 在目标目录变化时关闭旧 handler 并切换到新的 `audit.log`；新增共享 `course_corpus` 测试夹具，为聊天与知识检索接口提供可入库、可重复的最小课程语料；补充日志目录重配置回归用例。
- 验证：`test_logging + test_api_knowledge + test_api_chat` 30 passed；`test_rag_local` 11 passed；完整后端 487 passed；前端 35 passed；非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0。GitHub CI 待推送后复核。

## 2026-12-15 18:14:52 +08:00 · B7 Journey 预览页 UI 基线

- 修改位置：`frontend/preview/journey.html`、`frontend/preview/journey.js`、`frontend/preview/styles/journey.css`、`frontend/preview/README.md`、`frontend/tests/preview-static.test.js`、`data.md`
- 修改原因：B7 需要先确认 Journey 的具体产品形态和交互，同时此前的 `shell.html` 使用 `pv-*` 模拟外壳，与正式系统 DOM 和 CSS 存在差异，不适合作为 Journey 的视觉基线。
- 修改内容：新增独立 Journey 预览页，直接复用正式系统的 `app-shell / app-topbar / app-sidebar / app-main` 外壳、正式四层 CSS、`features/assistant/styles.css`，以及正式助手的 `assistant-page / assistant-workspace / assistant-thread / assistant-composer` 结构和生产组件；增加目标输入、可折叠学习路径条、阶段卡、贝叶斯公式与 RAG 证据卡、下一步提案卡、可视化参数实验、理解检查、补救反馈和完成总结；支持右侧资源 tabs 关闭后自动收起、拖拽调整宽度，以及 900px / 640px 响应式布局。预览页不调用后端、不写入真实学习数据。
- 验证：完整前端测试 36 passed；非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0；静态服务器访问页面及关键 CSS/JS 资源均返回 200。按要求未自动截图，待用户手动检查桌面、900px、390px 及 Journey 交互状态。

## 2026-12-15 19:52:05 +08:00 · 整体页面取消顶部栏并重排侧栏

- 修改位置：`frontend/index.html`、`frontend/styles/app.css`、`frontend/styles/tokens.css`、`frontend/features/assistant/styles.css`、`frontend/preview/journey.html`、`frontend/preview/journey.js`、`frontend/preview/README.md`、`frontend/tests/formal-pages.test.js`、`frontend/tests/preview-static.test.js`、`data.md`
- 修改原因：原顶部栏高度固定且内容空，占用所有页面的核心垂直空间；品牌、折叠按钮和用户胶囊分散在顶部栏，侧栏底部还有重复的课程说明文字。
- 修改内容：正式系统与 Journey 预览页同步取消 `app-topbar`；侧栏改为全高布局，顶部放 ProbCrew 品牌和折叠按钮，底部放用户胶囊并在其上方弹出账号菜单；删除侧栏底部课程说明文字；折叠态保留品牌图标、折叠按钮与用户头像；主内容和学习助手、设置、案例、可视化等全高页面不再扣除顶栏高度。900px 以下侧栏仍为抽屉，新增仅移动端显示的 40px 悬浮菜单按钮作为抽屉入口，并保留原有抽屉关闭方式。
- 验证：完整前端测试 37 passed；非 vendor 前端 JS `node --check` 通过； `frontend/index.html` 内联模块语法检查通过；官方门禁 29 / 0 / 0。按要求未自动截图，待用户手动检查桌面折叠态、账号菜单、移动端抽屉和全高页面顶部间距。

## 2026-12-15 20:04:36 +08:00 · 侧栏用户区域圆角矩形与展开箭头修正

- 修改位置：`frontend/styles/app.css`、`frontend/index.html`、`frontend/preview/journey.html`、`frontend/tests/formal-pages.test.js`、`frontend/tests/preview-static.test.js`、`data.md`
- 修改原因：用户胶囊使用胶囊圆角，与侧栏导航和内容区的圆角矩形风格不一致；账号菜单在侧栏底部向上展开，但箭头仍指向下且未贴右侧。
- 修改内容：将 `.app-account-button` 调整为 `--radius-md` 圆角矩形；账号文案区域 `flex: 1` 撑开剩余空间，箭头通过 `margin-left: auto` 固定到右侧；默认箭头改为向上，`aria-expanded="true"` 时旋转 180° 指向下；正式 `frontend/index.html` 与 Journey 预览页同步更新 SVG 路径。
- 验证：完整前端测试 37 passed；非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0；未自动截图，待用户手动检查侧栏展开/折叠及账号菜单状态。

## 2026-12-15 22:06:11 +0800 · 工具调用轨迹去重与显示修正

- 修改位置：`backend/app/graph/state.py`、`backend/app/graph/nodes/route.py`、`backend/app/graph/nodes/solve.py`、`backend/app/graph/nodes/verify.py`、`backend/tests/test_graph.py`、`frontend/features/assistant/state.js`、`frontend/features/assistant/events.js`、`frontend/components/agent-chat.js`、`frontend/tests/assistant-trace.test.js`、`data.md`
- 修改原因：旧 `/api/chat` 图节点的 `tool.call` 与 `tool.result` 没有共享 `call_id`，前端无法把开始帧和结果帧配对，导致截图里一次调用被显示成两条；同时空 `duration_ms` / `result_count` 被归一化为 `0`，界面出现大量 `0ms`、`0 条`。旧工具名也缺少可读映射。
- 修改内容：`emit_tool_call` 生成并返回 `call_id`，`emit_tool_result` 接收并回传同一 `call_id`；route、solve、verify 节点同步传递；前端按 `call_id` 合并轨迹，并在旧帧缺少 `call_id` 时按工具名回退配对；`nullableNumber` 保留空值，轨迹标签不再显示空时长和空数量；补充 `llm`、`retrieval`、`sympy_recompute`、`symbolic_equivalence` 可读名称，同时保留原始工具名在括号中。
- 验证：后端完整回归 488 passed；前端完整测试 40 passed；非 vendor 前端 JS `node --check` 通过；官方门禁 29 / 0 / 0。

## 2026-12-15 · 正式服务模型不可达根因排查与重启

- 修改位置：`data.md`（仅记录，未改动业务代码）
- 修改原因：正式系统答疑与 `/api/model/ping` 全部返回 `model_unreachable`；对比发现 21:53 的答疑成功，22:06 服务重启后 22:23、23:10 的两次答疑均失败。
- 排查结论：服务进程在受限沙箱环境中启动，进程内所有外网 TCP 连接被系统拒绝（Python 连接返回 WinError 10013，curl 连任意外网均失败）；在正常权限下对 `api.deepseek.com` 的连通性正常（0.11s 返回 401，说明网络可达、仅需鉴权）。与模型配置、代码、DeepSeek 服务无关。
- 修改内容：在正常权限（非沙箱）下停止原进程 102604 并重新启动 `python -m app.main`，新进程 84148；部署形态保持缺省 `hosted`，日志写入 `output/formal-system.out.log` / `err.log`。
- 验证：`/api/health` 返回 200 且 `status=ok`；未自动截图，待用户刷新页面后在设置页自检并重新提问确认。

## 2026-12-16 00:02:56 +08:00 · Agent 模式切流与分层测评集

- 修改位置：`backend/app/main.py`、`content/eval/assistant/cases.json`、`content/eval/assistant/README.md`、`scripts/assistant_eval.py`、`backend/tests/test_assistant_eval.py`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`data.md`
- 修改原因：legacy 后续由 Agent 全面替代，不再为 legacy 补意图规则或求解模板；正式服务需要切到 Agent 模式，并建立可重复运行的分层测评集作为调优依据。
- 修改内容：`main.py` 启动时打印当前学习助手模式与规划模式；正式服务以 `ASSISTANT_MODE=agent`、`ASSISTANT_PLANNER_MODE=guided` 重启（进程 79004）；新增 48 条消息级测评集，覆盖正常交流、调用工具、混合任务、口语化混合任务、隐藏语义五类，分 contract（当前基线）与 target（目标差距）两层；新增离线规则评测与 `--live` 在线 SSE 评测运行器（校验意图、工具、终态、引用检查与延迟，不回显正文与凭据）；新增测评集结构与判分回归用例；计划文档补充 D3-B6.8。
- 验证：离线评测 contract 32/32 通过、target 差距 16 条（正常交流身份类 4、课程地图 1、口语化混合 6、隐藏语义 5）；完整后端 494 passed；`scripts/verify.sh` 29 / 0 / 0；`/api/health` 200 且 `status=ok`；未自动截图，待用户刷新页面后在 Agent 模式下验证并有条件时运行 `--live` 在线评测。

## 2026-12-16 00:52:28 +08:00 · Agent 实测问题与调优记录 / 架构标注图

- 修改位置：`docs/第四阶段D3-B-Agent调优记录.md`、`docs/assets/agent-orchestration-issues.svg`、`data.md`
- 修改原因：在线评测 48 条（deepseek-flash）结果 30/48、contract 26/32、target 4/16，且 6 条手测暴露出案例目录检索 0 命中、错题重复与截断、只做一半改写成代码画图等问题；需要把问题、根因与调优建议沉淀，并在架构图上标出落点。
- 修改内容：新增调优记录文档（实测读数、P0-1～P0-5 与 P1-1～P1-3 问题清单及根因、调优顺序、待确认设计点、复跑方式）；新增 SVG 架构图（浏览器前端 → LangGraph receive/resolve_context/plan/act/observe/decide/compose/verify/finalize → 7 个只读工具，红/橙角标标在问题发生节点与工具上，底部问题索引与实测读数）；未改动业务代码。
- 验证：SVG 经 Edge 无头渲染为 `output/playwright/agent-architecture.png` 并目视检查布局（标题、流程箭头、角标、问题索引、工具清单均无重叠）；文档、图片路径已核对；服务保持 agent 模式运行。

## 2026-12-16 12:15:35 +08:00 · Agent 工具层优化（第一轮：P0-1 / P0-2 / P0-4 工具层）

- 修改位置：`backend/app/learning/store.py`、`backend/app/graph/agent_tools/learning.py`、`backend/app/learning/cases.py`、`backend/app/graph/agent_tools/course.py`、`backend/tests/test_agent_tools.py`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：在线评测与手测暴露三类工具层问题——学情快照错题按作答重复且被误标截断（P0-1）；案例目录整句/简称匹配不到导致 0 命中、不续接 `get_case`（P0-2）；口语整句检索 0 命中、课程证据被 verify 清空（P0-4 工具层）。
- 修改内容：`store.py` 新增 `count_wrong_attempts`；`get_learning_snapshot` 按 `item_id` 翻页去重、新增 `wrong_count`，截断仅在确有更多不同题目未展示时置位，快照裁剪只在真正裁掉条目时标记；`learning.py` 扩充目录清洗填充词/通用词、增加知识点 3 字以上别名匹配（如「贝叶斯」→ `kc_bayes_formula`）、多词目录查询按 token 全部命中；`cases.py` 的 `case_catalog` 改为 token 匹配；`course.py` 的 `search_course_evidence` 在原句 0 命中时做一次保守降级检索（去对话噪声），只接受标题路径真正出现该术语的命中并标记 `query_fallback_applied` / `query_fallback`；新增 4 条工具回归用例。
- 验证：`test_agent_tools.py` 19 passed（新增 4 条）；完整后端 498 passed；`scripts/verify.sh` 29 / 0 / 0；离线评测 contract 32/32、target 0/16 不变；正常权限下重启正式服务（进程 107652，agent/guided，`/api/health` 200）；在线定点复跑：`tool_11` 工具轨迹变为 `query_case_catalog → get_case` 且 status=ok，`hid_09` 由 empty 变为 ok，`col_03` 错题去重为 3 条不同题目并带错误次数（仍缺可视化工具，属编排层 P1-1），`mix_05` 仍保持 empty（无误召回，属编排层 P0-4 的澄清/降级部分）。未自动截图，待用户刷新页面后手动复测「打开贝叶斯案例看看详情」和「先把错题捞出来看看，再给我整个泊松的图」。

## 2026-12-16 12:33:52 +08:00 · 修复会话已知资源被引用校验误拒（手测截图问题）

- 修改位置：`backend/app/graph/assistant_graph.py`、`frontend/features/assistant/conversation.js`、`backend/tests/test_api_assistant.py`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：手测「先把错题捞出来看看，再给我整个泊松的图」偶发显示“回答未通过课程引用校验”。追溯到 turn_55ec266b024d：verify 的 allowed_resources 只含本轮工具资源，而模型上下文带有上一轮会话摘要/历史中的合法资源 case_bayes_screening，模型复述历史资源 ID 时被 invalid_resources 整段拒绝；前端对所有校验失败统一显示同一句课程引用校验文案。
- 修改内容：verify 的允许资源集合并入会话摘要 resource_ids 与最近 24 条历史消息中出现过的资源 ID（会话外新编造的资源 ID 仍拒绝）；新增 assistant.verify 审计行（turn_id/status/reason 代码，不含模型内容）；前端 citation_rejected 优先展示 verification.report 的失败 detail；新增 2 条回归用例（已知资源可复述、未知资源仍拒绝）。
- 验证：test_api_assistant 16 passed（新增 2 条）；完整后端 500 passed；前端 node --test 40 passed；node --check 通过；scripts/verify.sh 29 / 0 / 0；正式服务重启（PID 101452，agent/guided，/api/health 200）；在线复跑 tool_11 与 col_03 均 status=ok，审计出现 assistant.verify reason=ok status=passed。未自动截图，待用户 Ctrl+F5 后复测。

## 2026-12-16 12:50:17 +08:00 · 修复错题表格行内公式与 ID 渲染、内部字段名外露

- 修改位置：`frontend/components/evidence.js`、`backend/app/graph/assistant_graph.py`、`frontend/tests/ui-foundation.test.js`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：手测截图显示，引用校验修复后回答已能正常展示，但错题表格第一列 ID（`prob_classical_dice_002` 等）被当成数学渲染成斜体且下划线丢失、反引号显示为引号；第二列 `\(X\)`、`\(P(0)=...\)` 原样露出反斜杠；正文还直接写出内部字段名 `wrong_questions.truncated = true`。
- 修改内容：`renderTableCell` 遇到反引号 / `**` / `$` / `\(` / `\[` 一律走 `renderMathFragment`（行内代码 + 行内公式），无分隔符纯文本仅在含 `=`、`^` 或 LaTeX 命令时才按数学渲染，纯 ID 下划线保持字面量；compose 系统提示词补充“把 wrong_questions、truncated 等内部字段名翻译成自然语言，不直接写出字段名或 JSON 键”；新增 1 条前端静态用例。
- 验证：前端 `node --test` 41 passed（新增 1 条）；`node --check` 通过；后端 500 passed；`scripts/verify.sh` 29 / 0 / 0；正式服务重启（PID 108588，agent/guided，`/api/health` 200）。未自动截图，待用户 Ctrl+F5 后复测同一问句的错题表格显示。

## 2026-12-16 13:21:48 +08:00 · 编排层修复（P0-4 零命中触发重规划、P0-3 截断不再判 partial）

- 修改位置：`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_graph.py`、`backend/tests/test_assistant_planning.py`、`backend/tests/test_api_assistant.py`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：检索工具执行 ok 但零命中时仍被当成完成，observe 不触发 replan，compose 的回答被 verify 以「无课程证据」清空；观察被 3000 字预算截断被计入 missing，把完整回答误判为 partial；clarification 回答在 course_question 意图下会被 verify 以缺证据清掉。
- 修改内容：`pending_intents` 新增 `evidence_refs` 参数，search_course_evidence 成功但零命中视为未完成（learning_plan / course_question / checkpoint）；observe 与 `_missing_for_state` 传 `evidence_refs`；重规划分支把 observations + `replan`（reason/pending）传给规划模型，规划提示词补充 replan 时改写检索词/换工具/必要时 clarify 的指引；`_missing_for_state` 不再把 observations.truncated 加入 missing（截断只作观察事实供模型自然说明）；verify 对 clarification 回答不再要求课程证据；新增 5 条回归（2 条 planning + 3 条 API/节点）。
- 验证：test_assistant_planning 41 passed；test_api_assistant 19 passed；完整后端 505 passed；scripts/verify.sh 29 / 0 / 0；正式服务重启 PID 106228（agent/guided，/api/health 200）；在线定点复跑：mix_03 / mix_08 由 partial→ok，mix_05 由 empty→ok（重规划后追问「你想让我解释哪一个公式？」），col_01 触发重规划（search→get_course_map→search）status ok 但仍缺 get_learning_snapshot（属下一步 P1-1）。未自动截图。

## 2026-12-16 14:04:25 +08:00 · 新增规划节点（plan）设计图

- 修改位置：`docs/assets/agent-plan-node.svg`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`（未改业务代码）
- 修改原因：需要把规划节点从输入、意图候选、模式/白名单、四路决策来源、校验、输出字段，到与 act/observe/decide 回路及当前边界一次性讲清楚。
- 修改内容：新增 1600×1660 SVG 设计图（含 ① 输入 ② 意图候选与 10 个意图 ③ planner_mode / requires_model_planner / CANDIDATE_TOOLS ④ 四路决策来源 ⑤ validate_decision 七条 ⑥ PlannerDecision 六字段与 plan 输出 ⑦ act/observe/decide 回路与预算 ⑧ 待优化边界），调优记录新增 §3.5 引用。
- 验证：经 Edge 无头渲染为 PNG 并目视检查（各分区无溢出/重叠）；文档图片路径已核对。

## 2026-12-16 14:55:03 +08:00 · 新增规划节点改造前后拓扑对比图（suggest/open 合并为 visible）

- 修改位置：`docs/assets/agent-plan-before-after.svg`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`（仅文档与图，未改业务代码）
- 修改原因：按用户意见把 `suggest` 与 `open` 合并为单一 `visible` 资源卡呈现级（点击才打开右栏、不自动打开）；并出一张改造前后对比拓扑图，讲清双轨（无模型综合检索 / 有模型快道 + 模型工具循环）、conversation_signals、呈现策略、预算边界与关键变化对照。
- 修改内容：新增 1900×1400 SVG：左侧「改造前」含 P1-1/P1-2、P0-5、P1-3 标记与成本特征；右侧「改造后」含 entry 双轨、conversation_signals、快道、模型道 function-calling 循环、verify/finalize、主动推荐与频控、两级呈现策略（internal / visible）、预算 chips；底部 7 行「改造前 → 改造后」对照表。调优记录新增 §3.6。
- 验证：经 Edge 无头渲染为 PNG 并目视检查，各分区无溢出/重叠；文档图片路径已核对。

## 2026-12-16 15:40:15 +08:00 · 证据卡条数按契约收口（分支 codex/agent-plan-optimization）

- 修改位置：`backend/app/graph/assistant_artifacts.py`、`backend/tests/test_api_assistant.py`、`data.md`
- 修改原因：契约 `assistantEvidencePayload.items.maxItems = 3`，但 `artifact_for_tool_result` 的 `search_course_evidence` 分支取了 `hits[:5]`；当模型传 k=4/5 且命中 ≥4 条时证据卡超契约上限，存在被严格校验拒绝的隐患。
- 修改内容：证据卡改为 `hits[:3]`；新增回归用例（k=5 命中 5 条 → items=3，通过 assistantArtifact validator，且人为加第 4 条会被同一 validator 拦截）。
- 验证：`test_api_assistant.py -k evidence_artifact` 1 passed。

## 2026-12-16 16:33:50 +08:00 · 规划节点 Phase 1（分支 codex/agent-plan-optimization）

- 分支与基线：main 先提交基线 38eb320（工具层/编排修复/引用校验/渲染修复/测评集/架构图等全部既有改动）；切出 codex/agent-plan-optimization；分支首个提交 08a5b71 将 evidence artifact 条数收口到契约上限 3 条。
- 修改位置：`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_graph.py`、`backend/app/graph/context_manager.py`、`backend/tests/test_assistant_planning.py`、`backend/tests/test_api_assistant.py`、`backend/tests/test_assistant_eval.py`、`frontend/features/assistant/conversation.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/ui-foundation.test.js`、`scripts/assistant_eval.py`、`content/eval/assistant/cases.json`、`content/eval/assistant/README.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：按产品原则收敛规划节点——无模型走确定性综合工具检索，有模型时充分发挥模型（可用全部 7 个只读工具）同时压减模型/工具调用；防过度调用与每轮展示工具产物；支持基于重复/困惑信号的主动推荐；证据卡条数须符合契约。
- 修改内容：入口双轨（无模型仅规则+工具、有模型快道+模型道）；guided/adaptive 放开全部 7 只读工具、strict 保留候选白名单；扩充身份/寒暄/口语同义词；validate_decision 取消 intent∈候选、新增 finalize_without_tool_for_actionable_intent、duplicate_prior_tool_call、dropped_pending_intent；预算 MAX_TOOL_CALLS=3、MAX_REPLANS=1、MAX_PLANNER_MODEL_CALLS=2；conversation_signals（focus_kcs/repeat/confusion/last_suggested/proactive_budget）+ 主动推荐策略 + summary.last_proactive_turn 冷却持久化；compose 课程无证据时返回可读追问(status ok, degraded)；verify 放行 clarification/degraded；前端 evidence 改为「查看引用证据（N 条）」链接（点击才开右栏、可一次打开多条 evidence tab），案例/可视化仍为单级 visible 资源卡；assistant_eval 增加 tool_calls/plans/replanned/artifacts/visible_resource_cards 与汇总指标；target 15 条升为 contract（仅 hid_09 保留 target）。
- 验证：完整后端 517 passed；前端 node --test 42 passed；node --check 通过；scripts/verify.sh 29 / 0 / 0；离线评测 47/48（contract 47/47 · target 0/1，hid_09 规则差距）；在线全量 48 条（deepseek-flash）由改造前 30/48（contract 26/32 · target 4/16）提升到 48/48（contract 32/32 · target 16/16），avg_tools 1.58，48 条中 8 条出现可见资源卡（均属明确请求/主动推荐），普通问答 0 卡；正式服务重启（PID 124948，agent/guided，/api/health 200）。未自动截图，待用户刷新页面后手动验证身份快问、泊松图、案例/证据卡呈现。


## 2026-12-16 16:52:13 +08:00 · 补齐 Agent 无模型规则缺口（hid_09）并收口测评集

- 修改位置：`backend/app/graph/assistant_planning.py`、`backend/tests/test_assistant_planning.py`、`content/eval/assistant/cases.json`、`backend/tests/test_assistant_eval.py`、`content/eval/assistant/README.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：离线规则评测为 47/48，`hid_09` 仅命中 `learning_status`，未同时识别 `course_question`，导致无模型降级路径只调用 `get_learning_snapshot`、缺少 `search_course_evidence`，与“漏掉样本空间”所需的概念解释不匹配。
- 修改内容：新增 `CONCEPT_DIAGNOSIS_TERMS`（漏掉/漏了/老是漏/总是漏/算错/做错/记反等）；当“具体概率术语 + 概念性错误线索 + learning_status”同时出现时，保留 `learning_status` 为主任务并追加 `course_question` 次级意图，确定性规划 `get_learning_snapshot + search_course_evidence`；泛化“不懂”等词仍不硬判为课程问题。`hid_09` 按测评纪律由 `target` 升为 `contract`，当前 48 条用例全部为 contract；同步调整测评单测（target 层只允许保留未关闭差距）与 README/调优记录。
- 验证：后端 `python -m pytest -q backend/tests` 519 passed；前端 `node --test frontend/tests/*.test.js` 42 passed；`scripts/verify.sh` 29 / 0 / 0；离线 `python scripts/assistant_eval.py --strict` 48/48（contract 48/48 · target 0/0 · avg_tools 1.54）。


## 2026-12-16 17:53:47 +08:00 · 修复长会话工具调用误判模型不可用

- 修改位置：`backend/app/tools/llm.py`、`backend/app/graph/assistant_graph.py`、`frontend/features/assistant/model-status.js`（新增）、`frontend/features/assistant/conversation.js`、`backend/tests/test_tools.py`、`backend/tests/test_api_assistant.py`、`frontend/tests/assistant-trace.test.js`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：模型设置页 `/api/model/ping` 正常，但连续多轮会话后工具调用问题反复显示“当前模型不可用，已切换为课程检索”。排查确认 `compose` 载荷在 24 条历史消息 + 会话摘要 + 工具观察下达到 10,304 字符，而 `tools/llm.py` 单条消息硬上限为 8,000 字符，真实请求在本地被 `_check_messages` 判为 `invalid_request`、未发往模型；`compose` 只对 `stream_unavailable / invalid_response` 做非流式重试，未覆盖 `model_unreachable`，前端又把所有 `unavailable` 状态显示成“模型不可用”。
- 修改内容：`llm.py` 将单条消息字符上界调整为 131072，实际上下文 token 预算仍由 `context_manager` 控制；`call_model_stream` 按上游 HTTP 状态映射 401/403/402/429，不再全部合并为 `model_unreachable`；`assistant_graph.compose` 在流式 `model_unreachable` 时追加一次非流式重试，成功时返回 `model_status=ok`；新增 `frontend/features/assistant/model-status.js`，按 `model_error` 区分端点/凭据/额度/本轮调用失败文案，历史消息同步保留 `modelError`。补充长载荷、流式 429、非流式重试和前端状态文案回归测试。
- 验证：用真实长会话摘要复测，修复前 10,304 字符载荷触发 `_check_messages` 失败，修复后 `build_request` 成功、`status=ok`、`model_status=ok`、模型返回 989 字课程回答；后端完整 `pytest` 523 passed；前端 `node --test` 43 passed；`scripts/verify.sh` 29 / 0 / 0；正式服务重启（PID 127752，agent/guided），`/api/health` 200。


## 2026-12-16 19:06:04 +08:00 · 修复可视化空结果不重规划

- 修改位置：`backend/app/learning/visualization.py`、`backend/app/graph/agent_tools/learning.py`、`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_graph.py`、`backend/tests/test_visualization.py`、`backend/tests/test_agent_tools.py`、`backend/tests/test_assistant_planning.py`、`backend/tests/test_api_assistant.py`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：「先看错题再推荐可视化」高置信度快道一次规划同时调用 `get_learning_snapshot` 与 `query_visualization_catalog(query=原句)`；可视化空结果没有被当作“证据不足”，`observe` 不触发 replan，模型无法根据错误快照调整 `kc_id`/`query`。同时 `scope=auto` 空结果被标成 `personal_assets_disabled`，且工具卡未约束 `scope` 枚举，导致模型首次重规划使用非法 `scope=teacher`。
- 修改内容：`act` 记录 `result_count`；`pending_intents` 对可视化所有调用均为 0 条时保持 pending，触发一次模型 replan；规划提示与工具卡补充 `scope=auto|standard|mine` 和基于错题 `kc_ids`/`available_standard_kcs` 重查的规则；可视化查询在 `auto|standard` 无命中时返回 `status=empty` 并附带标准资产覆盖 `available_standard_kcs`，`personal_status` 独立保留；`compact_observation_data` 保留这两个字段；新增空结果 pending、状态语义、覆盖提示和 `mix_02` 模型重规划回归。
- 验证：后端完整 `pytest` 526 passed；前端 `node --test` 43 passed；`scripts/verify.sh` 29 / 0 / 0；离线评测 48/48；在线 `mix_02` 为 3 次工具调用、2 次规划、`replanned=true`、1 张可见资源卡、`status=ok`、7684.5ms；在线可视化子集 9/9（8 张可见资源卡）；正式服务重启（PID 123624，agent/guided），`/api/health` 200。


## 2026-12-16 23:51:32 +08:00 · 编排层统一 TaskPlan 重构

- 修改位置：`backend/app/graph/assistant_task.py`（新增）、`backend/app/graph/assistant_planner.py`（新增）、`backend/app/graph/assistant_planning.py`（收敛为规则提示/对话信号/观察投影）、`backend/app/graph/assistant_graph.py`（统一规划循环）、`backend/app/core/config.py`（planner mode 两档）、`backend/tests/test_assistant_planning.py`（重写）、`backend/tests/test_api_assistant.py`、`scripts/assistant_eval.py`、`content/eval/assistant/README.md`、`docs/02-系统设计.md`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：规划节点此前是规则快道 + 模型规划双轨，任务完成状态分散在 `pending_intents` / `continuation_calls` / `INTENT_REQUIRED_TOOLS` / `allowed_tool_names` / `need_replan` 等多个函数；每增加一种空结果或工具组合都需要补 if，规则候选中还可能限制模型工具可见性或造成 `partial` / 空回答。
- 修改内容：新增统一 `TaskPlan`（goal 状态 `pending/satisfied/empty/blocked`、GoalPolicy、统一 ToolObservation），新增 `ModelPlannerAdapter` 与 `DeterministicPlannerAdapter` 输出同一 PlannerDecision；模型可视化全部 7 个只读工具，规则只作 `rule_hints`；纯社交短句直达 compose，其他任务统一 loop；validator 增加 pending goal finalize、missing_required_tool_for_pending_goal、重复调用和参数校验；移除旧快道/pending/continuation 逻辑；`ASSISTANT_PLANNER_MODE` 收敛 `strict|guided`；保持 assistant/events 契约、SSE、前端、数据库不变。
- 验证：后端 `pytest` **524 passed**；前端 `node --test` **43 passed**；`scripts/verify.sh` **29 / 0 / 0**；离线评测 **48/48**；在线全量评测（deepseek-flash）**48/48**，`avg_tools 1.58`，可见资源卡 `15`，平均耗时 `8369.4ms`；正式服务重启 PID `149136`（agent/guided），`/api/health` 200；未自动截图，待用户在正式页面刷新后手动确认。


## 2026-12-17 00:56:11 +08:00 · 合并 origin/main 并完成主线收口

- 修改位置：`git merge origin/main`（合并提交 `3b5e78f`）、`data.md`
- 修改原因：合并前本地 `main` 落后 `origin/main` 8 个提交；需要保留远端新增部署骨架、内容覆盖、前端测试门禁、用例视图等改动，同时把当前 Agent 编排重构提交纳入主线。
- 修改内容：将 `origin/main` 的 8 个提交合并进 `codex/agent-plan-optimization`（无冲突），保留分支上的 Agent 任务计划、可视化重规划、长会话修复和统一 TaskPlan 重构提交；验证通过后将本地 `main` 快进到该合并提交并推送 `origin/main`，保留原分支不删除。
- 验证：后端 `pytest` **544 passed**；前端 `node --test` **43 passed**；`scripts/verify.sh` **30 / 0 / 0**；正式服务 PID `149136`，`/api/health` 200。


## 2026-12-18 02:05:27 +08:00 · Agent 在线延迟分阶段探针

- 修改位置：`scripts/assistant_latency_probe.py`、`backend/tests/test_assistant_latency_probe.py`、`content/eval/assistant/README.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：48 条在线评测平均耗时 8369.4ms，但现有 `assistant_eval.py` 只保存整题耗时，无法区分规划模型、工具执行、成文首字、正文流式输出和校验收口；此前对 8.4 秒的解释缺少分阶段实测依据。
- 修改内容：新增独立在线 SSE 探针，默认运行 12 条代表用例（覆盖五类、0–3 个工具与重规划），按客户端帧到达时间计算 `connect_ms / planning_ms / tool_wall_ms / tool_server_ms / compose_ttft_ms / compose_stream_ms / post_stream_ms / other_ms`，同时汇总 `answer_chars / plans / replanned / tool_count`；支持 `--all / --category / --case-id / --json-out`，复用现有 `PROBCREW_EVAL_*` 账号与模型 Key 环境变量，报告不保存回答正文、Token 或 Key。同步补测评 README 与调优记录 §3.11，说明工具本地基准和回答长度相关性，避免把总耗时直接归因于工具或规划。
- 验证：新增探针回归 `5 passed`（阶段拆分、错误处理、默认样本覆盖、本地 SSE 到达时间、CLI 报告脱敏）；`scripts/verify.sh` **30 / 0 / 0**；完整后端 **546 passed / 3 failed**，3 项均为当前 `.venv` 缺少可选依赖 `pypdf` 的既有 `test_rag_local.py` 用例，与本次改动无关；未自动安装依赖。尚未进行在线正式模型实测，需启动正式服务并设置评测账号与模型 Key 后按 README 命令运行。


## 2026-12-18 02:24:10 +08:00 · Agent 延迟探针在线实测

- 修改位置：`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`、`output/assistant-latency-probe.json`、`output/assistant-latency-probe-2.json`（运行产物，不入库）
- 修改原因：已启动正式服务并对真实模型运行延迟探针，需要把“平均 8.4 秒从哪里来”的推断替换为分阶段实测结论；同步确认上游流式响应是否包含正文之外的推理增量。
- 修改内容：在调优记录 §3.11 记录 12 条探针的均值/中位/P90 与阶段占比；补充 `deepseek-flash` 直连探针确认先返回 `reasoning_content`、后返回正文 `content`，当前 `llm.py` 只消费正文导致首字等待被隐藏；明确下一步优先处理成文前反馈与规划耗时，不优先并行工具或压缩回答。
- 验证：正式服务 PID `179616`，`/api/health` 200；2 条快速探针与 12 条默认探针均完成；12 条报告无回答正文、Token 或模型 Key。结果：平均总耗时 10208.5ms，规划 2356.0ms（23.1%），工具墙钟 33.0ms（0.3%），成文首字等待 5886.5ms（57.7%），正文流式 1885.2ms（18.5%）；模型相关阶段合计 99.2%。


## 2026-12-18 02:57:49 +08:00 · 组件预览页增加“2 行滚动思考”候选

- 修改位置：`frontend/preview/components.html`、`frontend/preview/preview.js`、`frontend/preview/styles/preview.css`、`frontend/preview/README.md`、`frontend/tests/preview-static.test.js`、`data.md`
- 修改原因：用户确认先查看“思考和工具并列作为过程中的一步，折叠时 2 行快速向上滚动，推理结束后自动折叠”的视觉与交互效果；按项目约定先放在独立组件预览页，不改正式学习助手。
- 修改内容：`components.html` 新增第 13 节互动预览：过程步骤中并列展示 2 个已完成工具和 1 个思考步骤；思考区固定 2 行高度，新行每 900ms 追加并向上滚动 1 行，推理结束后自动收起为“过程 · 已完成”一行；支持重新播放、手动展开/收起，并处理 `prefers-reduced-motion`。样式只复用 `preview/styles/tokens.css` 的语义变量，无硬编码颜色；正式 `features/assistant` 未修改。
- 验证：`node --check frontend/preview/preview.js` 通过；`node --test frontend/tests/*.test.js` **44 passed**（含新增 2 行滚动候选回归）；`scripts/verify.sh` **30 / 0 / 0**；正式服务 `http://127.0.0.1:8000/preview/components.html` 返回 200 且包含 `data-reasoning-demo`。未自动截图，待用户手动查看第 13 节确认视觉与滚动速度。


## 2026-12-18 03:27:25 +08:00 · 正式接入思考过程 2 行滚动 UI

- 修改位置：`backend/app/tools/llm.py`、`backend/app/graph/assistant_graph.py`、`backend/app/api/schemas.py`、`backend/app/api/assistant.py`、`contracts/assistant.schema.json`、`frontend/core/ui-preferences.js`、`frontend/features/settings/index.js`、`frontend/features/settings/styles.css`、`frontend/components/agent-chat.js`、`frontend/features/assistant/state.js`、`frontend/features/assistant/events.js`、`frontend/features/assistant/conversation.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/components/README.md`、`frontend/preview/README.md`、`docs/02-系统设计.md`、`docs/04-契约层说明.md`、`docs/06-开发计划与阶段门.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`backend/tests/test_tools.py`、`backend/tests/test_api_assistant.py`、`backend/tests/test_assistant_contract.py`、`frontend/tests/assistant-trace.test.js`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：延迟探针确认成文首字前存在模型 `reasoning_content` 阶段；用户确认将“工具 + 思考”合并为过程步骤，思考进行中固定 2 行向上滚动，推理结束自动折叠，并支持显示/隐藏选择。
- 修改内容：Assistants 契约升至 v1.10，`assistantTurnRequest` 增加可选 `show_reasoning`；后端流式解析补充 `reasoning_content` 回调，以既有 `node.start/delta/end(node=reasoning)` 输出思考阶段，隐藏模式仅发状态、不发思考正文；设置页“界面与体验”增加“显示模型思考过程”开关（默认关闭），偏好保存在 `probc v2.ui.preferences.v1`；`agentToolTrace` 统一工具与思考步骤，思考中固定显示 2 行滚动窗口（新行向上滑出），推理结束自动折叠为 1 行，展开后显示完整过程并标注“模型生成，仅供参考”；正式前端请求携带 `show_reasoning`，本地历史按实际下发内容保存思考文本，隐藏模式不保存。
- 验证：前后端定向回归 **131 passed**；完整后端 **549 passed / 3 failed**（当前 `.venv` 缺可选依赖 `pypdf` 的既有 `test_rag_local.py` 用例，与本次无关）；前端 **46 passed**；`scripts/verify.sh` **30 / 0 / 0**；正式服务重启 PID `182312`，`/api/health` 200；真实模型在线请求：隐藏模式 `reasoning_start=1 / reasoning_delta=0 / reasoning_end=1`，显示模式 `reasoning_start=1 / reasoning_delta=46 / reasoning_end=1`，两者 `status=ok`。未自动截图，待用户手动确认正式页视觉效果与交互。


## 2026-12-18 03:50:03 +08:00 · 修复思考过程折叠入口与 t 分布图查询

- 修改位置：`backend/app/learning/visualization.py`、`backend/app/graph/agent_tools/learning.py`、`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_planner.py`、`frontend/components/agent-chat.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`backend/tests/test_visualization.py`、`backend/tests/test_agent_tools.py`、`backend/tests/test_assistant_planning.py`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：用户实测发现正式过程没有明确的“收起/展开”文案，思考项在部分路径下未稳定自动收起；同时截图中的“贝叶斯公式 + t 分布的图”请求返回空可视化并退化为生成 Python 代码。
- 修改内容：过程 summary 增加显式 `收起/展开` 文字并同步 `toggle`；`node.end(reasoning)` 立即折叠，首个正文增量增加兜底收敛；无工具且隐藏模式不渲染空过程块。查询层新增分布别名归一；有具体分布时取消冲突的知识点硬过滤；`infer_kc_id` 支持忽略空格/标点；确定性重规划使用消息主题与 `available_standard_kcs` 重查；更新规划提示词避免使用 `t` 等非规范 id。
- 验证：原截图请求在线复测返回 `vizstd_student_t` 并生成资源入口；无头浏览器 DOM 实测折叠文字 `收起→展开`、`open=true→false`、可重新展开；后端定向 **109 passed**，完整后端 **553 passed / 3 failed**（当前 `.venv` 缺 `pypdf`，与本次无关），前端 **46 passed**，`scripts/verify.sh` **30 / 0 / 0**；正式服务 PID `187268`，`/api/health` 200。未自动截图。


## 2026-12-18 19:35:34 +08:00 · 暴露规划器工具参数 schema 并收紧分布校验

- 修改位置：`backend/app/graph/assistant_planner.py`、`backend/app/graph/assistant_graph.py`、`backend/app/graph/assistant_planning.py`、`backend/app/graph/agent_tools/learning.py`、`backend/tests/test_assistant_planning.py`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：用户指出模型不知道 `distribution` 应填 `student_t` 是工具参数没有向模型说明清楚。核对确认规划器以前只看到手写 capability card（仅写“可选 distribution”），而 Pydantic 也把 distribution 当任意字符串，因此模型填 `t` 是可预期的。
- 修改内容：规划请求新增 `tool_schemas`，从每个工具的真实 Pydantic 输入模型生成紧凑 `input_schema` 并放入 `allowed_tools[*]`，包含 `additionalProperties/required/properties/type/enum/default/min-max/description`；`VisualizationCatalogInput.distribution` 暴露 `student_t` 等规范枚举并通过 validator 拒绝未知分布，`t` 等常见别名仅作为执行层兼容归一；规划 prompt 明确以 `input_schema` 为参数权威，不能把自然语言简称当作枚举值。
- 验证：新增 schema 暴露与枚举校验测试；后端定向 **110 passed**，前端 **46 passed**，`scripts/verify.sh` **30 / 0 / 0**；正式服务重启 PID `187496`，`/api/health` 200。


## 2026-12-18 20:06:01 +08:00 · 统一工具层契约

- 修改位置：`backend/app/tools/agent.py`、`backend/app/graph/agent_tools/__init__.py`、`backend/app/graph/agent_tools/course.py`、`backend/app/graph/agent_tools/learning.py`、`backend/app/graph/assistant_planning.py`、`backend/app/graph/assistant_planner.py`、`backend/app/graph/assistant_graph.py`、`contracts/assistant.schema.json`、`backend/tests/test_agent_tools.py`、`backend/tests/test_agent_tool_inventory.py`、`backend/tests/test_assistant_planning.py`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：工具名称、公共 I/O、模型可见说明和 Pydantic 校验此前分属四处维护；组员的工具清单测试只保护启用集合，模型无法从手写说明得知 `distribution` 的规范枚举，导致填 `t` 后静默空结果。
- 修改内容：`ToolSpec` 增加 description/use_when/avoid/scope/evidence_policy/output_kind 元数据并可自描述；`compact_json_schema` 递归保留嵌套 `$defs/$ref/anyOf`；注册表生成 `contract_cards()` 并在生产构建时执行 `validate_contracts()`；规划器 `allowed_tools` 改为直接消费注册表契约卡，删除手写 `TOOL_CAPABILITY_CARDS`；公共 `assistant.schema.json` 的 `x-tool-contracts` 与运行时 Pydantic 参数名、必填/可选和 output_kind 对齐（修正 `query_visualization_catalog.scope` 为可选）；补充嵌套 schema 兼容测试与未完成 ToolSpec 拒绝测试。
- 验证：后端定向 **211 passed**，完整后端 **558 passed / 3 failed**（当前 `.venv` 缺 `pypdf` 的既有问题，与本次无关）；前端 **46 passed**；`scripts/verify.sh` **30 / 0 / 0**。后台服务重启在当前环境策略下被拦截，当前进程 PID `187496` 仍为旧进程；需手动重启正式服务后再做最终在线复测。


## 2026-12-18 20:14:04 +08:00 · 思考过程改为过程内部独立折叠

- 修改位置：`frontend/components/agent-chat.js`、`frontend/features/assistant/conversation.js`、`frontend/features/assistant/events.js`、`frontend/features/assistant/state.js`、`frontend/features/assistant/index.js`、`frontend/features/assistant/styles.css`、`frontend/tests/assistant-trace.test.js`、`frontend/tests/formal-pages.test.js`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：用户澄清问题是“展开外层过程后，内部思考内容没有自己的折叠入口”，不是外层过程缺少折叠文字。
- 修改内容：撤销外层过程 summary 上的 `收起/展开` 文案，恢复为只保留箭头；为过程内部的“思考”步骤增加独立 `details` 和折叠小箭头；思考进行中默认展开并显示 2 行滚动 ticker，`node.end(reasoning)` 或首个正文增量时自动设为收起；用户重新展开外层过程后，思考内容保持收起，点击内部箭头才展开完整文本；隐藏思考正文时显示静态“思考”状态行，不显示无内容箭头；增加 `reasoning.open` 状态投影和对应测试。
- 验证：`node --test frontend/tests/*.test.js` **46 passed**；`scripts/verify.sh` **30 / 0 / 0**；后端未再修改。正式服务前端为静态文件，刷新页面即可加载；后端统一工具契约改动仍需手动重启当前进程 PID `187496` 后生效。


## 2026-12-18 21:12:14 +08:00 · 调整思考步骤箭头位置与工具行样式

- 修改位置：`frontend/components/agent-chat.js`、`frontend/features/assistant/styles.css`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：用户要求把思考步骤的折叠小箭头移到右侧，并让思考步骤的字体和形式与其他工具步骤一致。
- 修改内容：思考步骤内部文字改为“思考 + 状态 + 右端小箭头”，状态使用 `margin-left:auto`；移除思考标签特殊颜色和内部 summary 的悬浮底色，使其与工具行共享同一字号、颜色、圆点和缩进；外层过程条仍只保留原箭头。
- 验证：`node --test frontend/tests/*.test.js` **46 passed**；`scripts/verify.sh` **30 / 0 / 0**。


## 2026-12-18 21:18:00 +08:00 · 思考行去掉重复文字并左对齐

- 修改位置：`frontend/components/agent-chat.js`、`frontend/features/assistant/styles.css`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：思考行同时显示左侧“思考”标签和右侧“正在思考/思考已完成+箭头”，文字重复，且箭头离状态文字过远。
- 修改内容：移除思考行左侧的重复“思考”标签；思考行只保留“正在思考”或“思考已完成”状态文字，箭头紧跟文字右侧，整体左对齐；状态文字字号提升到与工具行相同的 `--font-size-sm`，移除右边距自动推开逻辑。
- 验证：`node --test frontend/tests/*.test.js` **46 passed**；`scripts/verify.sh` **30 / 0 / 0**。


## 2026-12-18 21:23:00 +08:00 · 思考状态行与工具行顶部对齐

- 修改位置：`frontend/features/assistant/styles.css`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：截图显示思考步骤的绿色状态点高于文字，原因是对思考 `summary` 使用了垂直居中，而工具行是顶部行内对齐。
- 修改内容：将思考 `summary` 的 `align-items` 从 `center` 改为 `flex-start`，与工具行共享相同行高和顶部对齐；思考小箭头增加微小顶部偏移以跟随文字基线；状态点与文字现在在同一行上。
- 验证：`node --test frontend/tests/*.test.js` **46 passed**；`scripts/verify.sh` **30 / 0 / 0**。

## 2026-12-18 23:34:00 +08:00 · 工具输出契约、兼容性锁与过程阶段化

- 修改位置：`backend/app/tools/agent.py`、`backend/app/tools/contract_compat.py`、`backend/app/graph/agent_tools/course.py`、`backend/app/graph/agent_tools/learning.py`、`contracts/locks/agent-tool-contracts.lock.json`、`backend/tests/test_agent_tool_inventory.py`、`backend/tests/test_agent_tools.py`、`frontend/components/agent-chat.js`、`frontend/features/assistant/{state.js,events.js,conversation.js,index.js,styles.css}`、`frontend/tests/{assistant-trace.test.js,formal-pages.test.js}`、`frontend/components/README.md`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B-Agent调优记录.md`、`data.md`
- 修改原因：补齐工具输出侧契约，避免注册成功但返回结构不一致；把重规划从平铺思考/工具轨迹提升为可观测阶段，并保留多轮计划历史。
- 修改内容：7 个启用工具增加 Pydantic 输出模型，执行层校验模型视图并生成完整 `output_schema`；增加基线锁与破坏性变更比较器；前端过程条按规划/工具调用/重规划/后续工具/最终回答分段，重规划显示原因与调整，思考嵌套在最终回答并保留独立折叠与 ticker；记录计划轮次与历史兼容归一化。
- 验证：后端完整回归 561 passed / 3 failed（3 条为 `.venv` 缺少可选 `pypdf` 的既有 RAG PDF 用例）；前端 node --test 49 passed；`scripts/verify.sh` 30 / 0 / 0；未自动截图，待人工刷新正式页确认视觉与折叠交互。

## 2026-12-19 02:16:54 +08:00 · 固定学习助手消息气泡最大宽度

- 修改位置：`frontend/features/assistant/styles.css`、`frontend/tests/formal-pages.test.js`、`data.md`
- 修改原因：工具阶段文字变化时，助手消息容器宽度随内容收缩/增长，导致聊天气泡在过程展开与切换期间出现横向弹动。
- 修改内容：为 `.agent-message--assistant .agent-message__main` 显式固定为 `min(86%, 920px)` 宽度和最大宽度，使助手气泡始终按允许的最大宽度占位；过程条和内容仍可正常纵向展开/折叠。
- 验证：`node --test frontend/tests/*.test.js` 49 passed。未自动截图，待人工刷新正式页确认工具调用期间气泡左右边界不再变化。

## 2026-12-19 03:09:13 +08:00 · 错题入口收口、练习页统一与知识点图谱重构

- 修改位置：`frontend/index.html`、`frontend/styles/{app.css,pages.css}`、`frontend/features/{home,practice,wrong,knowledge}/`、`frontend/preview/{shell.html,journey.html}`、`frontend/tests/`、`backend/app/api/knowledge.py`、`backend/app/learning/catalog.py`、`backend/tests/test_api_knowledge.py`、`contracts/knowledge.schema.json`、`docs/{02-系统设计.md,03-架构总览.md,04-契约层说明.md,08-用例视图.md}`、`scripts/verify.sh`、`data.md`
- 修改原因：错题页面已并入练习页，侧边栏和内部入口仍保留旧一级页；练习页宽度、边距和标题未与其他全高页面统一；知识点页缺少清晰标题、图谱浏览和节点完整学习信息，原有 RAG/公式/上溯内容堆叠且暴露内部编号。
- 修改内容：移除正式及预览侧边栏“错题本”，保留 `#/wrong` 兼容重定向并把首页入口改为 `#/practice?view=wrong`；练习页和知识点页接入全高 page mode，统一 1040px 内容宽、32px 页边距和 22px 吸顶标题；练习页改为单标题 +“刷题/错题复习”双标签，错题复习只渲染页内内容并保留 `kc` 过滤；知识点页新增“知识图谱/教材检索”双标签，默认展示确定性分层的 83 节点 SVG 完整依赖图，支持全图/聚焦前后 2 层、缩放、适应画布、重置、拖动平移、节点高亮和“按错题定位”，右侧展示直接/全部前置、直接后续、相关公式、课程证据和练习入口；新增 `GET /api/knowledge/formulas?kc=` 只读接口与 `knowledge.schema.json` v1.4，更新三处公开路径计数为 42 条唯一 path / 50 个 method+path。
- 验证：前端 `node --test frontend/tests/*.test.js` **54 passed**；后端完整回归 **563 passed / 3 failed**（3 条均为 `.venv` 缺少可选依赖 `pypdf` 的既有 `test_rag_local.py` 用例）；`scripts/verify.sh` **30 / 0 / 0**（含知识契约 64 条 examples 与 42 条 path 覆盖）。未自动截图，待人工在 1280 / 900 / 390px 验证侧边栏、练习双标签、知识点全图/聚焦、节点详情和“按错题定位”。

## 2026-12-19 15:06:50 +08:00 · 案例、练习与知识点页统一为可视化页操作结构

- 修改位置：`frontend/features/cases/index.js`、`frontend/features/practice/{index.js,wrong-review.js,styles.css}`、`frontend/features/knowledge/{index.js,styles.css}`、`frontend/features/wrong/styles.css`、`frontend/styles/pages.css`、`frontend/tests/{cases.test.js,formal-pages.test.js}`、`data.md`
- 修改原因：案例库、练习页和知识点页的范围切换按钮与搜索框排布和概率可视化页不一致；练习页筛选框仍包在卡片中，错题视图也维护了第二套筛选逻辑。
- 修改内容：新增共享 `.page-action-tabs` 两列移动端响应式按钮栏；案例库增加“课程案例 / 我的案例”两个按钮、独立搜索栏和“我的案例”显式空状态，并支持 `tab=course|mine`；练习页改为单标题 +“刷题 / 错题”按钮 + 公共知识点搜索栏，错题视图只负责错题分组内容，不再重复渲染筛选卡片；知识点页改为标题、范围按钮、知识点搜索栏和下方内容的统一顺序，保留“知识图谱 / 教材检索”功能。
- 验证：`node --test frontend/tests/*.test.js` **54 passed**；`scripts/verify.sh` **30 / 0 / 0**。未自动截图，待人工确认三页按钮与搜索栏间距、按钮主次状态以及 1280 / 900 / 390px 下的换行布局。
