# D3-B · Agent 模式实测问题与调优记录

> 记录日期：2026-12-16
> 关联：`docs/第四阶段D3-B个性化综合学习助教计划.md` §D3-B6.8、`content/eval/assistant/cases.json`、`scripts/assistant_eval.py`
> 范围：Agent 模式（`ASSISTANT_MODE=agent`、`ASSISTANT_PLANNER_MODE=guided`）。legacy 已冻结，不再作为优化对象。

## 1. 本轮验证范围

- 在线评测：48 条（`--live`），模型 `deepseek-flash`，DeepSeek 端点，planner `guided`；报告在 `output/assistant-eval-live.json`（运行时产物，不入库）。
- 手动验证：6 句，覆盖正常交流、课程证据、案例、混合任务、口语化混合、隐藏语义。
- 架构与问题落点见下图（红 = P0 真实坏体验，橙 = P1 目标差距；角标标在发生问题的节点或工具上）。

![Agent 编排架构与问题标记](assets/agent-orchestration-issues.svg)

## 2. 实测读数

| 类别 | 通过 | 说明 |
|---|---:|---|
| 正常交流 | 10/10 | 4 条 target（你是谁 / 介绍一下你自己 / 你能做什么 / 再见）live 回答正常 |
| 调用工具 | 11/12 | 缺 `tool_12`（课程章节地图） |
| 混合任务 | 3/8 | 5 条 contract 失败 |
| 口语化混合 | 2/8 | 6 条 target 全部未达标 |
| 隐藏语义 | 4/10 | 1 条 contract + 5 条 target 失败 |
| **合计** | **30/48（62.5%）** | **contract 26/32 · target 4/16** |

contract 失败：`mix_03`、`mix_05`、`mix_06`、`mix_07`、`mix_08`、`hid_02`。
target 仅 `chat_07`～`chat_10` 通过 live：回答正常，但仍走 `clarification` + 1 次规划模型（4–7 秒）。

## 3. 问题清单与根因

### P0-1 学情快照：错题重复 + 截断（手测 #5）

- 落点：`backend/app/graph/agent_tools/learning.py` 的 `get_learning_snapshot` / `_wrong_view` / `_bounded_snapshot_model`；数据来自 `store.wrong_page`。
- 现象：`prob_classical_dice_002` 同一题出现 3 次；1450 字上限把快照截成 1–2 条并置 `truncated=true`；回答直接说“返回结果有截断，不是全量记录”。
- 根因：`wrong_page` 按“每次作答”返回，同一道题重复计行；截断先于去重发生；`truncated` 语义混用。
- 建议：按 `item_id` 去重（保留最近时间 + 累计错误次数），去重后再判断是否仍有更多题；只有确实还有未展示的不同题目才 `truncated=true`；`stem` 保持短摘要。

### P0-2 案例目录：整句 / 简称导致 0 命中（手测 #3）

- 落点：`query_case_catalog`（`agent_tools/learning.py` 的 `_kc_id`、`_clean_catalog_query`）→ `learning/cases.py:case_catalog` 严格子串匹配 → `assistant_planning.continuation_calls`（唯一命中才续接 `get_case`）。
- 现象：`打开贝叶斯案例看看详情` → `query_case_catalog` 收到整句、返回 0 条；没有 `get_case`；回答“未检索到可用案例条目”。
- 根因：知识点名是「贝叶斯公式」，与「贝叶斯案例」不匹配；`_CATALOG_FILLERS` 缺少「打开 / 查看 / 看看 / 详情 / 具体内容」；`case_catalog` 只做 title/hook/summary/concept_ids 子串匹配。
- 建议：补填充词；支持知识点简称匹配（如「贝叶斯」→ `kc_bayes_formula`）；清洗后仍为空且匹配到唯一可行候选时允许唯一命中；保持「唯一命中 → `get_case`」续接与右栏打开。

### P0-3 观察截断被算作「能力未完成」（mix_03 / mix_08）

- 落点：`assistant_planning.merge_observations`（3000 字预算）→ `assistant_graph._missing_for_state`（把 `truncated` 加入 `missing`）→ `compose`（`status = partial if stream_error or missing else ok`）。
- 现象：3 个工具都成功、verify 通过、回答完整，但 `done.status=partial`；回答里出现“missing 显示部分工具结果被上下文预算截断”。
- 根因：观察截断与未完成意图混在 `missing` 里；前端对 `partial` 会提示“本轮只完成了部分能力”。
- 建议：`missing` 只放真正未完成的意图；截断以观察 `warnings` 传给 compose（模型可自然说明）；状态保持 `ok`；同时评估观察预算/压缩（单工具 ≤1500 × 3 已超过 3000）。

### P0-4 检索 0 命中 → verify 清空回答（mix_05/06/07、col_01、hid_09）

- 落点：`plan` 的 `deterministic_calls`（整句消息直接作为 `search_course_evidence.query`）→ `search_course_evidence` → `observe.pending_intents`（只按工具是否 `ok` 判完成，不看 0 命中）→ `verify`（`course_question` 且无允许证据 → `status=empty`、清空 answer）。
- 现象：`解释公式并准备测验`、`打开案例并解释公式`、`复习时先看学情再找证据`、`我最近概率老是丢分…`、`我做题老是漏掉样本空间…` → 检索 0 命中 → 回答被清空。
- 根因：查询未归一化；0 命中不触发重规划或澄清；verify 选择清空而不是可读降级。
- 建议：调用前做 `rewrite_query` / 知识点抽取并带 `kc_ids` 过滤；0 命中时允许一次 replan 或追问澄清（“你指的是哪个公式？”）；verify 对无证据课程问题给可读降级而不是静默清空。

### P0-5 规划器无工具 finalize 导致空回答（hid_02 抖动）

- 落点：`plan` 的 guided 模型规划路径 → `validate_decision` → `compose` / `verify`。
- 现象：`老师上课说那个反推的公式我老混，帮我理一下` 全量跑时 `planners=1;tools=0;status=empty`；单跑时 planner 自己把 query 改写成「贝叶斯公式 逆概率 反推 全概率公式 区别」→ 3 命中 → `ok`。
- 根因：actionable 意图且允许工具非空时，planner 返回 `finalize` + 空工具仍能通过校验；无观察 → verify 清空。
- 建议：`validate_decision` 增加 `finalize_without_tool_for_actionable_intent` 一类错误；拦截后回退 `direct_decision` 或再规划一次；必要时将「反推 / 逆概率」纳入确定性同义词。

### P1-1 口语化混合：规则只命中单意图 → 工具白名单缺项

- 落点：`assistant_planning.detect_intent_candidates` → `allowed_tool_names(guided)`。
- 用例：`col_01`、`col_02`、`col_03`、`col_04`、`col_07`、`col_08`、`tool_12`。
- 表现：规则只识别出 `learning_status` 或 `course_question`，`allowed_tools` 随之收窄，planner 看不到另一件事的工具；手测 #5 中模型因此改写成 Python 代码画图。
- 建议：扩充口语同义词（图 / 画 / 长啥样 → visualization；练 / 测我 → checkpoint；例子 / 筛查题 → case；丢分 / 哪不行 / 离及格 → learning_status；课程地图 → `get_course_map`）；并评估 P1-2 的委托策略。

### P1-2 `clarification` 候选没有工具权限

- 落点：`requires_model_planner`（clarification → True）→ `allowed_tool_names`（`CANDIDATE_TOOLS["clarification"] = ()`）→ `validate_decision`（`tool_outside_candidates`）。
- 用例：`tool_12`、`hid_03`、`hid_04`、`hid_05`、`hid_08`。
- 建议：clarification / 低置信候选时允许 planner 在只读工具内选择（仍守单轮 3 次、总 5 次、Pydantic 校验与审计）；确实无法判定时再 clarify。

### P1-3 身份 / 寒暄仍经规划模型

- 落点：`detect_intent_candidates`（你是谁 / 介绍一下你自己 / 你能做什么 / 再见 → clarification）→ `requires_model_planner` True。
- 用例：`chat_07`～`chat_10`。live 回答正常，但多 1 次模型调用，4–7 秒（普通问候约 1.1 秒）。
- 建议：确定性会话分支（身份 / 能力 / 告别）直通 compose，不进 planner。

## 3.1 工具层修复进展（2026-12-16，第一轮）

本轮只改工具层（P0-1、P0-2、P0-4 的工具层部分），编排层问题（P0-3、P0-5、P0-4 的 replan/verify、P1-1～P1-3）保持不变。

| 问题 | 修改位置 | 修改内容 | 验证 |
|---|---|---|---|
| P0-1 学情快照 | `backend/app/learning/store.py`（`count_wrong_attempts`）、`backend/app/graph/agent_tools/learning.py`（`_unique_wrong_items`、`_wrong_view`、`_bounded_snapshot_model`） | 错题按 `item_id` 去重（保留最近一次作答，新增 `wrong_count` 累计错误次数），翻页直到拿满 limit+1 个不同题目；`truncated` 只在还有更多不同题目未展示时置位；快照裁剪只在真的裁掉条目时标截断 | 实时快照 3 条不同错题（错误次数 4 / 2 / 1），模型视图 1219 字、ok；新增 1 条回归用例 |
| P0-2 案例目录 | `backend/app/graph/agent_tools/learning.py`（`_CATALOG_FILLERS`、`_CATALOG_GENERIC_WORDS`、`_catalog_kc_aliases`、`_kc_id`、`_clean_catalog_query`）、`backend/app/learning/cases.py`（`case_catalog` 按 token 全部命中） | 清洗「打开 / 查看 / 看看 / 详情」等口语词与通用词；知识点别名匹配（「贝叶斯」→ `kc_bayes_formula`，别名限 3 字以上防误伤）；多词查询按 token 全部命中 | 在线 `tool_11`「打开贝叶斯案例看看详情」工具轨迹变为 `query_case_catalog → get_case`，`status=ok`，回答给出案例概览与 5 个步骤；新增 1 条回归用例 |
| P0-4 检索降级（工具层） | `backend/app/graph/agent_tools/course.py`（`_fallback_evidence_query`、`_fallback_hits_match_headings`、`search_course_evidence`） | 原句 0 命中时去掉对话噪声做一次保守降级检索，只接受标题路径里真的出现该术语的命中；新增 `warnings: query_fallback_applied` 与 `query_fallback` 字段；未通过标题校验仍保持 empty | 在线 `hid_09` 由 `empty` 变为 `ok`（检索到 §2 样本空间、随机事件）；`mix_05`「解释公式并准备测验」仍为 `empty`（不制造假证据）；新增 2 条回归用例 |

回归读数：`backend/tests/test_agent_tools.py` 19 passed（新增 4 条）；完整后端 498 passed；`scripts/verify.sh` 29 / 0 / 0；离线评测 contract 32/32、target 0/16 不变。在线定点复跑 7 条：`tool_11` 已续接 `get_case`、`hid_09` 由 empty→ok、`col_03` 错题去重成功（3 条不同错题 + 错误次数）但未调可视化工具仍属 P1-1、`mix_05` 仍 empty 属编排层 P0-4 的澄清/降级部分。

## 3.2 手测复盘：引用校验误拒会话已知资源（2026-12-16，第二处修复）

手测截图结果：

- 「打开贝叶斯案例看看详情」正常：工具轨迹 `query_case_catalog → get_case`（2 次调用），回答给出「已找到案例：贝叶斯公式」与案例概览——P0-2 工具层修复生效。
- 「先把错题捞出来看看，再给我整个泊松的图」出现「回答未通过课程引用校验，不能作为有依据的课程回答展示。」（`audit: turn_55ec266b024d ... status=citation_rejected:ok`）。

根因：

- `assistant_graph.verify` 的 `allowed_resources` 只含**本轮**工具返回的 `resource_ids`；但模型上下文包含上一轮会话摘要/历史（摘要 `resource_ids` 与历史消息中有上一轮合法打开过的 `case_bayes_screening`）。
- 模型偶发在回答里复述上一轮的合法资源 ID（例如“之前打开的案例 `case_bayes_screening`”）时，被 `invalid_resources` 判成“本轮工具结果之外的资源标识”，整段回答被清空并显示引用校验失败。用同一会话摘要/历史复跑 8 次均通过，属于偶发生成。
- 次要：前端对所有 verification 失败都显示同一句「回答未通过课程引用校验…」，与真实原因（历史资源 ID / 缺课程证据）不符。

修复：

- `backend/app/graph/assistant_graph.py`：`verify` 的 `allowed_resources` = 本轮工具 `resource_ids` ∪ 会话摘要 `resource_ids` ∪ 最近 24 条历史消息里出现过的资源 ID；**本轮新出现但会话中不存在的资源 ID 仍拒绝**；新增 `assistant.verify` 审计行（`turn_id`、`status`、`reason` 代码：`ok` / `invalid_citation` / `invalid_resource` / `missing_evidence`，不含内容）。
- `frontend/features/assistant/conversation.js`：`citation_rejected` 提示优先显示 `verification.report` 失败检查的 `detail`，没有 detail 才回退原兜底文案。

验证：

- `backend/tests/test_api_assistant.py` 16 passed（新增 2 条：会话已知资源允许复述；会话外新资源仍拒绝）；完整后端 500 passed；前端 40 passed；`node --check` 通过；`scripts/verify.sh` 29 / 0 / 0。
- 正式服务重启（PID `101452`，agent/guided，`/api/health` 200）；在线复跑 `tool_11`（status ok，2 工具）与 `col_03`（status ok，不再 citation_rejected）；审计新增 `assistant.verify reason=ok status=passed`。

## 3.3 手测复盘：错题表格里的 ID 与行内公式渲染（2026-12-16）

截图（「先把错题捞出来看看，再给我整个泊松的图」修复后正常显示）仍有两个显示问题：

- 错题表第一列的 `prob_classical_dice_002` 被显示成斜体、下划线丢失，反引号显示成引号；第二列 `\(X\) 的分布列为 \(P(0)=0.2,\ldots\)` 原样露出反斜杠。
- 正文直接写出内部字段名 `wrong_questions.truncated = true` / 「仅从当前返回字段看」。

根因：

- `frontend/components/evidence.js` 的 `renderTableCell`：单元格无中文且含 `_`、`^`、`=` 时一律当数学交给 KaTeX —— 带反引号的 ID 也被当成数学（`_` 变上下标、反引号变引号）；含中文且用 `\(...\)` 的单元格直接 `txt()` 原样显示。`renderMathFragment` 本身已支持 `\(...\)` / `\[...\]`，只是表格单元格没走它。
- `assistant_graph.compose` 的系统提示词没有要求把内部字段名翻译成自然语言。

修复：

- `renderTableCell`：遇到反引号、`**`、`$`、`\(`、`\[` 一律走 `renderMathFragment`（行内代码 + 行内公式 + 加粗）；无分隔符的纯文本仅在含 `=`、`^` 或 LaTeX 命令（`\frac`/`\sum`/`\int`/`\sqrt`/`\text`）时才按数学渲染，纯 ID 的下划线保持字面量。
- compose 提示词补充：把 `wrong_questions`、`truncated` 等内部字段名翻译成自然语言（如「还有更多错题未展示」），不直接写出字段名或 JSON 键。

验证：前端 `node --test` **41 passed**（新增 1 条静态用例）；`node --check` 通过；后端 **500 passed**；`scripts/verify.sh` **29 / 0 / 0**；正式服务重启（PID `108588`，agent/guided，`/api/health` 200）。

## 3.4 编排层修复：检索零命中触发重规划 + 截断不再判 partial（2026-12-16）

改动位置：`backend/app/graph/assistant_planning.py`（`pending_intents` 新增 `evidence_refs` 参数；`PLANNER_SYSTEM_PROMPT` 补 replan 指引；`planner_messages` 新增 `replan_context`）、`backend/app/graph/assistant_graph.py`（`observe` / `_missing_for_state` 传 `evidence_refs`；`_missing_for_state` 不再把 `truncated` 计入 `missing`；重规划分支传 `observations + replan` 给规划模型；`verify` 对 clarification 回答不再强求课程证据）。

- **P0-4（重规划）**：`search_course_evidence` 执行 `ok` 但零命中（`evidence_refs` 为空）不再视为完成 → `observe` 判 pending → `need_replan` → `decide` 回 `plan` → 规划模型带 `observations` 与 `replan{"reason","pending"}` 重新规划（改写查询 / 换候选工具）；仍无法确定时用 `clarify` 提具体问题，clarification 回答可通过 verify。
- **P0-3（截断解耦）**：观察截断只留在 `observations[0].truncated` 供模型自然说明，不再进入 `missing`；`compose` 的 `partial` 只由真正未完成的意图或流式错误决定。

验证读数：

- 离线：`test_assistant_planning.py` 41 passed（新增 2 条：零命中算 pending；replan payload 含 observations/replan）；`test_api_assistant.py` 19 passed（新增 3 条：空检索→重规划→补证成功；截断观察 compose 仍 ok；clarification 通过 verify）；完整后端 **505 passed**；`scripts/verify.sh` **29 / 0 / 0**。
- 在线定点（`--live`，deepseek-flash）：
  - `mix_03` / `mix_08`：由 `partial` → **`ok`**（截断不再误判）。
  - `mix_05`「解释公式并准备测验」：由 `empty` → **`ok`**；重规划 1 次后模型追问「你想让我解释哪一个公式？请给出公式名称…」（planners=1, replans=1）。
  - `col_01`：触发重规划（`search_course_evidence → get_course_map → search_course_evidence` 重搜）status ok；仍缺 `get_learning_snapshot`，属下一步 P1-1（规则漏 `learning_status/checkpoint` 意图）。
- 正式服务重启：PID `106228`（agent/guided），`/api/health` 200。

## 3.5 规划节点（plan）设计图

![Agent 规划节点设计图](assets/agent-plan-node.svg)

图中覆盖：plan 的输入、`detect_intent_candidates` 10 个意图与 actionable 划分、`planner_mode` 与 `requires_model_planner`、`CANDIDATE_TOOLS` 白名单映射、四路决策来源（`continuation_calls` / `direct_decision` / 首轮模型规划+修复 / 重规划 replan）、`validate_decision` 七条校验、`PlannerDecision` 六个字段与 `plan` 输出状态/事件、与 `act → observe → decide` 的回路及预算上限，以及底部待优化的三处规划边界（P1-1/P1-2、P0-5、P1-3）。

## 3.6 规划节点改造前后拓扑对比

![规划节点改造前后拓扑对比](assets/agent-plan-before-after.svg)

- **改造前**：规则候选 → `CANDIDATE_TOOLS` 白名单门禁 → 四路决策（continuation / direct / 规划模型 JSON+修复 / replan）→ `pending_intents` 记账循环 → compose 再调一次模型；每次 `search_course_evidence` 都发 evidence artifact；无对话信号。
- **改造后（建议）**：入口按 endpoint 分双轨——无模型走规则综合工具检索（0 模型调用，产物正常展示）；有模型先算 `conversation_signals`（零模型调用），高置信走快道（寒暄/身份 1 次模型调用；明确工具任务 1–2 工具 + 1 次模型调用），其余走模型道（一次 function-calling 返回 `tool_calls | clarify | final`；无工具 1 次模型调用、有工具 2 次、证据不足重试 ≤3 次）；工具默认 ≤2、硬上限 3，模型轮次 ≤3，观察 ≤3000 字。
- **呈现策略合并**：`suggest` 与 `open` 合并为单一 `visible` 级——案例/可视化只挂 1 张资源卡，点击才打开右栏、不自动打开；`internal` 工具（证据/上下文/地图/学情）不再挂产物卡，仅行内引用可点开 + 轨迹折叠。主动推荐受 `repeat/confusion` 信号与频控约束。
- **移除**：`strict/guided/adaptive` 三档（仅保留 `strict` 回退）、独立规划 JSON + 修复、`pending_intents` 记账与 replan 循环、规则白名单门禁。

## 3.7 规划节点 Phase 1 实施记录（2026-12-16，分支 `codex/agent-plan-optimization`）

分支与提交：先在 `main` 提交基线 `38eb320`，再开分支；分支首个提交 `08a5b71` 把 evidence artifact 条数收口到 3 条；其余规划节点 Phase 1 改动见本分支后续提交。

改动内容：

- **双轨入口**：无模型（endpoint 为空）只走规则 `direct_decision → 工具（≤3）→ 确定性摘要/产物`（0 模型调用、不 replan）；有模型走快道或模型道。
- **快道**：规则高置信且未触发主动推荐信号 → `direct_decision` →（0–2 工具）→ `compose` 1 次模型调用；身份/能力/寒暄/告别（你是谁、介绍一下你自己、你能做什么、再见）确定性映射 `conversation`/`greeting`，不进规划模型。
- **模型道**：`allowed_tools` 放开为全部 7 个只读工具（`guided`/`adaptive` 统一；`strict` 保留确定性回退）；规则候选只作 hints；规划器 intent 不再要求来自规则候选，但仍须在 10 枚举内。
- **validate_decision 不变量**：工具注册表/schema/数量/去重、clarify 必填问题、`finalize_without_tool_for_actionable_intent`（actionable 意图未完成必需工具或证据仍为 0 命中时禁止 finalize）、`duplicate_prior_tool_call`（重规划不得重复已执行 name+args）、`dropped_pending_intent`（重规划不得丢掉仍 pending 的 actionable 意图，clarify 例外）。
- **预算**：`MAX_TOOL_CALLS=3`（默认提示 ≤2）、`MAX_REPLANS=1`、`MAX_PLANNER_MODEL_CALLS=2`（典型模型调用：无工具 1 次、有工具 2 次、含一次修复/重规划 ≤3 次）。
- **零命中与降级**：检索零命中算 pending → 最多 1 次 replan（带 observations + replan{reason,pending} 与改写查询提示）；`learning_plan` 只要求检索工具执行、不要求命中；仍无课程证据时 compose 返回可读追问（status ok，`degraded=True`），verify 放行该确定性降级；澄清回答免证据。
- **对话信号 `conversation_signals`（零模型调用）**：`focus_kcs / repeat_same_kc_4turns / confusion / last_suggested / proactive_budget`；`proactive_budget=allowed` 仅在 repeat≥2 或 confusion 且距上次主动推荐 ≥3 轮时成立，否则 cooldown/off；`proactive_budget=allowed` 会禁用快道、交给模型道决定是否主动推荐（最多 1 个案例优先→可视化，必要时 1 次 `get_learning_snapshot(kc_ids=focus, limit=3)`）。`last_proactive_turn` 持久化到会话摘要（`SUMMARY_KEYS` 新增该内部字段），由 `act` 的 `proactive_recommended` 触发写入 `finalize`。
- **呈现策略（internal / visible）**：evidence artifact 不再在消息内渲染证据卡，改为「查看引用证据（N 条）」链接，点击才在右栏证据页打开（支持一次打开多条 evidence tab）；案例/可视化/资源目录保持一张资源卡（suggest 与 open 合并为 visible），点击才打开右栏、不自动打开；工具轨迹仍为折叠摘要。
- **评测指标**：`scripts/assistant_eval.py --live` 每条新增 `tool_calls / plans / replanned / artifacts / visible_resource_cards`，汇总新增 `avg_tool_calls / visible_resource_cards / avg_latency_ms`。

验证读数：

- 离线：`scripts/assistant_eval.py --strict` → **48/48（100%）· contract 48/48 · target 0/0**；原 target 15 条及补齐后的 `hid_09` 均已升为 contract。
- 在线全量（deepseek-flash）：改造前 **30/48（contract 26/32 · target 4/16）** → 改造后 **48/48（contract 32/32 · target 16/16）**；`avg_tools 1.58`（48 条合计），48 条中仅 8 条出现用户可见资源卡（都是明确请求可视化/案例或触发推荐），普通问答 `visible_cards = 0`。
- 后端 `pytest`、`node --test frontend/tests/*.test.js`、`node --check`、`scripts/verify.sh` 见提交前最终回归记录。

无模型规则缺口已补齐（`hid_09`“我做题老是漏掉样本空间，帮我看看问题在哪”）：新增 `CONCEPT_DIAGNOSIS_TERMS`，当“具体概率术语 + 概念性错误线索 + learning_status”同时出现时，保留 `learning_status` 为主任务并追加 `course_question` 次级意图，直接规划 `get_learning_snapshot + search_course_evidence`；泛化“不懂”等词仍不硬判为课程问题。离线 `hid_09` 已由 GAP 转为 PASS，因规则缺口关闭已按测评纪律升为 `contract`，当前无遗留 `target` 差距。

## 3.8 长会话工具调用被误判为“模型不可用”修复（2026-12-16）

- **现象**：设置页模型自检（`/api/model/ping`）正常，但在连续多轮会话后，「条件概率的定义是什么」「泊松分布的期望怎么算」「我目前哪里薄弱」等工具调用问题反复显示“当前模型不可用，已切换为课程检索”，正文只剩确定性工具摘要。
- **根因**：`context_manager` 按 token 预算保留 24 条历史消息、会话摘要与工具观察，`compose` 的单条 JSON 用户消息可增长到 **10,304 字符**；而 `tools/llm.py` 的单条消息硬上限是 **8,000 字符**。请求在本机构造阶段即被 `_check_messages` 判为 `invalid_request`，实际没有发到模型；`compose` 只对 `stream_unavailable / invalid_response` 做非流式重试，没有覆盖 `model_unreachable`，前端也把所有 `model_status=unavailable` 统一显示成“模型不可用”。
- **修复**：
  - `tools/llm.py` 将单条消息字符上界调整为 `131072`，与长窗口上下文预算对齐；真正 token 预算仍由 `graph/context_manager.py` 控制。
  - `call_model_stream` 对上游 HTTP 错误按 `_code_for_status` 映射，401/403 → `model_key_invalid`、402/429 → `model_quota_exceeded`，不再全部合并成 `model_unreachable`。
  - `compose` 在流式返回 `model_unreachable` 时追加一次非流式重试；重试成功时返回 `model_status=ok`，不展示降级提示。
  - 前端新增 `model-status.js`，按 `model_error` 区分端点未配置、凭据无效、额度受限、本轮调用失败等文案，不再把可恢复的单轮失败显示成“模型不可用”。
- **验证**：
  - 用真实长会话摘要复现：修复前 compose 载荷 10,304 字符，`build_request` 报 `content 必须是 1–8000 字`；修复后同一载荷 `build_ok=true`，`status=ok`、`model_status=ok`，模型返回 989 字课程回答。
  - 后端完整 `pytest`：**523 passed**；前端 `node --test`：**43 passed**；`scripts/verify.sh`：**29 / 0 / 0**。
  - 正式服务重启（PID `127752`，agent/guided），`/api/health` 200。

## 3.9 可视化目录空结果触发模型重规划（2026-12-16）

- **现象**：「先看错题再推荐可视化」走到快道后，第一次用原句查询可视化目录返回空，界面却直接进入回答，模型只能写“个人可视化资源目前不可用，无法推荐”；它没有机会根据学情快照中的薄弱知识点调整 `query_visualization_catalog` 参数。
- **根因**：
  - `pending_intents` 只把 `search_course_evidence` 0 命中视为未完成；`visualization` 只要 `query_visualization_catalog` 执行成功就认为完成，即使 `items=[]`，`observe` 不会设置 `need_replan`，模型不会进入第二次规划。
  - 快道一次规划会同时确定 `get_learning_snapshot` 和 `query_visualization_catalog(query=原句)`，后者拿不到前者结果。
  - `query_visualization_catalog` 的 `scope=auto` 在标准目录无命中且个人资产未授权时返回 `status=personal_assets_disabled`；模型误以为整个可视化能力不可用。
  - 规划工具卡未写清 `scope=auto|standard|mine`，模型首次重规划时曾输出 `scope=teacher` 被 schema 拒绝。
- **修复**：
  - `act` 在每次工具记录中写入 `result_count`；`pending_intents` 对 `visualization` 检查所有已执行可视化查询，若均为 0 条则保持 pending，`observe` 触发一次模型 replan（`replans_used ≤ 1`）。
  - 重规划提示明确：可视化空结果时参考 `get_learning_snapshot` 的错题 `kc_ids` 与 `available_standard_kcs`，使用 `scope=standard` 和匹配的 `kc_id`/名称重查，不重复原参数。
  - `query_visualization_catalog` 在 `scope=auto|standard` 无命中时返回 `status=empty`，把 `personal_status` 与标准目录结果分离；空结果附带 `available_standard_kcs` 覆盖提示。
  - `compact_observation_data` 保留 `personal_status` 与 `available_standard_kcs`，让模型能看到“标准目录查过但无匹配”和可用覆盖范围。
- **验证**：
  - 新增后端回归：可视化空结果 pending、标准目录 `empty` 状态、空结果覆盖提示、`mix_02` 重规划后用 `kc_bayes_formula` 命中 `vizstd_bayes_disease`。
  - 后端完整 `pytest`：**526 passed**；前端 `node --test`：**43 passed**；`scripts/verify.sh`：**29 / 0 / 0**；离线评测 **48/48**。
  - 在线复跑 `mix_02`：`get_learning_snapshot + query_visualization_catalog × 2`，`plans=2`、`replanned=true`、`visible_resource_cards=1`、`status=ok`、耗时 **7684.5ms**。
  - 在线可视化子集 9 条：**9/9**，其中 8 条产生可见资源卡；正式服务已重启（PID `123624`，agent/guided），`/api/health` 200。

## 3.10 编排层统一 TaskPlan 重构（2026-12-16）

- **背景**：前面的调优把规划节点逐步修到可用，但实际仍存在“规则规划器 + 模型规划器”两套路径，以及 `pending_intents`、`continuation_calls`、`INTENT_REQUIRED_TOOLS`、`allowed_tool_names`、`need_replan` 分散维护任务语义的问题。每增加一种场景就需要在多个函数补 if，模型也会因为规则白名单或隐式完成状态而看不到真实任务状态。
- **重构目标**：规则只提供 hints；所有非纯社交任务进入同一个 TaskPlan 驱动的规划循环；有模型时使用模型 Planner Adapter，`strict`/无端点使用确定性 Planner Adapter；任务是否完成由唯一 GoalPolicy 判断；保留公开契约和前端表现。
- **核心实现**：
  - 新增 `app/graph/assistant_task.py`：`TaskPlan / TaskGoal / GoalAttempt / ToolObservation`、六类 goal 的 `GoalPolicy`、`required_tools_for`、`missing_tools`、`should_plan_again`。每个 goal 记录 `pending / satisfied / empty / blocked`，每次工具执行通过统一观察投影归并，空结果可重试，不再由调用方拼 `result_count` 特例。
  - 新增 `app/graph/assistant_planner.py`：`PlannerAdapter`、`ModelPlannerAdapter`、`DeterministicPlannerAdapter`、`PlanRequest / PlannerOutcome`。模型可使用全部 7 个只读工具，`rule_hints` 仅作提示；模型拿到 `task_plan.goals[*].missing_tools`、observations、replan pending、conversation signals。重规划校验禁止带 pending goal 的 finalize、缺失 required tool、重复同一参数调用和非法参数。
  - 重写 `assistant_graph.py` 的 `plan / act / observe / decide`：移除 `pending_intents`、`continuation_calls`、`INTENT_REQUIRED_TOOLS`、`allowed_tool_names`、`requires_model_planner`、独立快道和旧 `need_replan` 状态；纯寒暄/身份/感谢/告别由 `is_trivial_social_turn` 直接进入 compose，其余任务统一走 TaskPlan loop。预算保持 `MAX_TOOL_CALLS=3`、`MAX_REPLANS=1`、`MAX_PLANNER_MODEL_CALLS=2`、`MAX_AGENT_TURNS=6`。
  - `ASSISTANT_PLANNER_MODE` 收敛为 `strict | guided`，`adaptive` 不再接受或返回；`strict` 使用确定性 Planner Adapter，无端点自动走确定性 Adapter，有端点时成文模型仍可调用。`assistant.schema.json` / `events.schema.json` / HTTP API / SSE 帧 / 前端 / 数据库均不变（契约中 `adaptive` 枚举暂作为兼容残留）。
- **验证**：
  - 后端完整 `python -m pytest -q backend/tests`：**524 passed**
  - 前端 `node --test frontend/tests/*.test.js`：**43 passed**
  - `scripts/verify.sh`：**29 / 0 / 0**
  - 离线规则评测：**48/48**
  - 在线全量（deepseek-flash）最终：**48/48（contract 48/48）**，`avg_tools 1.58`，可见资源卡 `15`，平均耗时 `8369.4ms`
  - 正式服务重启：PID `149136`（agent / guided），`/api/health` 200
- **取舍**：统一 TaskPlan 后，工具任务首轮由模型规划（不再走旧高置信度规则快道），平均耗时较上一版约 6.8s 上升至约 8.4s；换取的是单一拓扑、规则不再限制工具、模型能看到完整目标状态和可校验的重规划。后续如压成本，应优先优化模型规划调用/缓存或快速规划通道，而不是重新引入第二套 pending 逻辑。

> §3.5、§3.6 及旧 SVG 中的双轨/白名单/pending_intents 拓扑属于历史阶段快照；现行拓扑为统一 TaskPlan 循环。

## 3.11 延迟分阶段探针与初步分析（2026-12-18）

- **背景**：统一 TaskPlan 前后，同一套 48 题在线平均耗时由 6836ms 上升到 8369ms，但现有报告只保存整题耗时，无法判断耗时来自规划模型、工具还是成文模型。
- **初步数据**：当前 48 题中，正常交流平均 1468ms、工具调用 6352ms、口语化混合 16520ms；耗时与回答字符数相关系数约 0.852，与工具数约 0.765。对 7 个只读工具做本地热态基准，中位耗时为 1.6–17.7ms，说明工具执行不是秒级瓶颈。
- **对照口径**：重构前平均回答 644 字符、8 张可见资源卡；重构后平均 754 字符、15 张可见资源卡。因此 8.4 秒不能全部解释为规划模型增加，部分来自复杂任务回答了更多内容。以上仍是全量总和与相关性分析，不能替代分阶段实测。
- **新增脚本**：`scripts/assistant_latency_probe.py` 复用在线账号与模型 Key 环境变量，记录每个 SSE 帧到达时间并计算：连接/鉴权、规划与重规划、工具墙钟与服务端耗时、成文首字等待、正文流式输出、校验收口与未归因间隔；默认跑 12 条代表性用例，报告不包含回答正文、凭据。
- **在线实测（2026-12-18，`deepseek-flash`，默认 12 条探针；该样本刻意覆盖 0–3 工具与重规划，难度偏重，均值不可直接替代全量 48 题均值）**：
  - 总耗时平均 **10208.5ms**、中位 **6768.4ms**、P90 **20135.9ms**；12/12 完成，2 条发生重规划。
  - 阶段均值：连接 `23.9ms`；规划 `2356.0ms`（23.1%）；工具墙钟 `33.0ms`（0.3%）；成文首字等待 `5886.5ms`（57.7%）；正文流式 `1885.2ms`（18.5%）；校验收口 `4.5ms`。模型相关阶段合计占 **99.2%**。
  - 最慢 `col_05` 为 31065ms（规划 4956ms、首字等待 18516ms、流式 7464ms、工具 55ms）；`hid_01` 为 20689ms（首字等待 13376ms、工具 46ms）。同一 `col_05` 前一轮复测为 22737ms，说明模型推理/输出耗时存在明显波动。
  - 直连上游流式确认：响应会先返回 `reasoning_content`，后返回正文 `content`。复杂课程问题上，首个上游增量约 355ms、首个 `reasoning_content` 约 1445ms、首个 `content` 约 5275ms、总计约 10696ms。接入前 `backend/app/tools/llm.py` 只消费 `delta.content`，忽略 `reasoning_content`，因此前端在约 5 秒内看不到任何正文增量。
- **结论修正**：回答字符数与总耗时的相关性（0.852）主要由复杂任务同时触发“更长推理 + 更长成文”造成；分阶段实测表明首要瓶颈是**规划非流式等待 + 成文首字前的模型推理等待**，正文流式输出只占约 18.5%，工具仅占 0.3%。先前优先压短回答的推断不足以解决主要等待。
- **下一步决策规则**：优先研究“成文前的可见阶段反馈”和模型推理配置（不得向用户暴露隐藏思维链，只能给通用阶段状态）；其次优化规划模型的非流式耗时与无意义重规划；最后再评估正文长度。工具暂不并行。

## 3.12 思考过程显示正式接入（2026-12-18）

- **背景**：延迟探针确认成文首字等待占平均耗时约 57.7%，上游 `deepseek-flash` 会先返回 `reasoning_content` 再返回正文；需要在不暴露隐藏推理、不污染正文与课程证据的前提下，让用户可选择查看思考过程。
- **契约与事件**：`assistant.schema.json` 升至 **v1.10**，`assistantTurnRequest` 增加可选 `show_reasoning`（默认 `false`）。复用既有 14 类事件，以 `node.start / node.delta / node.end` 且 `node="reasoning"` 表示思考步骤；`show_reasoning=false` 时仍发送开始/结束状态，但不下发思考正文。未新增 HTTP 路径、事件类型或数据库字段。
- **后端实现**：`tools/llm.py` 解析上游 `delta.reasoning_content`（兼容 `delta.reasoning`），通过独立 `on_reasoning` 回调转交，仍只把正文 `content` 作为回答；`assistant_graph.py` 的 `compose` 将思考阶段包在 `node.start/end` 中，隐藏模式过滤 `node.delta(reasoning)`，并处理首段正文、异常和空流；`AgentRuntime.show_reasoning` 由请求体传入，不进入模型上下文或会话摘要。
- **前端实现**：设置页“界面与体验”增加“显示模型思考过程”开关，偏好键 `probc v2.ui.preferences.v1` 增加 `showReasoning`，默认关闭；学习助手请求携带 `show_reasoning`。`agentToolTrace` 将工具轨迹和思考步骤合并到同一“过程”，思考进行中固定显示 2 行滚动窗口，新行向上滑出，推理结束后自动折叠为 1 行；点击可展开完整思考过程，完整内容经现有安全 Markdown/KaTeX 渲染，并标注“模型生成，仅供参考”。本地历史仅在文本实际下发时保存思考内容，隐藏模式不保存。
- **验证**：`backend/tests` 完整 **549 passed / 3 failed**（3 条为当前 `.venv` 缺少可选依赖 `pypdf` 的既有 `test_rag_local.py` 用例，与本次无关）；前后端定向回归 **131 passed**；`frontend/tests/*.test.js` **46 passed**；`scripts/verify.sh` **30 / 0 / 0**。正式服务 PID `182312`，`/api/health` 200；真实模型在线检查：`show_reasoning=false` 为 `reasoning_start=1 / reasoning_delta=0 / reasoning_end=1`，`show_reasoning=true` 为 `reasoning_start=1 / reasoning_delta=46 / reasoning_end=1`，两者 `status=ok / model_status=ok`。待人工验证视觉与交互：设置打开/关闭、`正在思考…` 状态、2 行滚动、推理结束自动折叠及刷新后历史显示。

## 3.13 折叠入口与 t 分布可视化查询修复（2026-12-18）

- **问题一：外层过程与内部思考的折叠粒度不一致**：正式过程条打开时，里面一大段思考过程会跟着展开；用户实际需要的是“过程”本身仍按原样式折叠，展开过程后“思考”作为独立项再折叠。修复：撤销过程 summary 上的 `收起/展开` 文字，外层恢复为只保留折叠箭头；过程内部增加独立的 `agent-tool-trace__thinking-details` 小箭头并紧跟状态文字左对齐；思考行只显示“正在思考 / 思考已完成”+箭头，不再重复“思考”标签，且与工具行保持相同字号、颜色和顶部对齐；思考中默认展开并显示 2 行 ticker，收到 `node.end(reasoning)` 或首个正文 `node.delta` 时自动设为收起；之后展开外层过程时，思考内容保持收起，用户点击内部小箭头才展开完整思考。隐藏思考正文时显示静态“思考”状态行，不显示无内容的小箭头；无工具且隐藏模式仍不渲染空过程块。
- **问题二：t 分布图无法命中**：真实请求显示模型先传 `distribution="t"`，目录只认 `student_t`，返回空；后续同一句包含“贝叶斯公式”时，又同时叠加 `distribution=student_t` 与从整句推断出的 `kc_bayes_formula`，两个硬过滤条件交集为空，最终退化为用 Python 代码画图。
- **修复**：`learning/visualization.py` 增加 `canonical_distribution_id()`，将 `t / t分布 / student_t`、`χ² / 卡方`、`f / f分布` 等归一为规范 id；`query_visualization_catalog` 在已出现具体分布时不再叠加从整句推断出的冲突 KC；`infer_kc_id()` 支持忽略名称中的空格与标点；确定性重规划可用消息主题 KC 与 `available_standard_kcs` 重查；规划提示词同步明确规范分布 id 与重查规则。
- **模型可见参数契约**：`Planner` 的 `allowed_tools[*].input_schema` 现在携带每个 Pydantic 输入模型的紧凑 schema（`additionalProperties / required / properties / type / enum / default / min-max / description`）；`VisualizationCatalogInput.distribution` 暴露规范枚举并拒绝未知值，`t` 等别名只在执行层兼容归一。规划 prompt 明确要求按 `input_schema` 填写参数，避免模型猜测 `t` 等内部简称。
- **验证**：截图原问题在线复测：`query_visualization_catalog` 收到规范 `distribution=student_t`，返回 1 条 `vizstd_student_t` 并生成可视化资源入口，不再退化为代码画图。前端静态回归确认外层过程不再含 `收起/展开` 文案，内部存在独立的思考 `details` 与小箭头，状态投影在 `node.start` 时 `open=true`、`node.end` 时 `open=false`；正式页 UI 最终观感待人工确认。后端定向 **211 passed**，完整后端 **558 passed / 3 failed**（3 条为当前 `.venv` 缺少 `pypdf` 的既有问题），前端 **46 passed**，`scripts/verify.sh` **30 / 0 / 0**；当前正式服务进程 PID `187496`，后端需手动重启后加载统一工具契约改动。

## 3.14 统一工具层契约与后续工具兼容规则（2026-12-18）

- **背景**：工具名称、模型说明、Pydantic 参数校验和公共 JSON 契约此前分别维护；组员新增的 `test_agent_tool_inventory.py` 只守住了“工具清单 ⊆ 契约白名单”。`distribution` 填 `t` 的问题证明模型可见参数不能靠手写摘要。
- **统一后的单一执行源**：`ToolSpec` 声明 `name / description / use_when / avoid / scope / evidence_policy / output_kind / input_model / timeout_seconds / max_model_context_chars / requires_connection`。`build_agent_tool_registry` 在启动时执行 `validate_contracts()`，缺元数据直接失败；`AgentToolRegistry.contract_cards()` 自动生成模型可见工具卡，包含递归保留的 `input_schema`（`$defs/$ref/anyOf` 等不丢失）与统一 `output_schema`（`ObservationPack` 信封、模型视图上限、raw_result 仅服务端）。
- **模型规划层**：删除手写 `TOOL_CAPABILITY_CARDS`，`PlanRequest.tool_contracts` 由当前注册表生成并传给 `allowed_tools`；新增工具注册后自动出现在规划器，无需再改第二份描述。
- **公共契约层**：`contracts/assistant.schema.json` 的 `x-tool-contracts` 继续冻结公开 I/O（参数名、必填/可选、输出类型）；`test_agent_tool_inventory.py` 逐项比对运行时 Pydantic `required/properties` 和输出类型，并校验工具卡完整性与未实现工具差额。同时修正 `query_visualization_catalog.scope` 为可选，与 Pydantic 默认值 `auto` 对齐。
- **以后新增工具必须遵守**：先定义 Pydantic 输入模型和带完整元数据的 `ToolSpec`，再注册到 `COURSE_TOOL_SPECS/LEARNING_TOOL_SPECS`；准备好启用时更新 `ENABLED_TOOL_NAMES` 与 `assistant.schema.json` 的 `toolName.enum/x-tool-contracts`，按 `PENDING_TOOL_NAMES` 删除对应待启用项。新增可选参数/枚举值是兼容增量；把可选改必填、删除字段或改变输出类型必须同步契约版本与 changelog。别名归一化只允许留在执行边界，模型可见 schema 只暴露规范值。
- **验证**：后端定向 **211 passed**，完整后端 **558 passed / 3 failed**（3 条为当前 `.venv` 缺少 `pypdf` 的既有 `test_rag_local.py` 用例，与本次无关）；`frontend/tests/*.test.js` **46 passed**；`scripts/verify.sh` **30 / 0 / 0**；正式服务重启后待人工复测。

## 4. 调优顺序

1. P0-1 / P0-2（手测 #5、#3 的直接问题）
2. P0-4（0 命中 → verify 清空）
3. P0-3（截断与 partial 解耦）
4. P0-5（planner finalize 抖动）
5. P1-1 / P1-2（口语化混合 + 隐藏语义的工具召回）
6. P1-3（身份寒暄去规划模型，降延迟）

每一步完成后：
- 离线：`python scripts/assistant_eval.py`（contract 不允许回归；关闭的 target 升为 contract）；
- 在线：`python scripts/assistant_eval.py --live ...` 对比修复前后读数，更新本节记录。

## 5. 待确认的设计点

1. **低置信/澄清候选的工具权限**：是否允许 planner 在 7 个只读工具内选择（仍受 3 次规划调用、5 次工具调用上限与契约校验约束）？还是坚持按意图白名单 + 继续扩充关键词？
2. **检索 0 命中的默认动作**：先自动改写重搜一次，都不中再追问澄清（推荐），还是直接追问？
3. **观察截断的状态**：截断不影响 `status`，只作为 warning（推荐），还是保留 `partial`？

## 6. 复跑方式

```powershell
# 离线规则（不触网）
python scripts/assistant_eval.py

# 在线 Agent（需要登录账号、模型 Key；报告不回显回答正文与凭据）
$env:PROBCREW_EVAL_USERNAME = "<账号>"
$env:PROBCREW_EVAL_PASSWORD = "<密码>"
$env:PROBCREW_EVAL_MODEL_KEY  = "<模型 Key>"
python scripts/assistant_eval.py --live `
  --provider deepseek --model deepseek-flash `
  --endpoint-base-url https://api.deepseek.com/v1 `
  --json-out output/assistant-eval-live.json
```

```powershell
# 在线延迟分阶段探针（默认 12 条代表用例；报告不含正文与凭据）
python scripts/assistant_latency_probe.py `
  --provider deepseek --model deepseek-flash `
  --endpoint-base-url https://api.deepseek.com/v1 `
  --json-out output/assistant-latency-probe.json
```

## 3.15 工具输出契约强化与过程阶段化（2026-12-18）

- **背景**：此前输入契约已统一，但工具返回值只有通用 `ObservationPack` 信封，7 个工具各自直接拼 `model_view`，字段增减、类型变化和输出超限缺少统一约束；前端过程区也只有工具平铺列表，重规划会被误看成普通思考。
- **输出契约**：7 个生产工具全部增加 Pydantic `output_model`（`SearchEvidenceOutput`、`CourseMapOutput`、`CourseContextOutput`、`LearningSnapshotOutput`、`CaseCatalogOutput`、`GetCaseOutput`、`VisualizationCatalogOutput`）；`ToolSpec.output_schema()` 从模型生成完整 schema 并保留 `x-kind / x-envelope / x-model-view-max-chars / x-raw-result` 元数据。`AgentToolRegistry.execute()` 在计算预算、生成 `ObservationPack` 前校验输出，未知字段、缺字段、类型或长度越界统一返回 `failed/internal_error`，异常详情不进入结果。
- **兼容性防护**：新增 `app/tools/contract_compat.py`，比较工具锁基线中的 `input_schema/output_schema`；新增可选字段放行，删除工具或字段、新增必填项、改变类型/枚举/数值范围/嵌套结构和输出信封元数据会报破坏性变化。基线文件为 `contracts/locks/agent-tool-contracts.lock.json`，由 `test_agent_tool_inventory.py` 自动检查，破坏性升级必须同步契约版本、changelog 和基线。
- **过程 UI**：`agent-chat.js` 新增 `buildProcessStages()`，在过程条内按「规划 → 工具调用 → 重规划 → 后续工具 → 最终回答」渲染阶段；重规划行展示 `原因` 和 `调整`（从 plan reason 与前后步骤 summary/labels 生成），思考步骤嵌套在最终回答阶段，仍保留独立折叠箭头、状态点对齐和 2 行滚动 ticker。`state.js/events.js` 记录 `plans[]` 和每轮工具的 `round`，历史持久化同步保存多轮计划；旧的单一 `plan` 历史仍可兼容归一化。
- **验证**：后端完整回归 **561 passed / 3 failed**（3 条仍为当前 `.venv` 缺少可选依赖 `pypdf` 的既有 `test_rag_local.py` 用例）；新增工具契约/运行时校验定向用例通过；前端 `node --test frontend/tests/*.test.js` **49 passed**；`scripts/verify.sh` **30 / 0 / 0**。未自动截图，待人工刷新正式页确认：阶段顺序、重规划原因与调整、思考状态点与工具状态点同列、思考完成后自动折叠。
