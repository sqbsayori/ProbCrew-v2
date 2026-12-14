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
