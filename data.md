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