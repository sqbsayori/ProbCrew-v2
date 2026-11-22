# 第四阶段 D3-B · 个性化综合学习助教实施计划

> | | |
> |---|---|
> | 性质 | **D3-B 实施计划书**。描述目标架构、契约、工具、数据、实施顺序和验收判据；不代表相关能力已经实施。 |
> | 当前状态 | **仅完成计划，尚未写 D3-B 代码。** |
> | 最近修订 | **2026-11-23：案例模块移出 Course Journey，改为绑定知识点的独立案例模块。** |
> | 前置条件 | D3-A 正式验收完成。D2-G2 教师公式复核、D2-G3 教师 gold 审核、D2-G7 真实模型 30 条引用抽样尚未关闭，因此 D3-A 仍处于“功能/人工验收通过、正式验收待定”状态。 |
> | 允许提前做的工作 | 评审本计划、设计并校验 `contracts/assistant.schema.json`、确认 LangGraph 版本与接口。不得以此为由提前修改 D3-A 主链或宣称 D3-B 已开始。 |
> | 开发工作树 | `C:\Users\lyh\Desktop\prob-v2-stage4` |
> | 开发分支 | `codex/stage4-rag-plan` |
> | 冻结边界 | 原始工作树 `C:\Users\lyh\Desktop\prob-v2` 继续冻结；D3-B 不回流原始 `main`。 |
> | 相关文档 | [`第四阶段计划`](第四阶段计划.md) · [`第四阶段RAG验收记录`](第四阶段RAG验收记录.md) · [`02-系统设计`](02-系统设计.md) · [`04-契约层说明`](04-契约层说明.md) |

---

## 0. 已冻结的产品与架构决定

1. 综合学习助手采用 **LangGraph、单 Agent、工具白名单、有界循环**，不使用 CrewAI，也不采用自由多 Agent 协作。
2. 综合学习助手走独立的新 Agent 路径；现有页面固定 LLM 继续走 `POST /api/chat`，不被替换。
3. 页面固定能力与综合助手使用两套上下文规则。知识点/RAG、练习页不读取长期学习画像，也不参与跨页面自主规划。
4. 长期记忆首版只保存结构化学习画像、确定性学习事实和会话摘要，不保存完整聊天历史。
5. Course Journey 承载课程总览、章节导学、概念讲解、针对性提问、可视化实验、理解检查、学习画像更新和下一步推荐；案例不是 Journey 节点，不参与推进或回退学习路径。
6. 案例是独立学习模块：绑定一个或多个 `kc_id`，从知识点页或学习助手进入，用现实场景解释知识点，并可继续提问或打开可视化。
7. 学习路径由 DAG、教材 ToC 与确定性 Journey 状态驱动。Agent 负责解释、选择和提出更新，不自由编造课程结构。
8. 教师案例库优先于模型自由生成；模型生成的 `CaseSpec` 首版只作为候选，需用户确认后才能作为长期案例使用。
9. 模型只输出结构化 `VisualizationSpec`，前端确定性渲染器负责绘图；禁止模型输出任意 JavaScript、DOM、SQL 或可执行代码。
10. 首版 Agent 只有只读能力和“提案”能力。不得自动提交答案、修改成绩、修改 DAG、修改教材或删除数据。

---

## 1. 目标与完成定义

### 1.1 目标

把当前 `#/assistant` 从“Evidence-first 单轮知识问答”升级为“像家庭教师一样”的个性化综合学习助教：

- 综合调用 RAG、DAG、公式库、学情、错题、掌握度、独立案例和可视化工具。
- 根据用户意图动态决定工具与步骤，不执行固定问答流水线。
- 融合最近 6 轮会话上下文和服务端结构化长期学习画像。
- 在课程事实、个性化建议、学习计划、案例和可视化之间给出可解释的回答与结构化产物。
- 所有课程事实都能追溯到本轮证据；个性化信息只能作为背景，不能冒充课程证据。

### 1.2 D3-B 完成定义

D3-B 只有在以下条件全部满足时才算完成：

- D3-A 正式验收已经关闭。
- `POST /api/assistant/turn` 能完成动态工具编排、引用校验、checkpoint 和人工确认中断。
- `GET/PATCH /api/me/learning-profile` 能读取、修改和删除结构化学习画像与记忆。
- Course Journey 可以跑通“目标设置 → 总览 → 章节导学 → 概念讲解 → 提问 → 可视化 → 理解检查 → 画像更新 → 下一步推荐”。
- 独立案例模块可以按知识点打开教师案例或生成带证据的候选案例，且不改变 Journey 状态。
- `CaseSpec`、`VisualizationSpec`、`CheckpointQuestions` 都能被契约校验，并在前端安全渲染。
- 不存在完整聊天历史持久化；删除记忆后，后续会话不再使用该记忆。
- 知识点/RAG 与练习页的 LLM 上下文不包含长期画像。
- 全量回归、静态门禁、浏览器端到端验收和教师抽样通过。

---

## 2. 系统边界

### 2.1 双 LLM 路径

```text
路径 A：页面固定能力
知识点/RAG、练习答疑
  → POST /api/chat
  → 固定能力 profile
  → 短上下文（页面上下文上限 4,000 字）
  → 不读取长期画像
  → 不执行跨页面自主规划

路径 B：综合学习助教
#/assistant
  → POST /api/assistant/turn（SSE）
  → learning_coach profile
  → LangGraph 单 Agent
  → 工具白名单 + 有界循环
  → 最近 6 轮会话 + 结构化学习画像 + 当前页面上下文
  → 统一回答、引用和结构化产物
```

### 2.2 三类能力 profile

| profile | 页面 | 可见上下文 | 可调用能力 | 禁止 |
|---|---|---|---|---|
| `knowledge_explain` | 知识点/RAG | 当前问题、当前证据、必要页面上下文 | 只解释当前证据 | 读取长期画像、自主检索新主题、跨页面规划 |
| `practice_tutor` | 练习页 | 当前题目、当前作答、当前判定、短会话上下文 | 讲解当前题、给出提示、提出人工确认 | 改写成绩、自动提交、读取长期画像 |
| `learning_coach` | `#/assistant` | 输入、最近 6 轮、结构化画像、当前 Journey、本轮工具结果 | 白名单只读工具和提案工具 | 无证据编造课程事实、静默写记忆、任意写操作 |

### 2.3 D3-B 不做

- 不做自由多 Agent、Agent 间辩论、无限循环和自治后台任务。
- 不做跨课程通用聊天或与概率论课程无关的通用百科助手。
- 不做应用内 OCR、语音、TTS、图片内容理解。
- 不做任意代码执行、任意 SQL、任意 DOM/JavaScript 注入。
- 不做模型自动提交答案、修改成绩、修改 DAG、替换教材或删除数据。
- 不保存完整聊天历史，不把用户画像写入普通页面 LLM 提示词。

---

## 3. LangGraph 运行时

### 3.1 安全生命周期

固定的是安全生命周期，任务是动态的：

```text
输入归一化
  → 鉴权与所有权校验
  → 加载最小必要上下文
  → 意图/任务规划
  → 动态选择工具
  → 执行工具并校验结果
  → 决定继续调用、直接回答、降级或请求确认
  → 生成回答与结构化产物
  → 引用/事实校验
  → 产生候选记忆
  → 完成或进入人工确认
```

### 3.2 节点边界

| 节点 | 职责 | 禁止 |
|---|---|---|
| `normalize_input` | 截断、规范化 message、校验 `session_id` 和 `page_context` | 执行业务检索 |
| `authorize_context` | 校验当前用户拥有 session、Journey 和 profile | 信任客户端传入的 user_id |
| `load_context` | 读取最近 6 轮摘要、当前 Journey、必要画像和页面上下文 | 加载完整聊天历史 |
| `plan` | 识别问答、学情、计划、案例、可视化等意图，生成有界计划 | 直接生成课程事实 |
| `select_tools` | 只从白名单选择工具，验证参数 | 接受模型任意工具名 |
| `execute_tool` | 执行确定性工具或课程检索，记录状态与耗时 | 执行无审计的数据写入 |
| `replan` | 根据工具结果补足缺失证据或更换只读工具 | 超过重新规划上限 |
| `compose` | 生成自然语言回答和结构化产物 | 引用本轮证据之外的 cite_id |
| `verify` | 校验课程事实、引用和产物参数 | 将失败回答展示为可信回答 |
| `memory_candidate` | 生成待确认记忆候选或确定性事实 | 静默写入主观偏好和模型推断 |
| `finalize` | 输出回答、产物、缺失项、下一步和 checkpoint | 隐藏工具失败 |

### 3.3 默认运行边界

- 单轮最多 **5 次工具调用**。
- 单轮最多 **2 次重新规划**。
- 最多使用最近 **6 轮**会话上下文；更早内容只能通过会话摘要读取。
- 工具失败时返回已完成部分和明确缺失项，不伪造结果。
- 无课程证据时不生成课程事实回答。
- 长期记忆只能作为个性化背景，不能当作课程证据。
- 每个工具都有超时、参数上限、结构化错误码和审计事件。
- checkpoint 使用服务端状态，不从客户端恢复任意图状态。

### 3.4 中断与人工确认

以下动作必须通过 `interrupt` 请求用户确认：

- 将主观偏好、学习误区或模型推断写入长期记忆。
- 更新学习目标、当前 Journey 节点或计划。
- 接受模型生成的案例候选。
- 应用会影响后续学习路径的 DAG 级建议。

用户拒绝后，系统只保存“提案已拒绝”的最小审计事实，不把被拒绝内容重新用作记忆。

### 3.5 运行期状态

| 状态 | 含义 |
|---|---|
| `ok` | 回答、引用和产物均通过校验 |
| `partial` | 部分工具成功；回答明确列出缺失项 |
| `needs_confirmation` | 已生成提案，等待用户确认 |
| `evidence_only` | 模型不可用，但证据和确定性结果可展示 |
| `empty` | 无课程证据，不能生成课程事实回答 |
| `unavailable` | 索引、数据库或必要服务不可用 |
| `citation_rejected` | 引用不属于本轮证据或不支撑结论，可信回答不展示 |
| `error` | 未分类失败；返回可恢复建议，不伪造内容 |

---

## 4. 工具白名单

工具注册必须使用显式白名单 registry。模型只能选择已注册工具；参数由服务端 schema 再次校验。

### 4.1 课程与知识

| 工具 | 输入 | 输出 | 权限与约束 |
|---|---|---|---|
| `search_course_evidence` | `query`、可选 `k`、可选 `kc_ids` | Evidence Pack：`cite_id`、文件、页码、标题路径、正文、score | 只读；沿用生产 Adaptive 检索，不临时重编码 |
| `get_course_map` | 可选章节/范围 | 课程总览、章节、节点与当前覆盖状态 | 只读；数据来自教材 ToC 和 DAG |
| `get_course_node` | `kc_id` | 知识点、定义、公式、证据入口、掌握摘要 | 只读 |
| `get_prerequisites` | `kc_id` | 前置、后继和缺口 | 只读；不得由模型补造边 |
| `lookup_formula` | 名称、公式 ID 或概念 ID | 公式、条件、说明、证据引用 | 只读；OCR 低置信度显式标注 |

### 4.2 学情与计划

| 工具 | 输入 | 输出 | 权限与约束 |
|---|---|---|---|
| `get_learning_snapshot` | 无或当前范围 | 目标、当前 Journey、薄弱点、最近活动和推荐动作 | 只读；只返回结构化摘要 |
| `get_mastery` | 可选 `kc_ids` | 掌握度、样本量、最近更新和证据来源 | 只读 |
| `get_wrong_questions` | 可选范围、limit | 错题摘要、错因、概念 ID、最近尝试 | 只读；不返回无必要全文 |
| `get_recent_session_summary` | `session_id`、limit | 最近会话摘要 | 只读；不返回完整聊天 |
| `get_active_journey` | 无或 `journey_id` | 当前 Journey、阶段、已完成节点、下一步 | 只读；必须验证所有者 |
| `propose_journey_update` | Journey 补丁、原因、依据 | 待确认 `JourneyProposal` | 不直接写；用户确认后才落地 |
| `propose_memory_update` | 记忆类型、结构化值、原因、置信度 | `MemoryCandidate` | 不直接写；主观内容必须确认 |

### 4.3 教学内容

| 工具 | 输入 | 输出 | 权限与约束 |
|---|---|---|---|
| `create_case_spec` | 知识点 ID、学习目标、证据引用、可选可视化建议 | `CaseSpec` | 独立于 Course Journey；必须有课程证据；无证据时降级为补充资料 |
| `create_visualization_spec` | 概念 ID、目标、白名单类型、参数 | `VisualizationSpec` | 类型和参数必须通过白名单校验 |
| `create_checkpoint_questions` | 概念 ID、难度、题型、证据引用 | 理解检查题与答案要点 | 只生成题目；不得自动写入成绩或作答 |

### 4.4 明确不提供的工具

- 提交答案或修改成绩。
- 修改 DAG、公式库、教材、证据正文。
- 删除记忆、账户或课程数据。
- 任意 HTTP、文件系统、SQL、Shell、Python 执行。
- 任意 JavaScript、HTML 或前端事件注入。

---

## 5. 公共 API

### 5.1 `POST /api/assistant/turn`

请求体：

```json
{
  "session_id": "uuid",
  "message": "从现实例子开始讲贝叶斯公式",
  "page_context": {
    "route": "#/assistant",
    "kc_id": "kc_bayes_formula"
  },
  "endpoint_profile": "default"
}
```

约束：

- `session_id` 必须属于当前用户；不存在时由服务端创建并返回。
- `message` 有长度上限；超限直接返回统一错误体。
- `page_context` 只允许白名单字段，不接受任意 DOM 或脚本。
- `endpoint_profile` 是服务端白名单标识；不接受任意 URL、密钥或第三方凭据。
- SSE 帧继续使用现有 `seq / type / ts / payload` 传输骨架。

建议事件：

```text
assistant.start
assistant.context
assistant.plan
assistant.replan
tool.start
tool.result
assistant.delta
artifact.case
artifact.visualization
artifact.checkpoint
assistant.answer
assistant.citation
assistant.verification
assistant.memory_candidate
assistant.interrupt
assistant.end
error
```

`assistant.end` 必须包含最终 `status`、缺失项、本轮证据 ID、产物引用和是否等待确认。

### 5.2 `GET /api/me/learning-profile`

返回：

- 结构化学习目标与偏好。
- 当前 Journey 及阶段。
- 掌握摘要、薄弱点摘要和最近会话摘要。
- 已确认记忆。
- 待确认记忆候选。

不得返回完整聊天历史、模型原始提示词、密码、凭据或其他用户数据。

### 5.3 `PATCH /api/me/learning-profile`

允许：

- 修改目标和学习偏好。
- 确认或拒绝候选记忆。
- 修改结构化画像项。
- 删除指定记忆并写入删除墓碑。

不允许：

- 直接伪造掌握度或成绩。
- 通过 PATCH 修改课程 DAG、教材或证据。
- 用旧摘要恢复用户已删除记忆。

---

## 6. 契约设计

新增 `contracts/assistant.schema.json`，必须定义以下对象，并提供跨文件 `$ref`、版本、增量变更节和契约测试。

### 6.1 `TutorState`

建议字段：

- `session_id`、`turn_id`
- `status`、`phase`
- `intent`
- `budget`：工具调用数、重规划数、剩余轮次
- `page_context`
- `evidence_refs`
- `tool_calls`
- `artifacts`
- `missing`
- `verification`
- `interrupt`

### 6.2 `CourseJourneySpec`

建议字段：

- `journey_id`、`user_id`
- `learning_goal`
- `current_stage`
- `stages`
- `recommended_next`
- `concept_ids`
- `evidence_refs`
- `revision`

### 6.3 `CaseSpec`

至少包含：

- `case_id`
- `title`
- `learning_goal`
- `real_world_context`
- `assumptions`
- `concept_ids`
- `problem`
- `analysis_steps`
- `conclusion`
- `prerequisites`
- `evidence_refs`
- `visualization_hint`
- `source_status`：`teacher_curated / model_candidate`

案例独立于 Course Journey，不能推进、回退或替换 Journey 节点。每个核心概念和课程事实必须有证据引用；没有证据时不能生成课程案例。

### 6.4 `VisualizationSpec`

建议字段：

- `visualization_id`
- `kind`
- `title`
- `concept_ids`
- `parameters`
- `evidence_refs`
- `explanation_points`
- `renderer_version`

`kind` 只能是白名单枚举；参数不接受任意脚本、选择器或 HTML。

### 6.5 `LearningProfile`

建议字段：

- `user_id`
- `learning_goal`
- `preferences`
- `current_journey`
- `mastery_summary`
- `weak_concepts`
- `confirmed_memories`
- `pending_candidates`
- `revision`
- `updated_at`

### 6.6 `MemoryCandidate`

建议字段：

- `candidate_id`
- `kind`
- `structured_value`
- `reason`
- `source_turn`
- `confidence`
- `requires_confirmation`
- `status`

### 6.7 工具调用与产物形状

工具调用至少包含：

- `call_id`
- `name`
- `arguments`
- `status`
- `result`
- `error_code`
- `duration_ms`
- `artifact_refs`

任何工具失败都必须以结构化错误返回，不能把异常文本直接拼入模型上下文。

---

## 7. 运行期数据

SQLite 表结构统一由 `backend/app/core/db.py` 初始化，禁止在业务模块另建 schema。

### 7.1 新增表

| 表 | 作用 | 关键约束 |
|---|---|---|
| `learning_profile` | 每个用户一份结构化目标和偏好 | `user_id` 唯一；只保存结构化字段 |
| `memory_item` | 已确认、待确认、已拒绝和已删除记忆 | 所有权索引；`deleted_at` 墓碑；删除后不可从摘要恢复 |
| `journey_plan` | Course Journey 目标、当前阶段和版本 | 所有权校验；版本递增 |
| `journey_stage` | 各阶段状态、完成时间、证据和推荐下一步 | 与 `journey_plan` 外键关联 |
| `session_summary` | 最近会话摘要和候选记忆来源 | 不保存完整消息表；摘要长度受限 |

### 7.2 数据保留与删除

- 会话结束后只生成摘要和候选记忆。
- 自动记录完成章节、掌握度和确定性练习结果。
- 主观偏好、误区和模型推断必须用户确认后写入。
- 删除记忆采用墓碑，后续读取、摘要重建和工具结果都必须排除。
- 删除账户时，profile、memory、journey 和 session summary 随所有权删除或匿名化。
- 备份与恢复流程覆盖新增表，并补恢复后所有权与墓碑测试。

### 7.3 不保存的内容

- 完整聊天消息历史。
- 模型原始系统提示词。
- API key、Authorization header 或 endpoint 密钥。
- 未脱敏的页面 DOM、上传文件内容或无关个人信息。

---

## 8. Course Journey 与独立案例模块

### 8.1 Journey 状态

```text
目标设置
→ 课程总览
→ 模块/章节导学
→ 概念讲解
→ 针对性问答
→ 可视化实验
→ 理解检查
→ 学习画像更新
→ 下一步推荐
```

- 案例不属于 Course Journey，不得作为 Journey 的进入条件、完成条件或推荐下一步的依据。
- Agent 可以根据用户请求跳转、回退或跳过节点，但每次行动先读取当前 Journey 状态。
- 节点完成条件由确定性状态决定；模型只能提出更新建议。
- 推荐下一步必须结合 DAG 先修关系、当前目标、掌握度和未完成节点。

### 8.2 独立案例模块

案例的产品入口：

- 知识点页：用户在知识点详情中选择“案例讲解”。
- 学习助手：用户直接问“用一个现实案例讲讲贝叶斯公式”。
- 案例始终绑定 `kc_id`，显示所属知识点、先修知识和证据来源。
- 案例是独立内容卡，不写入或修改 `journey_stage`。
- 教师案例优先；无教师案例时才允许生成 `model_candidate`。
- 用户可以围绕案例继续提问、查看证据、进入可视化或返回原知识点。

### 8.3 案例行为

当用户说“用一个现实案例讲讲某个知识点”时：

```text
定位知识点 kc_id
  → 读取教师案例库
  → 无教师案例时 search_course_evidence
  → get_prerequisites / get_mastery
  → create_case_spec
  → 校验概念、证据和案例字段
  → 展示案例卡；不更新 Journey
```

没有足够课程证据时：

- 不生成课程案例。
- 明确说明缺少哪些概念/章节的证据。
- 可以建议导入教师材料或由教师创建官方案例。

### 8.4 学习计划

用户要求学习计划时，助手应结合：

- 学习目标与可用时间。
- 已掌握和建议复习的 DAG 节点。
- 当前 Journey 节点。
- 教材章节和 ToC。
- 已有掌握度、错题与最近会话摘要。

输出 `CourseJourneySpec` 或待确认的 `JourneyProposal`，不直接覆盖当前 Journey。

---

## 9. 综合问答行为

### 9.1 意图与工具集合

| 用户意图 | 首要工具 | 回答边界 |
|---|---|---|
| 打招呼/询问现状 | `get_learning_snapshot` | 简短回复目标、当前节点、主要薄弱点和建议动作；无画像时询问目标 |
| 课程概念问题 | `search_course_evidence` + DAG/公式/学情按需 | 课程事实必须带证据；学情只作个性化背景 |
| “我哪里薄弱” | `get_learning_snapshot`、`get_mastery`、`get_wrong_questions`、DAG | 不调用 RAG 编造课程事实 |
| 学习计划 | 学情、DAG、ToC、Journey | 生成待确认计划 |
| 案例讲解 | RAG、DAG、`create_case_spec` | 独立于 Journey；无证据不生成；教师案例优先 |
| 可视化 | 概念锁定、证据、`create_visualization_spec` | 只输出白名单 spec |
| 理解检查 | 概念、证据、掌握度、`create_checkpoint_questions` | 不自动做题或写成绩 |
| 与课程无关 | 无 | 简短说明能力范围，可给出安全通用解释但不冒充课程事实 |

### 9.2 事实与个性化分层

回答必须明确区分：

- **课程事实**：来自本轮 Evidence Pack，并带 `cite_id`。
- **学习画像**：来自结构化 profile、掌握度、错题和摘要。
- **模型推断**：明确标记为建议，不作为事实或记忆自动写入。

当课程事实与学习画像冲突时，以本轮课程证据为准；画像只影响解释深度、例子和推荐顺序。

---

## 10. 长期学习画像

### 10.1 自动记录

- 已完成章节和 Journey 节点。
- 确定性练习结果与更新时间。
- 概念掌握度的确定性聚合。
- 会话结束后的受限摘要。

### 10.2 需要确认

- 主观偏好，例如“喜欢从例子开始”。
- 学习误区，例如“总把条件概率与联合概率混淆”。
- 模型推断，例如“可能更适合视觉学习”。
- 任何会影响后续长期推荐但无法由确定性结果证明的内容。

### 10.3 用户权利

- 查看所有已保存画像项和待确认候选。
- 修改目标、偏好和允许编辑的画像项。
- 删除任意记忆。
- 删除后，后续检索、计划和回答不得再使用该记忆。

---

## 11. 概率可视化

### 11.1 白名单类型

| `kind` | 用途 | 允许参数示例 |
|---|---|---|
| `pmf_pdf_cdf` | 展示离散/连续分布的 PMF、PDF、CDF | 分布类型、参数、坐标范围 |
| `bayes_update` | 展示先验、似然、后验更新 | 先验、似然、事件标签、步数 |
| `clt_sampling` | 展示样本均值随样本量变化的抽样分布 | 基础分布、参数、`n`、重复次数、seed |
| `distribution_experiment` | 对比理论分布与实验频率 | 分布、参数、样本量、seed |

### 11.2 渲染与安全

- 模型只能选择 `kind` 和填写经过 schema 校验的参数。
- 前端确定性渲染器负责计算和绘图；计算必须有上限和 seed。
- 禁止模型输出任意 HTML、JavaScript、CSS 选择器、DOM 操作或 SQL。
- 非法类型、越界参数、NaN/Infinity 和超采样次数必须拒绝或降级。
- 视觉图必须附概念解释、参数说明和证据引用。

---

## 12. 前端产品形态

### 12.1 页面布局

`#/assistant` 保持单一综合入口，不设置显式“工具切换”按钮。工具选择由 Agent 完成，用户看到的是学习过程和结果。

建议布局：

```text
左侧：Course Journey 与课程地图
中间：对话、回答、证据、独立案例、检查和可视化
右侧或抽屉：学习画像、掌握摘要、待确认记忆
```

### 12.2 展示规则

- 最终回答优先展示，工具调用和规划过程默认折叠。
- RAG 证据整组默认折叠；展开后显示文件、页码、标题路径和原文入口。
- 案例、可视化、理解检查以独立结构化卡片展示。
- 案例卡在 Journey 面板之外单独展示，卡片上明确“本案例不改变学习进度”。
- 学习画像只显示结构化字段和摘要，不显示完整聊天。
- 待确认记忆显示原因、来源轮次和“确认/拒绝/删除”操作。
- Journey 更新显示 diff 和影响范围，再等待确认。
- `partial / empty / unavailable / citation_rejected / needs_confirmation` 有明确视觉状态。

### 12.3 与现有页面的区分

- 知识点页：检索与证据核对为主，RAG 证据正常展开。
- 练习页：当前题目、作答、提示与人工确认为主，短上下文。
- 学习助手：综合规划、课程 Journey、个性化建议、独立案例与可视化为主。

---

## 13. 实施顺序与工作包

### D3-B0 · 阶段门与契约冻结

**依赖**：D3-A 正式验收完成。

**交付**：

- 在 `docs/06` 增补 D3-B 阶段门和完成判据。
- 新增并冻结 `contracts/assistant.schema.json` 初版。
- 校验现有 `langgraph==1.2.11` 与 Python 运行时的 import、状态图、checkpoint API。
- 明确 profile、Journey、Case、Visualization 和工具 I/O。

**完成判据**：契约测试通过；前端和后端可以据此并行开发；未修改 D3-A 行为。

### D3-B1 · 学习画像与持久化

**交付**：

- `learning_profile`、`memory_item`、`journey_plan`、`journey_stage`、`session_summary`。
- `GET/PATCH /api/me/learning-profile`。
- 所有权、删除、墓碑、备份与恢复。
- 结构化 profile store 和确定性序列化。

**完成判据**：用户只能读写自己的数据；删除后不恢复；接口不返回完整聊天。

### D3-B2 · 工具层

**交付**：

- 15 个白名单工具的 registry、schema、超时和错误码。
- 课程检索、DAG、公式、学情、错题和 Journey 只读适配。
- proposal 工具只生成候选，不直接持久化。
- 工具审计事件。

**完成判据**：未知工具、非法参数、越权访问和超时均被拒绝；工具失败不泄漏内部异常。

### D3-B3 · LangGraph Agent 运行时

**交付**：

- 单 Agent 状态图、动态规划和有界工具循环。
- checkpoint、中断、重新规划上限和工具调用上限。
- `POST /api/assistant/turn` SSE。
- 引用/事实校验和 `TutorState` 输出。

**完成判据**：不同意图触发不同工具集合；超过上限停止；无证据不生成课程事实；无模型可降级。

### D3-B4 · Course Journey

**交付**：

- `CourseJourneySpec` 和阶段状态机。
- 总览、章节导学、概念讲解、提问、检查与下一步推荐链路。
- Journey 更新提案与人工确认。

**完成判据**：用户可以从目标开始完成一段学习旅程；案例不得成为 Journey 节点或改变阶段状态。

### D3-B5 · 独立案例模块

**交付**：

- `CaseSpec` 契约、教师案例读取和模型候选生成。
- 知识点页“案例讲解”入口与学习助手案例回答。
- 案例卡：背景、假设、问题、分析步骤、结论、先修知识和证据引用。
- 案例继续提问与可选可视化关联。

**完成判据**：案例绑定知识点并独立展示；无证据不生成；打开或关闭案例不改变 Journey。

### D3-B6 · 长期画像融合

**交付**：

- 掌握度、错题、目标和最近摘要接入。
- 自动确定性事实与人工确认记忆规则。
- 画像更新、候选记忆和删除流程。

**完成判据**：个性化建议能引用结构化画像；记忆不会冒充课程证据；页面 LLM 不读取画像。

### D3-B7 · 概率可视化

**交付**：

- 四类白名单 `VisualizationSpec`。
- 确定性前端渲染器、参数校验和 seed。
- 助手选择可视化与证据关联。

**完成判据**：四类图都能安全渲染；非法参数被拒绝；模型无法注入代码。

### D3-B8 · 页面收口与验收

**交付**：

- `#/assistant` Course Journey UI。
- 对话、证据、独立案例、可视化、检查、画像和确认交互统一。
- 页面能力 profile 隔离检查。
- 全量文档、静态门禁、回归与浏览器端到端验收。

**完成判据**：完成第 14 节验收场景，且现有 D3-A、RAG、DAG、练习、错题、权限、审计和删除权全部通过。

---

## 14. 测试计划

### 14.1 契约与工具

- `assistant.schema.json` 自校验及跨文件 `$ref`。
- 未知工具、非法参数、超长 message、非法 page_context。
- 单轮工具调用超过 5 次的强制停止。
- 重新规划超过 2 次的强制停止。
- 工具失败、超时和部分成功的结构化降级。

### 14.2 意图与行为

- 问候、知识问题、学情查询、计划请求、案例请求、可视化请求和无关问题调用不同工具集合。
- 简单问题可以零检索直接处理；课程事实问题必须获得课程证据。
- 用户问“我哪里薄弱”时不调用 RAG 生成课程事实。
- 无证据时不生成课程案例。
- `CaseSpec` 中每个核心概念和事实都有证据引用。
- 打开、关闭或追问案例不修改 Journey 状态、阶段完成度或下一次推荐。
- `VisualizationSpec` 只能命中白名单类型，非法参数被拒绝。

### 14.3 记忆与隐私

- 长期记忆只返回结构化字段；完整聊天不出现在画像接口。
- 自动事实与需确认候选分流正确。
- 用户确认、拒绝和删除记忆生效。
- 删除记忆后，后续会话、摘要重建和计划均不再使用。
- `#/knowledge` 和练习答疑的模型上下文不包含长期画像。
- 不同用户之间不能读取或修改 profile、Journey、session summary。

### 14.4 产品闭环

- 目标设置 → 课程总览 → 章节导学 → 概念讲解 → 针对性提问。
- 从知识点独立打开案例 → 阅读场景与证据 → 围绕案例提问；Journey 状态保持不变。
- 打开分布可视化 → 完成理解检查 → 更新薄弱点 → 推荐下一节。
- 无模型时仍可展示结构化学习快照和证据。
- 索引不可用时进入 `unavailable`，不产生课程事实回答。
- 伪造 cite_id 或 quote 不支撑时进入 `citation_rejected`。

### 14.5 回归

- 现有 `POST /api/chat` 的 D3-A 行为不变。
- RAG、DAG、公式、练习、错题、权限、审计和删除权回归通过。
- 所有新增公开 API 纳入契约零悬空检查。
- 不提交 `backend/data/**` 运行期索引、模型权重或用户画像数据。

---

## 15. 验收场景

### 15.1 主场景

```text
设定学习目标
→ 查看课程总览
→ 进入某一章
→ 阅读概念讲解
→ 针对不懂处提问
→ 打开分布可视化
→ 完成理解检查
→ 更新薄弱点
→ 推荐下一节
```

验收要求：

- 每一步都读取当前 Journey 状态。
- 课程事实有证据，个性化语句有结构化画像来源。
- 可视化产物通过契约校验。
- 更新薄弱点需用户确认或来自确定性练习结果。

### 15.2 独立案例场景

```text
在知识点页选择“贝叶斯公式”
→ 打开“案例讲解”
→ 优先显示教师案例；无教师案例时生成带证据的候选案例
→ 展示背景、假设、问题、分析步骤、结论和证据
→ 围绕案例继续提问或打开可视化
→ 返回知识点；Journey 状态和下次推荐保持不变
```

验收要求：

- 案例必须绑定 `kc_id`，并在卡片上显示所属知识点。
- `teacher_curated` 与 `model_candidate` 必须明确区分。
- 案例中的课程事实都有 `cite_id`；无证据时不得生成案例。
- 案例入口不得写入 `journey_stage`，也不得被计入 Journey 完成度。

### 15.3 降级场景

```text
用户询问当前薄弱点
→ 无学习画像
→ 助手不编造结论
→ 询问目标并建议完成一次诊断或练习

用户询问超纲概念
→ 无课程证据
→ 返回 empty
→ 模型调用次数为 0
→ 提供补充资料建议
```

### 15.4 引用失败场景

```text
模型回答带有不在本轮 Evidence Pack 的 cite_id
→ verify 拒绝
→ 返回 citation_rejected
→ 可信回答不展示
→ 证据与失败原因仍可查看
```

---

## 16. 安全、审计与可观测性

- 所有 `/api/assistant/*` 和 `/api/me/*` 路径必须鉴权并校验所有权。
- 工具参数、SSE 输入和结构化产物都做白名单校验。
- 课程证据与学习画像在提示词中分区，禁止模型把记忆写成课程事实。
- 日志只记录 `turn_id`、工具名、耗时、状态和证据 ID；不记录模型密钥或完整私人对话。
- 对工具超时、重规划、拒答、引用失败和中断建立计数。
- 对长期画像的写入、确认、拒绝、修改、删除写审计事件。
- Agent 失败不能损坏 Journey 或用户画像；提案持久化必须事务化。

---

## 17. 发布与回滚

- 首版引入服务端开关：`ASSISTANT_MODE=legacy|agent`，默认 `legacy`；验收通过后由明确配置切换。
- `legacy` 保持当前 D3-A Evidence-first 页面行为。
- `agent` 使用新 `POST /api/assistant/turn`，不替换 `POST /api/chat`。
- 模型不可用时 Agent 降级到确定性快照和证据模式。
- 出现高错误率、越权、引用失败上升或数据库异常时，可立即切回 `legacy`。
- 新增表只做向前兼容迁移；回滚不删除已确认学习画像，但停止新 Agent 写入。

---

## 18. 开工前检查清单

- [ ] D2-G2、D2-G3、D2-G7 已关闭，D3-A 正式验收已完成。
- [ ] D3-B 阶段门已写入 `docs/06`。
- [ ] `contracts/assistant.schema.json` 评审通过。
- [ ] LangGraph 版本、checkpoint API 和本地 Python 环境验证通过。
- [ ] 现有 D3-A、RAG、DAG、练习和权限回归基线通过。
- [ ] 确认工作树仍为 `prob-v2-stage4`，原始 `prob-v2` 保持冻结。
- [ ] 确认候选记忆、删除权和页面 LLM 隔离的验收口径。
- [ ] 确认 `CaseSpec` 证据校验、教师案例优先和“案例不改变 Journey”的验收口径。

在上述条件满足前，本文件只作为计划与契约设计输入，不构成实施记录或验收通过声明。
